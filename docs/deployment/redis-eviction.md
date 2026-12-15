# Redis eviction policy for auth and rate-limit state (KAN-232)

## The problem

One Redis instance used to hold the cache, the Celery broker **and** the state whose loss is a fault:
refresh tokens and their revocation sets (`services/jwt_auth.py`), attestation nonces (replay
protection), device pairing, GitHub OAuth state, rate-limit counters and the per-user autonomy profile
(`aura_core/tools/autonomy.py`). The VPS stack ran it with `--maxmemory 512mb --maxmemory-policy
allkeys-lru` so a cache flood could not OOM it. `allkeys-lru` evicts *any* key, least recently used
first, so under memory pressure it forgets a session (the person is signed out), a revocation (a revoked
token works again), a nonce (a replay succeeds) or a counter (a limit resets), with no error anywhere.

## What changed

| Piece | Behaviour |
|---|---|
| `redis_auth` compose service (`deploy/docker-compose.prod.yml`, `.dev.yml`) | Its own instance, `--maxmemory-policy noeviction`, AOF on its own volume. At `maxmemory` it **refuses writes with an error** instead of dropping keys. 128 MB prod / 64 MB dev: the state is small and every key has a TTL |
| `AUTH_REDIS_HOST` (compose) or `AURA_AUTH_REDIS_URL` | Points auth state at that instance. `infrastructure.redis_client.get_auth_redis_client()` is what `services/jwt_auth.py`, `security.py`, `device_pairing.py`, `desktop_handoff.py`, `github_oauth_state.py` and `infrastructure/http_limits.py` use; `Container.state_backend` (rate-limit counters, autonomy profile) uses the same URL. **Unset, everything shares the cache instance exactly as before**, and `/health/ready` says so |
| `/health/ready` -> `redis` | `auth` and `cache`: `maxmemory_policy`, `evicted_keys`, `used_memory_bytes`, `maxmemory_bytes`, `policy_safe_for_auth_state`, `dedicated`. Read with `INFO`, which a managed Redis allows even when it forbids `CONFIG` |
| Metrics | `aura_redis_evicted_keys{instance="auth"|"cache"}` (server's own counter since start), `aura_redis_policy_unsafe{instance="auth"}` |
| Alerts | `AuraAuthRedisEvicting` (critical): `increase(aura_redis_evicted_keys{instance="auth"}[15m]) > 0`. `AuraAuthRedisUnsafePolicy` (warning, 30 min): the auth instance's policy is not `noeviction`. Both gauges are set when readiness is evaluated, so `/health/ready` must be probed |
| `tests/unit/test_redis_auth_eviction_policy.py` | CI fails if `redis_auth` stops being `noeviction` (or `volatile-*`), if prod and dev drift, if an app service lacks `AUTH_REDIS_HOST`, or if an auth module reads the shared client again |

The cache `redis` keeps `allkeys-lru` and also still holds the **Celery broker**: queued task messages are
keys too, so a flooded cache can evict queued work. That is outside this change; moving the broker to a
`noeviction` instance is the same pattern (see "Not done").

## Railway: record the policy (manual, not yet verified)

Railway's managed Redis is configured in the dashboard, not in this repo, so **its `maxmemory-policy` is not
known from the code** and nothing here proves it. Do this once and write the answer into the table below:

1. Read it from the running gateway, which needs no Redis shell:

   ```bash
   curl -s https://<gateway-host>/health/ready | jq '.redis'
   ```

   `redis.auth.maxmemory_policy` is what the auth state actually runs under; `redis.auth.dedicated` is `false`
   until `AURA_AUTH_REDIS_URL` is set on its own instance. (`/health/ready` is the same payload the alerts read.)
2. Or ask the instance directly: Railway dashboard, the Redis service, **Data/Connect**, then
   `redis-cli INFO memory | grep -E 'maxmemory_policy|maxmemory:|used_memory_human'` and
   `redis-cli INFO stats | grep evicted_keys` (works where `CONFIG GET maxmemory-policy` is blocked).
3. Decide:
   - **`noeviction`**: auth state is safe from eviction, but the cache and the broker now fill the instance and
     writes start failing at `maxmemory` (the cache swallows them, Celery does not). Prefer step 4b.
   - **`allkeys-*` / `volatile-*`**: auth state can be evicted. Do 4a or 4b.
4. Fix, either:
   a. **A second Redis service** on Railway (dashboard, *New*, *Database*, *Redis*), set its start command or
      variables so the policy is `noeviction` (`--maxmemory-policy noeviction`, and a `--maxmemory` below the plan's
      RAM), then on the gateway service set `AURA_AUTH_REDIS_URL=${{<Redis-Auth>.REDIS_URL}}`. Redeploy and
      confirm `redis.auth.dedicated: true` and `policy_safe_for_auth_state: true`.
   b. If Railway cannot change the policy of a service, run `redis_auth` as an image service
      (`redis:7-alpine`, same command as the compose file) in the same project.
5. Confirm `AuraAuthRedisUnsafePolicy` is not firing and `aura_redis_evicted_keys{instance="auth"}` is flat.

| Fact to record | Value | Checked by / date |
|---|---|---|
| Railway Redis `maxmemory-policy` today | **UNVERIFIED** | |
| `maxmemory` on the plan | **UNVERIFIED** | |
| Auth state on a dedicated instance (`redis.auth.dedicated`) | no (set `AURA_AUTH_REDIS_URL` to make it so) | |

## VPS

`docker compose -p aura -f deploy/docker-compose.prod.yml up -d redis_auth` then redeploy the gateway and workers
(they now carry `AUTH_REDIS_HOST`). Existing refresh tokens live on the old instance and are not moved: **users
sign in once more** after the first deploy. Verify: `docker compose exec redis_auth redis-cli -a "$(cat secrets/redis_password)"
CONFIG GET maxmemory-policy` prints `noeviction`.

## Not done

- The Celery broker still shares the evicting cache instance.
- `backup.sh` backs up the cache instance's RDB only; `redis_auth` has AOF on its own volume. A lost auth Redis
  means everyone signs in again (`DISASTER_RECOVERY.md`: refresh tokens are acceptable to lose), which is why this is
  not a backup gap.
- Nothing ran against a real Redis with memory pressure: the evidence is the compose/config test and `INFO` parsing
  tests. Run the Railway checks above before relying on this there.
