"""Short-lived, single-use CSRF state for the GitHub OAuth connect flow
(api/v2/github_integration.py).

Mirrors services/security.py's store_nonce(): GitHub's callback (GET /callback?code=...&state=...)
carries no Authorization header at all -- it is a plain browser redirect from github.com, not a
call the client makes with its JWT -- so the acting user has to be recovered from the ``state``
value /connect handed out, not from a bearer token the callback never receives. Redis-backed
where available (shared across workers, survives a restart mid-flow); an in-process dict
otherwise, same degrade-not-crash shape store_nonce uses.

Redis errors degrade the same way as Redis being absent (logged once), never a 500. The in-process
fallback is only *correct* with a single worker: :func:`shared_store_available` is what ``/connect``
checks so it can refuse, rather than hand out a link that fails on most workers.
"""
import json
import logging
import os
import time

from infrastructure.redis_client import get_auth_redis_client as get_redis_client  # KAN-232: auth/rate-limit state

logger = logging.getLogger("aura.github_oauth_state")

_PREFIX = "github_oauth_state:"
_SPENT_PREFIX = "github_oauth_spent:"
_local_store: dict[str, tuple[str, float]] = {}
_local_spent: dict[str, float] = {}
_warned_no_redis = False
_warned_redis_error = False


def _purge_expired() -> None:
    now = time.monotonic()
    for key in [k for k, (_, exp) in _local_store.items() if exp <= now]:
        _local_store.pop(key, None)
    for key in [k for k, exp in _local_spent.items() if exp <= now]:
        _local_spent.pop(key, None)


def _redis():
    """The Redis client, or ``None`` (absent) -- warns once either way it is not used."""
    global _warned_no_redis
    client = get_redis_client()
    if client is None and not _warned_no_redis:
        logger.warning(
            "Redis unavailable (set AURA_REDIS_URL): GitHub OAuth state is stored in-process only "
            "(lost on restart, not shared across workers)."
        )
        _warned_no_redis = True
    return client


def _redis_failed(exc: Exception) -> None:
    global _warned_redis_error
    if not _warned_redis_error:
        logger.warning(
            "Redis error in the GitHub OAuth state store (%s); falling back to in-process state.",
            type(exc).__name__,
        )
        _warned_redis_error = True


def configured_workers() -> int:
    try:
        return max(1, int(os.environ.get("AURA_WORKERS", "1") or 1))
    except ValueError:
        return 1


def shared_store_available() -> bool:
    """False when a link handed out now would fail on other workers: more than one gateway
    worker and no reachable Redis to share the state through."""
    return configured_workers() <= 1 or get_redis_client() is not None


def store_state(state: str, user_id: str, *, ttl_seconds: int = 600) -> None:
    client = _redis()
    if client is not None:
        try:
            client.setex(f"{_PREFIX}{state}", ttl_seconds, json.dumps({"user_id": user_id}))
            return
        except Exception as exc:  # noqa: BLE001
            _redis_failed(exc)
    _purge_expired()
    _local_store[state] = (user_id, time.monotonic() + ttl_seconds)


def peek_state(state: str) -> str | None:
    """The user a live ``state`` belongs to, without spending it. The callback page uses this
    to name the AURA account before the user confirms; only the confirmation consumes it."""
    client = _redis()
    if client is not None:
        try:
            raw = client.get(f"{_PREFIX}{state}")
        except Exception as exc:  # noqa: BLE001
            _redis_failed(exc)
        else:
            if raw is None:
                return None
            try:
                return json.loads(raw)["user_id"]
            except (json.JSONDecodeError, KeyError, TypeError):
                return None
    _purge_expired()
    entry = _local_store.get(state)
    return entry[0] if entry is not None else None


def consume_state(state: str) -> str | None:
    """Single-use: a state value is deleted the first time it is read, whether or not it was
    found. A replayed ``state`` (a captured callback URL retried by an attacker) must not
    succeed a second time."""
    client = _redis()
    if client is not None:
        key = f"{_PREFIX}{state}"
        try:
            # One atomic step. A separate GET then DELETE lets two simultaneous confirms both read
            # the value before either deletes it, and both would then exchange a code and link.
            raw = client.getdel(key)
            if raw is None:
                return None
        except Exception as exc:  # noqa: BLE001
            _redis_failed(exc)
        else:
            try:
                return json.loads(raw)["user_id"]
            except (json.JSONDecodeError, KeyError, TypeError):
                return None
    _purge_expired()
    entry = _local_store.pop(state, None)
    return entry[0] if entry is not None else None


# -- "this state was just spent" marker (double-submit tolerance, audit G-07) ---------------------
# Set right after a successful ``consume_state`` and cleared if the link then fails. It only lets
# a second POST of the *same* confirm form answer "already submitted" instead of an error; it never
# lets anything exchange a code -- the exchange still requires ``consume_state`` to succeed.

def mark_spent(state: str, *, ttl_seconds: int = 120) -> None:
    client = _redis()
    if client is not None:
        try:
            client.setex(f"{_SPENT_PREFIX}{state}", ttl_seconds, "1")
            return
        except Exception as exc:  # noqa: BLE001
            _redis_failed(exc)
    _purge_expired()
    _local_spent[state] = time.monotonic() + ttl_seconds


def is_spent(state: str) -> bool:
    client = _redis()
    if client is not None:
        try:
            return client.get(f"{_SPENT_PREFIX}{state}") is not None
        except Exception as exc:  # noqa: BLE001
            _redis_failed(exc)
    _purge_expired()
    return state in _local_spent


def clear_spent(state: str) -> None:
    client = _redis()
    if client is not None:
        try:
            client.delete(f"{_SPENT_PREFIX}{state}")
        except Exception as exc:  # noqa: BLE001
            _redis_failed(exc)
    _local_spent.pop(state, None)
