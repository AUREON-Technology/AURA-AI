"""Server-side personal-OS CRUD tools (Phase C2; ADR-032).

These read and write the user's real personal-OS records: in production the store is
``PostgresSyncedPersonalOsStore``, which is the app's own synced ``tasks``/``calendar_events``/
``finance_records``/``health_records`` tables, encrypted with the user's data key that both the
server and the user's devices hold (ADR-032). A task created here is on the user's Tasks tab after
their next sync, and ``list_tasks`` sees what the user created in the app. ``personal_os.py``'s
``propose_*`` tools remain the alternative when a deployment wants a human to approve first.

They are side-effecting with no confirmation gate of their own -- ``ToolPolicy`` still requires
confirmation for a tainted context (ADR-006), but an untainted call from a persona whose
``risk_ceiling`` and ``allowed_tools`` include one of these runs immediately. Keep the
corresponding ``propose_*`` tool for anything a deployment wants a human to approve first; these
are for personas trusted to act without asking.

Full CRUD: ``update_*``/``delete_*`` fetch through the owner-scoped ``store.get``, merge fields
via ``PersonalOsRecord.with_fields``, and write back through ``store.update``/``store.delete``.
Both re-check the fetched record's ``kind`` before acting: ``PersonalOsStore.get``/``delete`` are
scoped by id and owner only, not kind, so without that check ``update_task``/``delete_task`` could
reach a calendar event or finance record that happens to share this owner, given its id -- either
silently corrupting its ``fields`` (an update merging task-shaped keys into an event) or deleting
the wrong record kind outright.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import replace
from datetime import datetime, time, timezone
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

from ..domain.errors import ToolExecutionError, ValidationError
from ..domain.identifiers import PersonalOsRecordId
from ..domain.personal_os import THIRD_PARTY_SYNC_SOURCE, PersonalOsRecord, RecordKind
from ..domain.reminders import REPEATS, next_occurrence
from ..domain.tools import MAY_TAINT_TAG, PERSONAL_DATA_TAG, ParameterSpec, ToolCategory, ToolSensitivity
from ..ports.runtime import ToolContext
from ..ports.storage import PersonalOsStore
from ..text.timezone import normalize_timezone
from .base import param, tool
from .personal_os import parse_iso, require_title

__all__ = ["build_personal_os_crud_tools"]

#: Characters of one field shown by a ``list_*`` tool. Without it, 50 records with a 2,000-character
#: description each overflow the result and the registry drops whole records off the end.
_SHOWN_FIELD_CHARS = 200
_DATE_FIELDS = ("due_date", "remind_at", "start_time", "end_time", "occurred_at", "record_date")
#: The date fields that are instants, which the app shows in local time. ``record_date`` is not
#: one: a health day is that calendar date's UTC midnight on every device and is never converted
#: (``aura_client/lib/core/database/health_day.dart``), so it is stored and listed as written.
_INSTANT_FIELDS = ("due_date", "remind_at", "start_time", "end_time", "occurred_at")
_METRIC_FIELDS = ("weight_kg", "water_ml", "sleep_minutes", "exercise_minutes", "calories")


def _user_zone(context: ToolContext) -> ZoneInfo | None:
    """The user's own zone for this turn, or ``None`` -- an older app, a service key, a bad name --
    in which case values are stored and listed exactly as written, as before audit AG-002."""
    name = normalize_timezone(context.timezone)
    return ZoneInfo(name) if name else None


def _to_utc_iso(value: str, zone: ZoneInfo, field: str, tool_name: str) -> str:
    """``value`` as an aware UTC ISO string, reading one with no offset in the user's ``zone``.

    "2026-09-01T14:30:00" is the user's 14:30, and a bare date is the start of their day -- the
    instant the app itself stores for a day the user picked (local midnight, ``.toUtc()``), so
    the task lands on the same calendar day on every device. A value that carries an offset (or
    ``Z``) says which instant it means and is only normalised.
    """
    parsed = parse_iso(value, field, tool_name)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=zone)
    return parsed.astimezone(timezone.utc).isoformat()


def _in_zone(field: str, value: Any, zone: ZoneInfo | None) -> Any:
    """An instant field as the user's wall clock with its offset, for the model to read aloud.

    The store hands back UTC; a model told "2026-09-01T11:30:00+00:00" reads out 11:30. Anything
    that is not a timestamp with an offset (a bare date, a legacy naive value) is left alone.
    """
    if zone is None or field not in _INSTANT_FIELDS:
        return value
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        try:
            parsed = datetime.fromisoformat(text[:-1] + "+00:00" if text[-1:] in "Zz" else text)
        except ValueError:
            return value
    else:
        return value
    return parsed.astimezone(zone).isoformat() if parsed.tzinfo is not None else value


def _shown(value: Any) -> str:
    """One field on one line: a description holding a newline and ``- [id] ...`` must not read as
    another record, and a calendar invite's text is not the tool's to format."""
    text = "".join(c if c.isprintable() else " " for c in str(value))
    return text if len(text) <= _SHOWN_FIELD_CHARS else text[:_SHOWN_FIELD_CHARS] + "..."


def _list_summary(
    records: list[PersonalOsRecord], *, empty: str, zone: ZoneInfo | None = None
) -> str:
    if not records:
        return empty
    lines = []
    for r in records:
        summary = ", ".join(
            f"{k}={_shown(_in_zone(k, v, zone))}" for k, v in r.fields.items() if v is not None
        )
        lines.append(f"- [{r.id.value}] {summary} (created {r.created_at.date().isoformat()})")
    return "\n".join(lines)


def _project_id(value: Any, tool_name: str, *, allow_unlink: bool = False) -> str:
    """A task's project id as a canonical UUID string. ``""`` unlinks the task from its project
    (update only); anything else that is not a UUID is the model's mistake, said plainly."""
    text = str(value).strip()
    if not text and allow_unlink:
        return ""
    try:
        return str(uuid.UUID(text))
    except ValueError:
        raise ToolExecutionError(
            "project_id must be a project's id (a UUID)" + (", or empty to unlink" if allow_unlink else ""),
            tool=tool_name,
        ) from None


def _checked(
    kind: RecordKind, fields: Mapping[str, Any], tool_name: str, zone: ZoneInfo | None = None,
) -> dict[str, Any]:
    """The fields as they may be stored, or a :class:`ToolExecutionError` the model can act on.

    The in-memory store accepts anything and the Postgres one rejects some of it late, so the
    rules that matter live here, where both behave the same: no NUL bytes (a Postgres text column
    refuses them), a real title, parseable dates, finite numbers.
    """
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if isinstance(value, str):
            value = value.replace("\x00", "")
        elif isinstance(value, float) and not math.isfinite(value):
            raise ToolExecutionError(f"{key} must be a finite number", tool=tool_name)
        out[key] = value
    if "project_id" in out:
        out["project_id"] = _project_id(out["project_id"], tool_name, allow_unlink=True)
    if "title" in out:
        out["title"] = require_title(out["title"], tool_name)
    if not str(out.get("remind_at", "x")).strip():
        out["remind_at"] = ""  # an explicit "no reminder": nothing to parse
    for key in _DATE_FIELDS:
        if key in out and not (key == "remind_at" and out[key] == ""):
            parse_iso(out[key], key, tool_name)
    if zone is not None:
        for key in _INSTANT_FIELDS:
            if key in out and not (key == "remind_at" and out[key] == ""):
                out[key] = _to_utc_iso(out[key], zone, key, tool_name)
    if kind is RecordKind.HEALTH_RECORD and "record_date" in out:
        # A health day is a calendar date, keyed as that date's UTC midnight. Postgres keeps it in a
        # timestamptz natural key, so "2026-09-01T23:00:00-05:00" would be a different key from the
        # day itself and never merge, where the in-memory store sliced the text and did. Store the
        # day as written, as a bare date, so both stores see the same key (audit AG-018).
        out["record_date"] = out["record_date"].strip()[:10]
    return out


def _event_order(fields: Mapping[str, Any], tool_name: str) -> None:
    start, end = fields.get("start_time"), fields.get("end_time")
    if start and end:
        try:
            if parse_iso(end, "end_time", tool_name) < parse_iso(start, "start_time", tool_name):
                raise ToolExecutionError("end_time must not be before start_time", tool=tool_name)
        except TypeError:  # one naive, one aware: not comparable, and not worth refusing over
            pass


def _instant(value: Any, zone: ZoneInfo) -> datetime | None:
    """A stored date field as a UTC instant; one with no offset is read in ``zone``."""
    if value in (None, ""):
        return None
    parsed = value if isinstance(value, datetime) else parse_iso(str(value), "due_date", "update_task")
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)).astimezone(timezone.utc)


def _with_reminder(
    changes: dict[str, Any], stored: Mapping[str, Any], zone: ZoneInfo | None, now: datetime, tool_name: str,
) -> dict[str, Any]:
    """A task's changes with its reminder and repeat kept true (ADR-091), as the app keeps them:

    * a reminder with no day gives the task that day, and a repeat needs a day to start from;
    * a task moved to another time takes its reminder along;
    * a reminder that has passed is refused, or for a repeating task moves to its next time;
    * ticking a repeating task off moves it to its next day instead of ending it.
    """
    if not {"due_date", "remind_at", "repeat", "completed"} & changes.keys():
        return changes
    zone = zone or ZoneInfo("UTC")
    out = dict(changes)
    repeat = out.get("repeat", stored.get("repeat"))
    repeat = repeat if repeat in REPEATS else None
    due_before, due = _instant(stored.get("due_date"), zone), _instant(out.get("due_date"), zone)
    remind = _instant(out["remind_at"] if "remind_at" in out else stored.get("remind_at"), zone)
    if "remind_at" not in out and remind and due and due_before and due != due_before:
        day = due.astimezone(zone)
        if day.time() == time():  # a day with no time: the reminder keeps its own
            days = day.date() - due_before.astimezone(zone).date()
            local = remind.astimezone(zone)
            remind = datetime.combine(local.date() + days, local.time(), zone).astimezone(timezone.utc)
        else:
            remind += due - due_before
        out["remind_at"] = remind.isoformat()
    due = due or due_before
    if remind and due is None:
        due = remind
        out["due_date"] = due.isoformat()
    if repeat and due is None:
        raise ToolExecutionError("a repeating task needs a due_date to start from", tool=tool_name)
    if repeat and out.get("completed"):
        out["completed"] = False
        out["due_date"] = next_occurrence(due, repeat, zone, after=max(now, due)).isoformat()
        if remind:
            out["remind_at"] = next_occurrence(remind, repeat, zone, after=max(now, remind)).isoformat()
    elif remind and out.get("remind_at") and remind <= now:
        if repeat:
            out["remind_at"] = next_occurrence(remind, repeat, zone, after=now).isoformat()
        elif "remind_at" in changes:
            raise ToolExecutionError("remind_at has already passed; give a time still to come", tool=tool_name)
        else:
            out["remind_at"] = ""
    return out


def _as_optional(params: Sequence[ParameterSpec]) -> tuple[ParameterSpec, ...]:
    """A create tool's parameters, but every one optional -- an update only names what changes.

    ``create_task`` requires ``title``; requiring it again on ``update_task`` would force a caller
    to resupply a field it has no intention of changing just to adjust, say, ``priority``.
    """
    return tuple(replace(p, required=False, default=None) for p in params)


def _domain(
    *, kind: RecordKind, noun: str, plural: str, create_params, extra_fields=(),
    create_note: str = "", update_note: str = "", list_params=(),
):
    """The (create, list, update, delete) tool quartet for a personal-OS record kind.

    A closure factory rather than four hand-written quartets: the CRUD logic is identical across
    domains (put a record, list this owner's records of this kind, merge fields into one it
    already owns, remove one); only the tool's declared parameters and description differ, which
    is exactly what varies between the arguments passed here.
    """

    def register(builder: "_Builder") -> None:
        async def _owned(context: ToolContext, record_id: str) -> PersonalOsRecord | None:
            """The record, only if it is this caller's and of this kind. ``store.get`` is scoped
            by owner, so a guessed or leaked id from another account finds nothing; the kind check
            stops ``update_task`` reaching an event or finance record that shares the owner."""
            try:
                typed = PersonalOsRecordId(record_id)
            except ValueError:  # not an id at all (spaces, over-long, NUL)
                return None
            found = await builder.store.get(typed, owner_id=context.user_id)
            if found is None or found.kind != kind or found.owner_id != context.user_id:
                return None
            return found

        @tool(
            f"create_{noun}", f"Create a new {noun.replace('_', ' ')} for this user, "
            f"stored immediately -- not a proposal the user must approve." + create_note,
            *create_params,
            category=ToolCategory.PRODUCTIVITY,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=True,
        )
        async def create(context: ToolContext, **kwargs: Any) -> str:
            now = datetime.now(timezone.utc)
            name = f"create_{noun}"
            fields = _checked(
                kind, {k: v for k, v in kwargs.items() if v is not None}, name,
                _user_zone(context),
            )
            if kind is RecordKind.CALENDAR_EVENT:
                _event_order(fields, name)
            zone = _user_zone(context)
            if kind is RecordKind.TASK and not fields.get("completed"):
                fields = _with_reminder(fields, {}, zone, now, name)
            if kind is RecordKind.HEALTH_RECORD and "record_date" not in fields and zone:
                # "Today" is the user's day, not the server's UTC one: at 01:00 in Riyadh the UTC
                # date is still yesterday, and the app's own logging files under the local day.
                fields["record_date"] = now.astimezone(zone).date().isoformat()
            if kind is RecordKind.HEALTH_RECORD and not any(k in fields for k in _METRIC_FIELDS):
                # A row with a date and nothing else is a blank entry that then blocks that day's
                # real one (health records merge by date).
                raise ToolExecutionError(
                    f"give at least one metric ({', '.join(_METRIC_FIELDS)})", tool=name
                )
            record = PersonalOsRecord(
                id=PersonalOsRecordId.new(), owner_id=context.user_id, kind=kind,
                fields=fields, created_at=now, updated_at=now,
                source=f"agent:{context.agent_id}" if context.agent_id else "kernel",
            )
            try:
                stored = await builder.store.put(record)
            except ValidationError as exc:
                raise ToolExecutionError(exc.message, tool=name) from exc
            if stored is not None and kind is RecordKind.HEALTH_RECORD:
                # Merged onto that day's existing row: say so, with what the day now holds, so the
                # model does not report "logged 500 ml" over a day that now reads 2,000.
                merged = await builder.store.get(stored.id, owner_id=context.user_id)
                shown = ", ".join(
                    f"{k}={merged.fields[k]}" for k in _METRIC_FIELDS
                    if merged is not None and merged.fields.get(k) is not None
                )
                return (f"Added to {noun} {stored.id.value}: that day now shows {shown}."
                        if shown else f"Added to {noun} {stored.id.value}.")
            # A store may keep the record under another id; report the id it can be found under.
            return f"Created {noun} {(stored or record).id.value}."

        @tool(
            f"list_{plural}", f"List this user's {plural.replace('_', ' ')}, most recent first.",
            param("limit", "integer", "Maximum records to return (1-50).", required=False,
                  minimum=1, maximum=50, default=20),
            *list_params,
            category=ToolCategory.PRODUCTIVITY,
            sensitivity=ToolSensitivity.PERSONAL,
            # The person's own records: never read in a team turn (ADR-034 §5).
            tags=(PERSONAL_DATA_TAG, MAY_TAINT_TAG),
        )
        async def list_records(context: ToolContext, limit: int = 20, **kwargs: Any) -> str:
            # A filter reaches the store only when the model asked for one, so a store without it still works.
            filters = {k: v for k, v in kwargs.items() if k == "project_id" and v}
            if "project_id" in filters:
                filters["project_id"] = _project_id(filters["project_id"], f"list_{plural}")
            records = await builder.store.list_for_owner(
                context.user_id, kind=kind, limit=limit, **filters
            )
            if any(r.source == THIRD_PARTY_SYNC_SOURCE for r in records):
                # Text a third party wrote (a Google Tasks title, an invite's description) is in
                # this result: later side effects in the turn need confirmation (AG-033).
                context.tainted = True
            return _list_summary(
                records, empty=f"No {plural.replace('_', ' ')} recorded yet.",
                zone=_user_zone(context),
            )

        record_id_param = param(
            "record_id", "string", f"The {noun}'s id, from create_{noun} or list_{plural}.",
        )

        @tool(
            f"update_{noun}", f"Change one or more fields on an existing {noun.replace('_', ' ')} "
            f"this user owns. Only the fields supplied are changed; the rest are left as they are."
            + update_note,
            record_id_param, *_as_optional(create_params),
            category=ToolCategory.PRODUCTIVITY,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=True,
            audit_target=("record_id",),
        )
        async def update(context: ToolContext, record_id: str, **kwargs: Any) -> str:
            existing = await _owned(context, record_id)
            if existing is None:
                return f"No {noun} found with id {_shown(record_id)[:64]}."
            name = f"update_{noun}"
            changes = _checked(
                kind, {k: v for k, v in kwargs.items() if v is not None}, name,
                _user_zone(context),
            )
            if not changes:
                return f"Nothing to update for {noun} {record_id}."
            now = datetime.now(timezone.utc)
            if kind is RecordKind.TASK:
                asked_done = bool(changes.get("completed"))
                changes = _with_reminder(changes, existing.fields, _user_zone(context), now, name)
            updated = existing.with_fields(changes, updated_at=now)
            if kind is RecordKind.CALENDAR_EVENT:
                _event_order(updated.fields, name)  # the merged event, not just what was sent
            try:
                found = await builder.store.update(updated)
            except ValidationError as exc:
                # The store refused the values (a health day moved onto a day that has one): say so,
                # rather than letting the registry report "failed unexpectedly" with no reason.
                raise ToolExecutionError(exc.message, tool=name) from exc
            if not found:  # deleted since it was read: nothing was updated
                return f"No {noun} found with id {_shown(record_id)[:64]}."
            if kind is RecordKind.TASK and asked_done and not updated.fields.get("completed"):
                following = _in_zone("due_date", updated.fields.get("due_date"), _user_zone(context))
                return f"Marked {noun} {record_id} done for this time. It repeats, and comes back on {following}."
            return f"Updated {noun} {record_id}."

        # Deliberately NOT confirmation-gated (module-readiness TB-01, decided 2026-12-03): these CRUD
        # tools run without a client approval card, and personal-data personas must hold no
        # confirmation-gated tool (tests/unit/test_tools_review_engine.py). A delete is limited to
        # a record this user owns (`_owned`) and is audited (`audit_target`). Gating it means
        # changing that persona rule first, which is a product decision, not a tool flag.
        @tool(
            f"delete_{noun}", f"Delete an existing {noun.replace('_', ' ')} this user owns. Its contents are "
            f"erased and cannot be restored (only an empty marker stays, so their other devices drop it).",
            record_id_param,
            category=ToolCategory.PRODUCTIVITY,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=True,
            audit_target=("record_id",),
        )
        async def delete(context: ToolContext, record_id: str) -> str:
            existing = await _owned(context, record_id)
            if existing is None:
                return f"No {noun} found with id {_shown(record_id)[:64]}."
            if not await builder.store.delete(existing.id, owner_id=context.user_id):
                # Gone between the read and the delete (another device, another call).
                return f"No {noun} found with id {_shown(record_id)[:64]}."
            return f"Deleted {noun} {record_id}."

        builder.tools.append(create)
        builder.tools.append(list_records)
        builder.tools.append(update)
        builder.tools.append(delete)

    return register


class _Builder:
    def __init__(self, store: PersonalOsStore) -> None:
        self.store = store
        self.tools: list = []


_DOMAINS = (
    _domain(
        kind=RecordKind.TASK, noun="task", plural="tasks",
        create_params=(
            param("title", "string", "The task title.", max_length=200),
            param("description", "string", "Optional detail.", required=False, max_length=2000),
            param("due_date", "string", "ISO 8601 date, e.g. '2026-09-01' (the user's own calendar day).", required=False),
            param("remind_at", "string", "ISO 8601 datetime to alert the user's phone, in their own local time, e.g. "
                  "'2026-09-01T14:30:00'. On update, an empty value removes the reminder.", required=False,
                  max_length=40),
            param("repeat", "string", "How often the task and its reminder come round again.", required=False,
                  enum=["never", *REPEATS]),
            param("priority", "string", "Task priority.", required=False,
                  enum=["low", "medium", "high"], default="medium"),
            param("completed", "boolean", "Whether the task is done.", required=False),
            param("project_id", "string", "The id of one of the user's projects this task belongs to; optional. "
                  "On update, an empty value unlinks the task.", required=False, max_length=64),
        ),
        list_params=(
            param("project_id", "string", "Only the tasks that belong to this project.", required=False,
                  max_length=64),
        ),
    ),
    _domain(
        kind=RecordKind.CALENDAR_EVENT, noun="calendar_event", plural="calendar_events",
        create_params=(
            param("title", "string", "The event title.", max_length=200),
            param("start_time", "string", "ISO 8601 datetime the event starts. With no UTC offset it is "
                  "the user's own local time, e.g. '2026-09-01T14:30:00'."),
            param("end_time", "string", "ISO 8601 datetime the event ends, in the same convention."),
            param("description", "string", "Optional detail.", required=False, max_length=2000),
        ),
    ),
    _domain(
        kind=RecordKind.FINANCE_RECORD, noun="finance_record", plural="finance_records",
        create_params=(
            param("type", "string", "Whether this is money in or out.",
                  enum=["expense", "income"]),
            param("amount", "number", "The amount, positive.", minimum=0),
            param("category", "string", "e.g. 'groceries', 'salary'.", required=False,
                  max_length=64),
            param("description", "string", "Optional detail.", required=False, max_length=500),
            param("occurred_at", "string", "ISO 8601 date or datetime of the transaction; "
                  "defaults to now.", required=False),
        ),
    ),
    _domain(
        kind=RecordKind.HEALTH_RECORD, noun="health_record", plural="health_records",
        create_note=(
            " A day has one record: a create for a date that already has one adds to its water, "
            "sleep, exercise and calorie totals (weight is replaced by the new reading)."
        ),
        update_note=(
            " A total given here replaces the stored one; it is not added to -- use "
            "create_health_record to log more."
        ),
        create_params=(
            param("record_date", "string", "ISO 8601 date this entry is for.", required=False),
            param("weight_kg", "number", "Body weight in kg.", required=False, minimum=0),
            param("water_ml", "integer", "Water intake in mL.", required=False, minimum=0),
            param("sleep_minutes", "integer", "Sleep duration in minutes.", required=False,
                  minimum=0),
            param("exercise_minutes", "integer", "Exercise duration in minutes.", required=False,
                  minimum=0),
            param("calories", "integer", "Calories consumed.", required=False, minimum=0),
        ),
    ),
)


def build_personal_os_crud_tools(store: PersonalOsStore) -> list:
    """The create/list/update/delete tool quartet for every personal-OS record kind, backed by
    one store."""
    builder = _Builder(store)
    for register in _DOMAINS:
        register(builder)
    return builder.tools
