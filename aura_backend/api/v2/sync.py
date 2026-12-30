"""Cursor-based delta sync — the architectural centerpiece of the V2 backend
redesign (Doc/V2_BLUEPRINT.md §6/§7). Replaces V1's combination of direct
client-to-Firestore writes and a 577-line hand-rolled per-table LWW sync
engine on the Flutter side with two endpoints:

  GET  /api/v3/sync?since=<cursor>  -> every row changed since `since`,
                                        across every syncable table, in one call
  POST /api/v3/sync                 -> a batch of client mutations, applied
                                        with last-write-wins on `client_updated_at`

**A second writer (ADR-032).** The agent's personal-OS tools write `tasks`, `calendar_events`,
`finance_records` and `health_records` too, through
`aura_core/adapters/postgres_synced_personal_os.py`. `aura_core` may not import this module, so
that adapter restates the rules below in SQL: the owner scope, `sync_txid` on every write, the
server clock as `client_updated_at`, tombstones that blank `*_enc`, and the `health_records`
natural key. Change a rule here and change it there; `test_personal_os_sync_integration.py`
checks the two against each other on a real Postgres. `*_enc` values are AES-GCM under the
user's data key, which the server holds, so they are not opaque to the server any more, although
this endpoint still only stores and returns them.

Postgres becomes the source of truth; the client's local Drift database is
a cache + offline mutation queue, not a second authority.

**The cursor is a transaction id, not a time (audit F-12).** It used to be the application clock
read after the pull's queries, compared against `updated_at` (Postgres `now()`, the *start* time
of the writing transaction). A push that started before a pull and committed after it wrote rows
stamped earlier than that pull's cursor, and no later pull returned them. Now every row carries
`sync_txid`, the id of the transaction that last wrote it, assigned by the database. A pull reads
its snapshot's `xmin` *before* reading any rows -- every transaction with a smaller id has already
committed or aborted -- returns rows `WHERE sync_txid >= since`, and hands back that xmin as the
next cursor. A row the pull could not see belongs to a transaction that was still open, whose id
is therefore at least that xmin, so the next pull returns it. The price is that rows written by
transactions still open at pull time are re-sent once; the client applies every row as an
idempotent upsert, so that is harmless.

**A pull can be paged (INT-013).** A client that sends `limit` gets at most that many rows, plus
`has_more` and an opaque `next_page` token to send instead of `since` for the next page; the
cursor it stores is the one on the last page. A pull without `limit` is capped at `MAX_PULL_LIMIT` rows and
paged the same way (KAN-230); it used to be the whole account in one response. Pages walk the tables in a fixed order and each table by
`(sync_txid, id)`, and the final cursor is the *first* page's snapshot xmin (carried in the
token), so a row written while the pages were being fetched has a txid at or past it and the next
pull returns it -- the same argument as above, stretched over several requests.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ValidationError
from sqlalchemy import DateTime, select, text, tuple_
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError, StatementError
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db.base import get_db, is_configured
from infrastructure.db.models import SYNCABLE_MODELS
from infrastructure.db.user_repo import get_or_create_user as _get_or_create_user
from services import sync_retention
from services.jwt_auth import verify_access_token
from services.user_time import TIMEZONE_HEADER, remember_timezone

router = APIRouter(prefix="/api/v3", tags=["sync"])
logger = logging.getLogger("aura_backend.sync")


def _require_db_configured():
    if not is_configured():
        raise HTTPException(
            status_code=503,
            detail="Postgres sync is not configured (DATABASE_URL unset). See docker-compose.yml's postgres service.",
        )


#: What the reminder job keeps on a task (ADR-091): no device needs it, and none may set it.
_SERVER_ONLY_COLUMNS = frozenset({"reminded_at", "next_remind_at"})


def _row_to_dict(row) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for col in row.__table__.columns:
        if col.name in _SERVER_ONLY_COLUMNS:
            continue
        value = getattr(row, col.name)
        if isinstance(value, datetime):
            value = value.isoformat()
        elif isinstance(value, uuid.UUID):
            value = str(value)
        result[col.name] = value
    return result


def _coerce_value(model, key: str, value: Any) -> Any:
    """Payload values arrive as JSON (strings/numbers); coerce ISO datetime
    strings into real datetimes for DateTime-typed columns so asyncpg can
    bind them."""
    if value is None:
        return None
    column = model.__table__.columns.get(key)
    if column is not None and isinstance(column.type, DateTime) and isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    if column is not None and isinstance(column.type, PG_UUID) and isinstance(value, str):
        try:
            return uuid.UUID(value)
        except ValueError:
            raise _RowError(f"{key} must be a UUID", retryable=False) from None
    return value


# Columns no payload may set. `id`/`user_id` are identity (letting a client set
# them is straightforward IDOR); the timestamps are subtler but worse in
# practice — a client that writes a far-future comparand pins the row
# permanently into the `server has a newer version` branch below and can never
# update it again. `deleted_at` would let an `upsert` silently tombstone (or
# resurrect) a row, bypassing the `op` field entirely.
#
# `client_updated_at` is on this list even though it *is* a client value: it may
# only arrive through the mutation envelope, which is validated, never through
# the free-form payload, which is not.
#
# `sync_txid` is the pull cursor's column; a payload that set it low would hide
# the row from every other device's next pull.
_SERVER_OWNED_COLUMNS = frozenset({
    "id", "user_id", "created_at", "updated_at", "client_updated_at", "deleted_at", "sync_txid",
})


def payload_contract() -> dict[str, dict[str, list[str]]]:
    """What a push payload may and must carry, per table: the client/server contract.

    `columns` are the keys the server writes (any other key is ignored); `required` are the
    columns a new row cannot be inserted without. Checked into the client as
    `aura_client/test/fixtures/sync_payload_contract.json` and asserted on both sides, because
    the two drifted once already: the client sent memories as `content_enc` to a `fact_enc NOT
    NULL` column, so every saved memory was a row the server could never accept (F-13).
    """
    contract: dict[str, dict[str, list[str]]] = {}
    for table, model in sorted(SYNCABLE_MODELS.items()):
        writable = [c for c in model.__table__.columns if c.name not in _SERVER_OWNED_COLUMNS | _SERVER_ONLY_COLUMNS]
        contract[table] = {
            "columns": sorted(c.name for c in writable),
            "required": sorted(
                c.name for c in writable
                if not c.nullable and c.default is None and c.server_default is None
            ),
        }
    return contract


def conflict_comparand(existing) -> datetime:
    """The timestamp an incoming mutation must beat to be applied.

    Returns the row's *client* clock, because that is what the incoming mutation carries. Using
    `updated_at` here -- the server's write time -- is the bug this function exists to prevent:
    it rejected any mutation whose client timestamp predated the last server write, which for an
    offline-first client is the normal case rather than a conflict. Edit on a plane, sync on
    landing, and the server refuses the edit for being older than its own record of receiving the
    previous one. The client saw HTTP 200 and a per-mutation `conflict` it did not inspect, so the
    change disappeared with nothing surfacing as an error.

    Falls back to `updated_at` when `client_updated_at` is NULL, which is every row written before
    that column existed. Returning epoch for those instead would make each one writable by an
    arbitrarily stale mutation; falling back preserves exactly the previous behaviour until the
    row's first write populates the column.

    A free function so the rule is testable without a database -- the case that exposed the bug
    needed Postgres, which is why it went unnoticed for so long.
    """
    return existing.client_updated_at or existing.updated_at


#: How far ahead of the server clock a client's `client_updated_at` may claim to be. LWW compares
#: client clocks, so an unbounded value let one device whose clock ran a day fast write rows no
#: correctly-clocked device could update for a day (F-12, FL-15). Five minutes absorbs ordinary
#: NTP drift; anything further ahead is clamped to it.
CLIENT_CLOCK_SKEW_ALLOWANCE = timedelta(minutes=5)

#: Prefix of a transaction-id cursor. Anything else -- including every timestamp cursor a client
#: stored before this format existed -- is read as "no cursor", which means one full sync.
CURSOR_PREFIX = "txid:"

#: The pull's snapshot bounds. Read before any row: see the module docstring for why the order
#: matters, and `encode_cursor` for what is done with each.
_SNAPSHOT_SQL = text(
    "SELECT pg_snapshot_xmin(s)::text::bigint AS xmin, pg_snapshot_xmax(s)::text::bigint AS xmax "
    "FROM pg_current_snapshot() AS s"
)


def encode_cursor(xmin: int) -> str:
    return f"{CURSOR_PREFIX}{xmin}"


def decode_cursor(since: Optional[str], *, xmax: int) -> Optional[int]:
    """The transaction id to resume from, or None for a full sync.

    None when there is no cursor, when it is not a transaction-id cursor (a client upgrading from
    the timestamp format, whose stored cursor may already have skipped rows -- a full sync is
    exactly what repairs that), and when it is *ahead* of the database's own next transaction
    id. That last case cannot happen on the database that issued the cursor, since transaction
    ids only grow; it means the data was moved to a new cluster (dump and restore) whose counter
    restarted lower, and resuming from the stale cursor would skip every new write until the
    counter caught up.
    """
    if not since or not since.startswith(CURSOR_PREFIX):
        return None
    try:
        value = int(since[len(CURSOR_PREFIX):])
    except ValueError:
        return None
    if value < 0 or value > xmax:
        return None
    return value


#: Prefix of a page token (`next_page`). Its fields, dot-separated: the `since` txid the pull
#: started from (`-` for a full sync), the cursor the last page will hand back, the index of the
#: table to resume in (`_PULL_TABLES`), and the `(sync_txid, id)` last returned from it (`-` when
#: the table starts afresh). Not signed: every field only narrows a query already scoped to the
#: caller's own rows, so a forged token can at worst re-send or skip the forger's own data.
PAGE_PREFIX = "page1."

#: Upper bound on `limit`, so one request stays well inside the client's timeout.
MAX_PULL_LIMIT = 5000

#: The paged pull walks the tables in this order and its page token records a position in it, so
#: the order is part of the protocol: a token minted by one gateway instance is read by another
#: mid-deploy. Sorting the whole set would have slid every existing table's index when a table
#: sorting earlier was added (`conversations` between `calendar_events` and `finance_records`),
#: and a pull in flight across that deploy would resume in the wrong table. So the tables that
#: existed when this was written keep their original (sorted) positions, and every table added
#: since is appended after them.
_LEGACY_PULL_TABLES = frozenset({
    "calendar_events", "finance_records", "goals", "health_records", "memories", "messages",
    "projects", "tasks",
})
_PULL_TABLES: tuple[str, ...] = (
    tuple(sorted(name for name in SYNCABLE_MODELS if name in _LEGACY_PULL_TABLES))
    + tuple(sorted(name for name in SYNCABLE_MODELS if name not in _LEGACY_PULL_TABLES))
)


class PageToken(BaseModel):
    since: Optional[int]
    cursor: int
    table: int
    after_txid: Optional[int] = None
    after_id: Optional[uuid.UUID] = None


def encode_page(token: PageToken) -> str:
    def part(value) -> str:
        return "-" if value is None else str(value)

    return PAGE_PREFIX + ".".join(
        part(v) for v in (token.since, token.cursor, token.table, token.after_txid, token.after_id)
    )


def decode_page(page: Optional[str], *, xmax: int) -> Optional[PageToken]:
    """The page to resume, or None when there is no token or it cannot be honoured here -- the
    pull then starts over from its first page, which is always safe: the client applies rows
    idempotently and stores the cursor only from the last page. A token whose txids are ahead of
    this database came from another cluster, as for `decode_cursor`."""
    if not page or not page.startswith(PAGE_PREFIX):
        return None
    fields = page[len(PAGE_PREFIX):].split(".")
    if len(fields) != 5:
        return None
    since, cursor, table, after_txid, after_id = (None if f == "-" else f for f in fields)
    try:
        token = PageToken(
            since=None if since is None else int(since),
            cursor=int(cursor),
            table=int(table),
            after_txid=None if after_txid is None else int(after_txid),
            after_id=None if after_id is None else uuid.UUID(after_id),
        )
    except (TypeError, ValueError, ValidationError):
        return None
    if (token.after_txid is None) != (token.after_id is None):
        return None
    if not 0 <= token.table < len(_PULL_TABLES):
        return None
    for value in (token.since, token.cursor, token.after_txid):
        if value is not None and not 0 <= value <= xmax:
            return None
    if token.since is not None and token.since > token.cursor:
        return None
    return token


def bounded_client_clock(value: datetime, *, now: datetime) -> datetime:
    """`client_updated_at` as the LWW rule may use it: aware, and at most
    `CLIENT_CLOCK_SKEW_ALLOWANCE` ahead of the server.

    Clamped rather than rejected, so a device with a fast clock still gets its edit applied; it
    just cannot claim a comparand further in the future than every honest device can reach within
    a few minutes. A naive value is read as UTC, which is what the client sends.
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return min(value, now + CLIENT_CLOCK_SKEW_ALLOWANCE)


#: How far from the server clock a client's creation time may sit and still be kept (INT-110).
#: A day ahead absorbs any device clock that is merely wrong rather than hostile; a month back
#: covers an outbox that was offline that long. Outside the window the server clock is used.
#: `created_at` only orders a user's own rows for display -- it is never a conflict comparand --
#: so the window is about plausibility, not about who wins a write.
CREATED_AT_FUTURE_ALLOWANCE = timedelta(hours=24)
CREATED_AT_PAST_ALLOWANCE = timedelta(days=30)


def _plausible_creation(value: Any, *, now: datetime) -> Optional[datetime]:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    if now - CREATED_AT_PAST_ALLOWANCE <= value <= now + CREATED_AT_FUTURE_ALLOWANCE:
        return value
    return None


def creation_time(sent: Any, client_clock: Optional[datetime], *, now: datetime) -> datetime:
    """The `created_at` a new row is inserted with (INT-110).

    It used to be left to the column default, `now()`: the push transaction's *start* time, one
    value for every row of a batch. A device that queued a conversation offline and synced it in
    one push gave every message the same creation time, so another device -- which orders by
    `created_at` -- showed them in arbitrary order. The client's own time is kept instead: the
    payload's `created_at` when it sends one, else the envelope clock it queued the row with
    (today's client sends no `created_at`; its clock is taken when the row is queued, which for
    an append-only row like a message is when it was written). Either is used only inside the
    `CREATED_AT_*_ALLOWANCE` window; otherwise the server clock.
    """
    for candidate in (sent, client_clock):
        value = _plausible_creation(candidate, now=now)
        if value is not None:
            return value
    return now


class SyncPullResponse(BaseModel):
    data: dict[str, list[dict[str, Any]]]
    #: The cursor to store. On a page with `has_more`, the cursor the pull started from (empty for
    #: a full sync): a client must store only the last page's.
    cursor: str
    #: More rows remain; fetch them with `page=next_page`. Always False on an unpaged pull.
    has_more: bool = False
    next_page: Optional[str] = None
    #: True when the cursor the device sent is at or below the tombstone purge watermark: a delete
    #: it never saw may have been purged, so it must discard its synced rows and pull from scratch
    #: (KAN-230). The response then carries no rows and an empty cursor. A client that does not know
    #: the flag stores the empty cursor and the next pull is a full one, which still repairs it.
    resync_required: bool = False


class SyncMutation(BaseModel):
    table: str
    op: Literal["upsert", "delete"]
    id: str  # client-generated UUID — makes retries idempotent
    client_updated_at: datetime
    payload: Optional[dict[str, Any]] = None


#: Upper bound on mutations in one push (F40). Each one is a SAVEPOINT, a row lock held to the
#: end of the request and an entry in the response, inside one transaction; without a bound the
#: request size was limited only by the body size. The client sends `SyncClient.pushBatchSize`
#: (100) per request, and answers a refused batch by resending its rows one at a time.
MAX_PUSH_MUTATIONS = 500


class SyncPushRequest(BaseModel):
    # Validated one by one inside push_sync rather than here. Typed as `list[SyncMutation]`, one
    # malformed mutation (an unparseable `client_updated_at`, an unknown `op`) failed validation
    # of the whole request with a 422 -- the same batch-wide poison pill as an exception mid-loop
    # (F-11), just raised earlier.
    mutations: list[dict[str, Any]]


class SyncMutationResult(BaseModel):
    id: str
    table: str
    status: Literal["applied", "conflict", "error"]
    detail: Optional[str] = None
    #: On `error` only. False means the same mutation will fail the same way every time (bad
    #: data, unknown table, an id that is not a UUID), so the client should stop resending it
    #: and surface it; True means it may succeed later (a constraint that depends on another row
    #: arriving first).
    retryable: Optional[bool] = None
    #: Set when the mutation was stored under a different id than the one sent: a natural-key
    #: merge (`_NATURAL_KEYS`). The client re-keys its local row.
    server_id: Optional[str] = None
    #: The server's row as it now stands, on `conflict` and on a natural-key merge. A conflict
    #: used to be resolved only "by the next pull" -- but the next pull resumes from a cursor
    #: the unchanged server row may already be behind, so the device kept its rejected edit
    #: forever (FL-15). With the row in hand the client can converge immediately.
    row: Optional[dict[str, Any]] = None


@router.get("/sync", response_model=SyncPullResponse, response_model_exclude_none=True)
async def pull_sync(
    since: Optional[str] = None,
    limit: Optional[int] = Query(default=None, ge=1),
    page: Optional[str] = None,
    client_timezone: Optional[str] = Header(default=None, alias=TIMEZONE_HEADER),
    user_info: dict = Depends(verify_access_token),
    db: AsyncSession = Depends(get_db),
):
    """One round trip for a full delta sync across every domain table, or one page of it.

    `since` is the opaque cursor a previous pull returned. The new cursor is this pull's snapshot
    xmin, read before any row (module docstring). The response is one page of at most
    `MAX_PULL_LIMIT` rows -- `limit` (capped there) or, when omitted, that maximum -- and
    `page=<next_page>` fetches the next one (INT-013). A cursor behind the tombstone purge
    watermark answers `resync_required` (KAN-230).
    """
    _require_db_configured()
    user = await _get_or_create_user(db, user_info)
    remember_timezone(user, client_timezone)  # a repeating reminder keeps the person's own clock (ADR-091)

    snapshot = (await db.execute(_SNAPSHOT_SQL)).one()

    # Never an unbounded response (KAN-230): a pull without `limit` used to return the whole
    # account in one body. It is now the first page of a paged pull, `has_more`/`next_page` say so,
    # and every shipped client already sends `limit` (`SyncClient.pullPageSize`).
    limit = MAX_PULL_LIMIT if limit is None else min(limit, MAX_PULL_LIMIT)
    token = decode_page(page, xmax=snapshot.xmax)
    if token is None:
        # The first page of a pull (a valid token is a continuation, already past this check).
        since_txid = decode_cursor(since, xmax=snapshot.xmax)
        watermark = await sync_retention.read_watermark(db)
        if watermark is not None and since_txid is not None and since_txid <= watermark:
            # The cursor predates a purge of tombstones: this device may never have heard of a
            # delete that no longer exists as a row. No rows are sent; it starts over.
            await db.commit()
            logger.info("sync pull behind the tombstone watermark; full resync required")
            return SyncPullResponse(
                data={name: [] for name in SYNCABLE_MODELS}, cursor="", resync_required=True)
        token = PageToken(since=since_txid, cursor=snapshot.xmin, table=0)

    data = {name: [] for name in SYNCABLE_MODELS}
    remaining = limit
    next_token: Optional[PageToken] = None
    for index in range(token.table, len(_PULL_TABLES)):
        table_name = _PULL_TABLES[index]
        model = SYNCABLE_MODELS[table_name]
        stmt = select(model).where(model.user_id == user.id)
        if token.since is not None:
            stmt = stmt.where(model.sync_txid >= token.since)
        if index == token.table and token.after_txid is not None:
            stmt = stmt.where(tuple_(model.sync_txid, model.id) > tuple_(token.after_txid, token.after_id))
        # One row more than fits says whether this table has more.
        stmt = stmt.order_by(model.sync_txid, model.id).limit(remaining + 1)
        rows = (await db.execute(stmt)).scalars().all()
        taken = rows[:remaining]
        data[table_name] = [_row_to_dict(r) for r in taken]
        remaining -= len(taken)
        if len(rows) > len(taken):
            last = taken[-1]
            next_token = token.model_copy(update={"table": index, "after_txid": last.sync_txid, "after_id": last.id})
            break
        if remaining == 0 and index + 1 < len(_PULL_TABLES):
            next_token = token.model_copy(update={"table": index + 1, "after_txid": None, "after_id": None})
            break

    await db.commit()
    if next_token is None:
        return SyncPullResponse(data=data, cursor=encode_cursor(token.cursor))
    return SyncPullResponse(
        data=data,
        cursor=encode_cursor(token.since) if token.since is not None else "",
        has_more=True,
        next_page=encode_page(next_token),
    )


#: Tables where a second client-minted id for the same logical record is expected, keyed by the
#: columns that identify that record. `health_records` is one row per user per day
#: (`uq_health_records_user_date`), but every device mints its own uuid for "today"; the second
#: device's insert hit the unique constraint and, with no per-mutation isolation, failed the
#: whole batch on every sync from then on (F-11). The incoming mutation is merged onto the row
#: that already holds the key instead, under the same last-write-wins rule as any other update.
_NATURAL_KEYS: dict[str, tuple[str, ...]] = {
    "health_records": ("record_date",),
    # One metadata row per chat (`uq_conversations_user_key`), but every device that pins or
    # renames a chat offline mints its own uuid for it. Same shape as `health_records` above.
    "conversations": ("conversation_key",),
}


def _drop_tombstone_content(row) -> None:
    """Drop a tombstoned row's content (audit F-07).

    The tombstone itself has to stay, so every other device learns of the delete on its next
    pull; the user's encrypted text does not. A delete used to keep the full ciphertext on the
    server indefinitely behind `deleted_at`. NOT NULL columns get the empty string.
    """
    for column in row.__table__.columns:
        if column.name.endswith("_enc"):
            setattr(row, column.name, None if column.nullable else "")


class _RowError(Exception):
    def __init__(self, detail: str, *, retryable: bool) -> None:
        super().__init__(detail)
        self.detail = detail
        self.retryable = retryable


async def _require_own_project(db: AsyncSession, table: str, user_id, payload: dict[str, Any]) -> None:
    """A task's ``project_id`` must not name another person's project (KAN-328).

    A project that does not exist *yet* is left to the foreign key, which reports a retryable error:
    the project may simply not have arrived (the same rule goals follow). One that exists under
    another account is refused for good. A deleted project of the caller's still counts: Undo of a
    project delete restores the project and its tasks in one batch, in any order."""
    value = payload.get("project_id") if table == "tasks" else None
    if value in (None, ""):
        return
    try:
        project_id = uuid.UUID(str(value))
    except ValueError:
        raise _RowError("project_id must be a UUID", retryable=False) from None
    project = SYNCABLE_MODELS["projects"]
    owner = (await db.execute(select(project.user_id).where(project.id == project_id))).scalar_one_or_none()
    if owner is not None and owner != user_id:
        raise _RowError("project not found", retryable=False)


async def _natural_key_twin(db: AsyncSession, model, table: str, user_id, payload: dict[str, Any]):
    keys = _NATURAL_KEYS.get(table)
    if not keys or any(payload.get(k) is None for k in keys):
        return None
    stmt = (
        select(model).where(model.user_id == user_id)
        .with_for_update()  # as `_apply_mutation`'s own read (F31)
        .execution_options(populate_existing=True)
    )
    for key in keys:
        stmt = stmt.where(getattr(model, key) == _coerce_value(model, key, payload[key]))
    return (await db.execute(stmt)).scalars().first()


def is_stale(existing, client_clock: datetime, *, written_in_batch: Optional[datetime] = None) -> bool:
    """Whether an incoming mutation loses to the row the server holds.

    Ties lose: across requests the server cannot tell one device's newer change from another
    device's concurrent one carrying the same clock, and re-applying an identical mutation would
    resurrect a row a concurrent delete had just tombstoned.

    The one exception is a row an earlier mutation *of this same batch* wrote with that same
    clock (`written_in_batch`). A batch is one device's outbox, sent in the order its user made
    the changes, so the later mutation is the newer one. The client's clock is stored in whole
    seconds, and without this a save followed within the second by a delete ("save, then
    forget") lost the delete as a conflict and the row stayed alive (INT-001). The client also
    keeps its clock strictly increasing per row, which covers the same two changes split across
    two pushes, where this rule cannot help.
    """
    comparand = conflict_comparand(existing)
    if comparand > client_clock:
        return True
    return comparand == client_clock and written_in_batch != client_clock


async def _apply_mutation(
    db: AsyncSession, user_id, raw: dict[str, Any], *, now: datetime,
    written: Optional[dict[tuple[str, uuid.UUID], datetime]] = None,
) -> SyncMutationResult:
    """One mutation, inside the caller's SAVEPOINT. Returns a result, or raises for the caller
    to roll the savepoint back and report the row as an error.

    `written` maps each row an earlier mutation of this batch applied to the clock it wrote
    (`is_stale`). Only the caller adds to it, once the savepoint has been released."""
    written = written if written is not None else {}
    try:
        mutation = SyncMutation.model_validate(raw)
    except ValidationError as exc:
        fields = ", ".join(sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()}))
        raise _RowError(f"invalid mutation: {fields}", retryable=False) from None

    def result(status, **fields) -> SyncMutationResult:
        return SyncMutationResult(id=mutation.id, table=mutation.table, status=status, **fields)

    model = SYNCABLE_MODELS.get(mutation.table)
    if model is None:
        raise _RowError("unknown table", retryable=False)
    try:
        row_id = uuid.UUID(mutation.id)
    except ValueError:
        raise _RowError("id must be a UUID", retryable=False) from None

    client_clock = bounded_client_clock(mutation.client_updated_at, now=now)
    payload = mutation.payload or {}
    # populate_existing: an earlier mutation in this batch may have flushed this row, leaving its
    # server-generated columns expired -- and an expired attribute cannot lazy-load under asyncio.
    #
    # FOR UPDATE (F31): the LWW decision below is a read-then-write, and two pushes of the same
    # row used to make it concurrently. Each read the committed version, each judged itself
    # newer, and whichever committed last won -- an older edit could overwrite a newer one. The
    # lock makes a second push wait for the first to commit and then read *its* version, so the
    # comparison is against what is really there. The lock lasts until the push commits (or until
    # this row's savepoint rolls back), and one push already took the same lock at its UPDATE.
    existing = await db.get(model, row_id, populate_existing=True, with_for_update=True)

    if existing is not None and existing.user_id != user_id:
        raise _RowError("not owned by this user", retryable=False)

    merged = False
    if existing is None and mutation.op == "upsert":
        existing = await _natural_key_twin(db, model, mutation.table, user_id, payload)
        merged = existing is not None

    if mutation.op == "upsert" and existing is not None and not merged and existing.deleted_at is not None:
        # A deleted id stays deleted, whatever the clocks say (INT-005). The client never
        # re-inserts an id it deleted (`undoable_deletes.dart` defers the delete instead), so
        # this is an edit from a device that had not yet heard of the delete. Writing it used to
        # answer `applied` while the row stayed deleted -- the client dropped the edit as saved
        # and its next pull deleted the row anyway -- and put the edit's ciphertext back onto the
        # tombstone, undoing F-07. A conflict carrying the tombstone says what happened, and the
        # client applies it as a local delete. The natural-key merge is different: a new id for
        # the key is a new record, so it revives the row (as the personal-OS adapter's `revive`).
        return result("conflict", detail="deleted on the server", row=_row_to_dict(existing))

    if existing is not None and is_stale(
        existing, client_clock, written_in_batch=written.get((mutation.table, existing.id)),
    ):
        return result(
            "conflict", detail="server has a newer version",
            server_id=str(existing.id) if merged else None, row=_row_to_dict(existing),
        )

    if mutation.op == "delete":
        if existing is not None:
            existing.deleted_at = now
            existing.client_updated_at = client_clock
            _drop_tombstone_content(existing)
    else:
        # Before the row is built: this reads, and a read would flush a half-written row.
        await _require_own_project(db, mutation.table, user_id, payload)
        if existing is None:
            # The creation time is set once, here; `created_at` stays out of the payload loop
            # below (`_SERVER_OWNED_COLUMNS`), so no later upsert can move it (INT-110).
            existing = model(
                id=row_id, user_id=user_id,
                created_at=creation_time(payload.get("created_at"), mutation.client_updated_at, now=now),
            )
            db.add(existing)
        elif merged:
            # A new record for a key whose previous holder was deleted: the newer write is a new
            # record, not an edit of the tombstone.
            existing.deleted_at = None
        columns = model.__table__.columns
        for key, value in payload.items():
            # Columns only: `hasattr` also matched ORM internals (`metadata`, `registry`, ...).
            if key in _SERVER_OWNED_COLUMNS or key in _SERVER_ONLY_COLUMNS or key not in columns:
                continue
            setattr(existing, key, _coerce_value(model, key, value))
        # Set after the payload loop, so it records the envelope's value and cannot be
        # overwritten by a payload key of the same name. Without this the comparand would stay
        # NULL and every row would fall back to the server clock.
        existing.client_updated_at = client_clock

    # Flushed here, inside the savepoint, so a constraint violation fails this row and not the
    # batch's final commit.
    await db.flush()
    if merged:
        await db.refresh(existing)
        return result("applied", server_id=str(existing.id), row=_row_to_dict(existing))
    return result("applied")


#: SQLSTATEs meaning "another writer holds this row", never "this value is bad": deadlock victim,
#: serialization failure, lock timeout. Postgres aborts only the mutation's SAVEPOINT.
_LOCK_CONFLICT_SQLSTATES = frozenset({"40P01", "40001", "55P03"})


def _lock_conflict(exc: BaseException) -> bool:
    """Whether ``exc`` is a row-lock conflict with a concurrent push. F31's row locks are taken in
    the order each client sends its mutations, so two devices can deadlock."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        for attr in ("sqlstate", "pgcode"):
            if getattr(current, attr, None) in _LOCK_CONFLICT_SQLSTATES:
                return True
        current = getattr(current, "orig", None) or current.__cause__
    return False


def _is_upsert(raw: dict[str, Any]) -> bool:
    return str(raw.get("op", "upsert")).lower() != "delete"


async def _row_exists(db: AsyncSession, user_id, raw: dict[str, Any]) -> bool:
    """Whether the mutation edits a row the person already has (so it adds no row)."""
    model = SYNCABLE_MODELS.get(str(raw.get("table", "")))
    try:
        row_id = uuid.UUID(str(raw.get("id", "")))
    except ValueError:
        return False
    if model is None:
        return False
    found = (await db.execute(
        select(model.id).where(model.id == row_id, model.user_id == user_id)
    )).first()
    return found is not None


@router.post("/sync", response_model=list[SyncMutationResult], response_model_exclude_none=True)
async def push_sync(
    body: SyncPushRequest,
    client_timezone: Optional[str] = Header(default=None, alias=TIMEZONE_HEADER),
    user_info: dict = Depends(verify_access_token),
    db: AsyncSession = Depends(get_db),
):
    """Applies a batch of outbox mutations with last-write-wins on `client_updated_at`.

    A mutation whose `id` already exists with an equal-or-newer client clock is reported as a
    conflict, carrying the server's row, instead of silently overwriting it -- unless an earlier
    mutation of this batch wrote that row with the same clock (`is_stale`, INT-001). An upsert
    onto a deleted id is a conflict carrying the tombstone (INT-005).

    **Each mutation stands alone (F-11).** It runs in its own SAVEPOINT; a bad value, a
    constraint violation or a malformed envelope rolls back that one mutation and reports it as
    `error`, and the rest of the batch still applies. Previously the only per-row failures were
    the three checked up front; anything else -- an unparseable date, the per-day health
    constraint -- raised out of the loop, the whole request was a 500, and since the client keeps
    its outbox on a failed push and used to stop before pulling, one bad row stalled that
    device's sync in both directions for good. Connection-level failures still fail the request:
    those are not about the row, and nothing after them could commit anyway.
    """
    _require_db_configured()
    if len(body.mutations) > MAX_PUSH_MUTATIONS:
        # Before any row is read: the size of the request is the whole reason to refuse it.
        raise HTTPException(status_code=413, detail={
            "error": "too_many_mutations",
            "detail": f"at most {MAX_PUSH_MUTATIONS} mutations per push; send the rest in further pushes",
            "limit": MAX_PUSH_MUTATIONS,
            "received": len(body.mutations),
        })
    user = await _get_or_create_user(db, user_info)
    remember_timezone(user, client_timezone)
    user_id = user.id
    now = datetime.now(timezone.utc)

    results: list[SyncMutationResult] = []
    written: dict[tuple[str, uuid.UUID], datetime] = {}
    quota = sync_retention.quota_from_env()
    usage = await sync_retention.usage_for(db, user_id) if (quota.max_rows or quota.max_ciphertext_bytes) else None
    for raw in body.mutations:
        if usage is not None and _is_upsert(raw):
            growth = sync_retention.payload_ciphertext_bytes(raw.get("payload") if isinstance(raw.get("payload"), dict) else None)
            refusal = quota.refusal(usage, adding_bytes=growth)
            if refusal and not await _row_exists(db, user_id, raw):
                # A new row would push the person past their quota. Edits to rows they already
                # have, and deletes, are never refused: they must always be able to get under it.
                results.append(SyncMutationResult(
                    id=str(raw.get("id", "")), table=str(raw.get("table", "")),
                    status="error", detail=refusal, retryable=False))
                continue
        try:
            async with db.begin_nested():
                outcome = await _apply_mutation(db, user_id, raw, now=now, written=written)
            results.append(outcome)
            if outcome.status == "applied" and usage is not None and _is_upsert(raw):
                # Conservative: an edit counts as growth too. The next push measures afresh.
                usage.rows += 1
                usage.ciphertext_bytes += sync_retention.payload_ciphertext_bytes(
                    raw.get("payload") if isinstance(raw.get("payload"), dict) else None)
            if outcome.status == "applied":
                # Validated already, or it could not have applied.
                clock = bounded_client_clock(SyncMutation.model_validate(raw).client_updated_at, now=now)
                written[(outcome.table, uuid.UUID(outcome.server_id or outcome.id))] = clock
            continue
        except _RowError as exc:
            detail, retryable = exc.detail, exc.retryable
        except StatementError as exc:
            if _lock_conflict(exc):
                # Another device's push holds this row. Only this mutation's SAVEPOINT was
                # aborted; the client sends it again on its next push, once that writer is done.
                # It used to fall through to "invalid value", not retryable, and the edit was
                # parked for good.
                logger.info("sync mutation lost a row-lock conflict: %s", str(exc)[:200])
                detail, retryable = "row busy with a concurrent edit", True
            elif isinstance(exc, (OperationalError, InterfaceError)):
                raise
            elif isinstance(exc, IntegrityError):
                # Possibly ordering (a goal whose project has not arrived yet), so worth a retry.
                logger.info("sync mutation violated a constraint: %s", str(exc.orig)[:300])
                detail, retryable = "violates a database constraint", True
            else:  # DataError and other statement failures: the value itself
                logger.info("sync mutation carried an invalid value: %s", str(exc)[:300])
                detail, retryable = "invalid value in payload", False
        except (ValueError, TypeError) as exc:
            logger.info("sync mutation carried an invalid value: %s", str(exc)[:300])
            detail, retryable = "invalid value in payload", False
        results.append(SyncMutationResult(
            id=str(raw.get("id", "")), table=str(raw.get("table", "")),
            status="error", detail=detail, retryable=retryable,
        ))

    await db.commit()
    return results
