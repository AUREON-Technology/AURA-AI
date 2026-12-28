"""Cloud-session telemetry (ADR-072, WP-11, NFR-004): stable log events and bounded metrics.

One place owns the event names and the label vocabularies, so a dashboard or alert is derived from
a short catalogue (``docs/deployment/cloud-sessions-observability.md``) rather than from grepping.

Rules this module enforces for every caller:

* **Never raises.** Observation must not fail a turn, a save or a request.
* **No personal data in a log line or a label.** A person appears only as ``owner_ref`` (a salted
  hash, joinable across lines, not reversible to an address or token); a chat session key (which
  embeds the owner) only as ``session_ref``. Repository names, titles, text, tokens and sandbox
  output are never passed in. The cloud session id, run id, vendor sandbox id and workspace key are
  random or hashed identifiers, not personal data, and are logged as given.
* **Bounded cardinality.** Metric labels come from the closed sets below; anything else is folded
  into ``other``. ``owner``/``session``/``run`` are never labels.
* **Neutral when off.** Everything here is called only from code that runs when a cloud feature is
  in use, and every metric is labelled, so a deployment with the flags off exports no new series.

Log lines carry the request's ``correlation_id`` automatically (``LogContext``), so a sandbox line
logged inside a turn joins to that turn without the sandbox adapter knowing about turns.
"""

from __future__ import annotations

import hashlib
from typing import Any

from .logging import get_logger

__all__ = [
    "CloudTelemetry", "EVENTS", "REFUSAL_CODES", "REFUSAL_SOURCES", "SANDBOX_OPS", "SANDBOX_OUTCOMES",
    "SESSION_EVENTS", "TURN_OUTCOMES", "owner_ref", "ref",
]

logger = get_logger("cloud")

# -- stable event names (a rename is a breaking change for every alert and saved search) -------
EVENTS = {
    "session_created": "cloud.session.created",
    "session_reused": "cloud.session.reused",
    "session_archived": "cloud.session.archived",
    "session_deleted": "cloud.session.deleted",
    "turn_started": "cloud.turn.started",
    "turn_finished": "cloud.turn.finished",
    "turn_interrupted": "cloud.turn.interrupted",
    "turn_stop_requested": "cloud.turn.stop_requested",
    "refusal": "cloud.eligibility.refused",
    "sandbox_op": "cloud.sandbox.operation",
    "orphans_found": "cloud.sandbox.orphans",
}

SESSION_EVENTS = ("created", "reused", "archived", "deleted")
REFUSAL_CODES = (
    "engineer_not_entitled", "cloud_unavailable", "cloud_not_in_plan", "github_not_connected",
    "cloud_consent_required", "sandbox_hours_exhausted", "sandbox_capacity",
)
#: ``gate`` is the per-request eligibility rule (WP-04); ``allowance`` is the admission check the
#: workspace manager runs when a tool call needs a sandbox (WP-05).
REFUSAL_SOURCES = ("gate", "allowance")
TURN_OUTCOMES = ("done", "failed", "stopped", "interrupted", "waiting_approval")
SANDBOX_OPS = ("allocate", "restore", "checkpoint", "release")
SANDBOX_OUTCOMES = ("ok", "failed", "checkpoint_missing", "lost", "raced")

_SALT = b"aura.cloud.telemetry.v1\x00"


def ref(value: str) -> str:
    """A short, stable, non-reversible reference for an identifier that must not be logged raw."""
    return hashlib.sha256(_SALT + str(value).encode("utf-8")).hexdigest()[:12]


def owner_ref(owner_id: str | None) -> str:
    return "" if not owner_id else "o_" + ref(owner_id)


def _bounded(value: str | None, allowed: tuple[str, ...]) -> str:
    return value if value in allowed else "other"


class CloudTelemetry:
    """Facade over the metric catalogue and the structured log for cloud sessions.

    ``metrics`` is the container's :class:`~aura_core.observability.metrics.Metrics` (or ``None``:
    the logs still flow).
    """

    def __init__(self, metrics: Any = None) -> None:
        self._metrics = metrics

    # -- plumbing ----------------------------------------------------------------------------

    def _log(self, level: str, event_key: str, **fields: Any) -> None:
        try:
            name = EVENTS[event_key]
            getattr(logger, level)(name, extra={"event": name, **{k: v for k, v in fields.items() if v is not None}})
        except Exception:  # pragma: no cover - observation never fails the caller
            pass

    def _metric(self, apply: Any) -> None:
        if self._metrics is None:
            return
        try:
            apply(self._metrics)
        except Exception:  # pragma: no cover
            logger.debug("cloud metric update failed", exc_info=True)

    # -- sessions ----------------------------------------------------------------------------

    def session_event(self, event: str, *, session_id: str, owner_id: str) -> None:
        label = _bounded(event, SESSION_EVENTS)
        self._metric(lambda m: m.cloud_session_events_total.labels(event=label).inc())
        if label != "other":
            self._log("info", f"session_{label}", session_id=session_id, owner_ref=owner_ref(owner_id))

    # -- eligibility -------------------------------------------------------------------------

    def refusal(self, code: str, *, source: str, owner_id: str | None = None) -> None:
        code_l, source_l = _bounded(code, REFUSAL_CODES), _bounded(source, REFUSAL_SOURCES)
        self._metric(lambda m: m.cloud_refusals_total.labels(code=code_l, source=source_l).inc())
        self._log("info", "refusal", code=code_l, source=source_l, owner_ref=owner_ref(owner_id))

    # -- turns -------------------------------------------------------------------------------

    def turn_started(self, *, run_id: str, owner_id: str, session_key: str | None) -> None:
        self._log("info", "turn_started", run_id=run_id, owner_ref=owner_ref(owner_id),
                  session_ref=None if session_key is None else ref(session_key))

    def turn_finished(
        self, *, run_id: str, owner_id: str, session_key: str | None, outcome: str, seconds: float,
        reconciled: bool = False,
    ) -> None:
        label = _bounded(outcome, TURN_OUTCOMES)
        seconds = max(0.0, float(seconds))
        self._metric(lambda m: (
            m.turn_runs_total.labels(outcome=label).inc(),
            m.turn_run_duration.labels(outcome=label).observe(seconds),
        ))
        key = "turn_interrupted" if label == "interrupted" else "turn_finished"
        self._log("warning" if label in ("failed", "interrupted") else "info", key,
                  run_id=run_id, owner_ref=owner_ref(owner_id),
                  session_ref=None if session_key is None else ref(session_key),
                  outcome=label, duration_s=round(seconds, 3), reconciled=reconciled)

    def turn_stop_requested(self, *, run_id: str, owner_id: str) -> None:
        self._log("info", "turn_stop_requested", run_id=run_id, owner_ref=owner_ref(owner_id))

    # -- sandboxes ---------------------------------------------------------------------------

    def sandbox_op(
        self, op: str, outcome: str, *, seconds: float | None = None, key: str | None = None,
        sandbox_id: str | None = None,
    ) -> None:
        op_l, outcome_l = _bounded(op, SANDBOX_OPS), _bounded(outcome, SANDBOX_OUTCOMES)

        def apply(m: Any) -> None:
            m.cloud_sandbox_ops_total.labels(op=op_l, outcome=outcome_l).inc()
            if seconds is not None:
                m.cloud_sandbox_op_duration.labels(op=op_l).observe(max(0.0, float(seconds)))

        self._metric(apply)
        self._log("info" if outcome_l == "ok" else "warning", "sandbox_op", op=op_l, outcome=outcome_l,
                  duration_s=None if seconds is None else round(max(0.0, float(seconds)), 3),
                  sandbox_key=key, sandbox_id=sandbox_id)

    # -- orphans -----------------------------------------------------------------------------

    def orphans_found(self, *, sandboxes: int, checkpoints: int) -> None:
        self._log("warning" if (sandboxes or checkpoints) else "info", "orphans_found",
                  orphan_sandboxes=sandboxes, orphan_checkpoints=checkpoints)
