"""Single lazily-initialized Redis connection, shared by every feature that
needs one (attestation nonce store, distributed rate limiting, refresh
token store). Previously each of those established its own connection
block with the same `REDIS_HOST` env var + ping-and-fall-back-to-None
pattern duplicated three times — consolidated here so there's one place
that owns the connection and one place to change if the pattern needs to
evolve (e.g., connection pooling, TLS).
"""
import logging
import os

import redis

logger = logging.getLogger("aura_backend.redis")

_client: "redis.Redis | None" = None
_attempted = False


def _redis_password() -> str | None:
    """Docker mounts the Redis password as a secret file (AURA_REDIS_PASSWORD_FILE) rather
    than a plain env var (SEC-08). Without it, production Redis -- which always runs with
    --requirepass -- rejects every command from this client, and since ping() failing just
    looks like "Redis unavailable" below, that rejection was silent: attestation-nonce replay
    protection and rate limiting were degrading to in-process-only with no visible error."""
    path = os.environ.get("AURA_REDIS_PASSWORD_FILE")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    return os.environ.get("AURA_REDIS_PASSWORD")


#: Per-command timeout (F-23). Without it a Redis that accepts the connection and then stalls
#: blocks every caller indefinitely -- the rate limiter runs on every request, so one slow Redis
#: stalled the whole gateway. A timed-out command raises: the rate limiter falls back to its
#: in-process window, and the token-store callers fail that one request instead of hanging it.
_COMMAND_TIMEOUT_S = 2.0


def get_redis_client() -> "redis.Redis | None":
    """Returns a connected client, or None if Redis is unreachable — every
    caller must handle the None case by degrading gracefully (in-process
    fallback), never by crashing. Connection is attempted once per process
    and cached; callers that need to react to Redis recovering mid-process
    should catch exceptions on use and treat them the same as None.

    Prefers a full connection URL (``AURA_REDIS_URL``, matching
    ``aura_core/config/settings.py::InfrastructureSettings.redis_url`` and the working
    :class:`~aura_core.adapters.redis_cache.RedisCache` adapter's own ``redis.from_url`` call) --
    this is what Railway's managed Redis add-on provides (host, port, and password all in one
    string, e.g. ``redis://default:PASSWORD@redis.railway.internal:6379``), and is also accepted
    on the VPS if ever set there. Falls back to the discrete ``REDIS_HOST``/``AURA_REDIS_PASSWORD``
    construction docker-compose.prod.yml sets instead. Without this fallback-first-URL ordering,
    a deploy target that only sets the URL form silently connects to ``localhost:6379`` (refused)
    and every caller here -- device pairing, refresh tokens, nonce replay protection -- degrades to
    an in-process store that isn't shared across workers (confirmed live on Railway: a pairing
    approval landing on a different worker than the one polling for it always saw "expired").
    """
    global _client, _attempted
    if _attempted:
        return _client

    _attempted = True
    try:
        url = os.getenv("AURA_REDIS_URL") or os.getenv("REDIS_URL")
        if url:
            candidate = redis.Redis.from_url(
                url, decode_responses=True, socket_connect_timeout=2, socket_timeout=_COMMAND_TIMEOUT_S,
            )
        else:
            host = os.getenv("REDIS_HOST", "localhost")
            password = _redis_password()
            candidate = redis.Redis(
                host=host, port=6379, db=0, password=password,
                decode_responses=True, socket_connect_timeout=2, socket_timeout=_COMMAND_TIMEOUT_S,
            )
        candidate.ping()
        _client = candidate
        logger.info("Connected to Redis.")
    except Exception as e:
        logger.warning(f"Redis unavailable, dependent features will use in-process fallbacks: {e}")
        _client = None

    return _client


# -- auth and rate-limit state (KAN-232) -----------------------------------------------------------
#
# Refresh tokens and their revocation sets, attestation nonces (replay protection), device pairing,
# GitHub OAuth state and the legacy rate limiter all keep state in Redis whose *loss is a security or
# availability fault*: an evicted refresh token signs a person out, an evicted nonce re-opens replay,
# an evicted counter resets a limit. The shared cache instance runs ``allkeys-lru`` so a cache flood
# cannot OOM it, which is exactly the policy that evicts them first. So this state gets its own
# connection (``AURA_AUTH_REDIS_URL`` or ``AUTH_REDIS_HOST``), pointed at an instance configured
# ``noeviction``: under memory pressure it refuses writes loudly instead of forgetting silently.
# Without either variable it shares the main connection, as before, and says so.

_auth_client: "redis.Redis | None" = None
_auth_attempted = False
_auth_dedicated = False


def get_auth_redis_client() -> "redis.Redis | None":
    """The connection for auth and rate-limit state: the dedicated ``noeviction`` instance when one is
    configured, else the shared one (so a deployment that has not split yet behaves as before).
    ``None`` when unreachable, with the same degrade-gracefully contract as :func:`get_redis_client`."""
    global _auth_client, _auth_attempted, _auth_dedicated
    url = os.getenv("AURA_AUTH_REDIS_URL")
    host = os.getenv("AUTH_REDIS_HOST")
    if not url and not host:
        # Not cached here: the shared client caches itself, and a caller (or a test) that resets or
        # replaces it must see the change.
        _auth_dedicated = False
        return get_redis_client()
    if _auth_attempted:
        return _auth_client
    _auth_attempted = True
    _auth_dedicated = True
    try:
        if url:
            candidate = redis.Redis.from_url(
                url, decode_responses=True, socket_connect_timeout=2, socket_timeout=_COMMAND_TIMEOUT_S)
        else:
            candidate = redis.Redis(
                host=host, port=6379, db=0, password=_redis_password(),
                decode_responses=True, socket_connect_timeout=2, socket_timeout=_COMMAND_TIMEOUT_S)
        candidate.ping()
        _auth_client = candidate
        logger.info("Connected to the dedicated auth Redis.")
    except Exception as e:
        logger.warning(f"Auth Redis unavailable, auth state will use in-process fallbacks: {e}")
        _auth_client = None
    return _auth_client


def auth_redis_is_dedicated() -> bool:
    """Whether auth state has its own instance (so its eviction policy can differ from the cache's)."""
    return bool(os.getenv("AURA_AUTH_REDIS_URL") or os.getenv("AUTH_REDIS_HOST"))


#: Policies that never evict a key without a TTL. ``volatile-*`` evicts only keys that have one, which
#: is safe only if every key on the instance expires -- true of a cache, not proven for shared state.
SAFE_POLICIES = frozenset({"noeviction"})
VOLATILE_POLICIES = frozenset({"volatile-lru", "volatile-lfu", "volatile-random", "volatile-ttl"})


def eviction_status(client: "redis.Redis | None") -> dict:
    """What ``INFO`` says about one Redis: its ``maxmemory-policy``, whether it has evicted anything
    since it started, and how full it is. ``INFO`` is allowed on a managed Redis that forbids
    ``CONFIG``, which is why it is used. ``reachable: False`` on any failure."""
    if client is None:
        return {"reachable": False}
    try:
        memory, stats = client.info("memory"), client.info("stats")
    except Exception as exc:
        return {"reachable": False, "error": type(exc).__name__}
    policy = str(memory.get("maxmemory_policy", "unknown"))
    maxmemory = int(memory.get("maxmemory", 0) or 0)
    return {
        "reachable": True,
        "maxmemory_policy": policy,
        "maxmemory_bytes": maxmemory,
        "used_memory_bytes": int(memory.get("used_memory", 0) or 0),
        "evicted_keys": int(stats.get("evicted_keys", 0) or 0),
        "policy_safe_for_auth_state": policy in SAFE_POLICIES,
    }
