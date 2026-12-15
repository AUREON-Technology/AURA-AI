"""Postgres billing stores (SaaS P1-D1). Tables owned by Alembic revision 0025; no DDL here.

``PaymentStore.mark`` is ``UPDATE ... WHERE id = $1 AND status = 'pending' RETURNING``: a payment
leaves pending exactly once across every worker, which is what makes a duplicate or concurrent
provider notification a no-op.

``aura_subscriptions.card_token`` and ``.customer_profile_id`` (the Fawry card on file) are sealed
with the shared ``FieldCipher`` (ADR-073's envelope, revision 0053, SEC-002) and bound to
``subscription:<workspace>:<column>``, so a value copied into another workspace's row fails
authentication. A value written before 0053 that is still plaintext is read as it is.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Mapping

from ..domain.billing import Payment, PaymentStatus, StoreBinding, Subscription, SubscriptionStatus
from ..domain.errors import DependencyUnavailableError
from .postgres_store import PostgresPool

__all__ = ["PostgresBillingLocks", "PostgresSubscriptionStore", "PostgresPaymentStore", "PostgresStoreBindingStore",
           "PostgresStoreEventLog", "SEALED_SUBSCRIPTION_COLUMNS", "subscription_encryption_context"]

#: The ``aura_subscriptions`` columns sealed at rest (SEC-002). Migration 0053 and
#: ``scripts/reencrypt_fields.py`` read this list, so the three cannot drift apart.
SEALED_SUBSCRIPTION_COLUMNS = ("card_token", "customer_profile_id")


def subscription_encryption_context(workspace_id: str, column: str) -> str:
    """What binds a sealed card value to its row and column (migration 0053 uses it too)."""
    return f"subscription:{workspace_id}:{column}"

_SUB = ("workspace_id, plan_id, seats, status, provider, period_start, period_end, grace_until, "
        "card_token, customer_profile_id, updated_at, last_payment_id, store_purchase_ref")
_PAY = ("id, workspace_id, plan_id, seats, amount_piastres, method, purpose, status, provider_ref, "
        "reference_number, created_at, expires_at, paid_at, pricing")


def _pricing(value: Any) -> Mapping | None:
    """``aura_payments.pricing`` (revision 0052) comes back as JSON text unless a codec is set."""
    if value is None:
        return None
    return json.loads(value) if isinstance(value, (str, bytes)) else dict(value)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _sub(row: Mapping[str, Any], cipher: Any) -> Subscription:
    def opened(column: str) -> str | None:
        value = row[column]
        if value is None:
            return None
        return cipher.decrypt(value, context=subscription_encryption_context(row["workspace_id"], column))

    return Subscription(
        workspace_id=row["workspace_id"], plan_id=row["plan_id"], seats=int(row["seats"]),
        status=SubscriptionStatus(row["status"]), provider=row["provider"],
        period_start=_utc(row["period_start"]), period_end=_utc(row["period_end"]),
        updated_at=_utc(row["updated_at"]), grace_until=_utc(row["grace_until"]),
        card_token=opened("card_token"), customer_profile_id=opened("customer_profile_id"),
        last_payment_id=row["last_payment_id"], store_purchase_ref=row["store_purchase_ref"],
    )


def _pay(row: Mapping[str, Any]) -> Payment:
    return Payment(
        id=row["id"], workspace_id=row["workspace_id"], plan_id=row["plan_id"], seats=int(row["seats"]),
        amount_piastres=int(row["amount_piastres"]), method=row["method"], purpose=row["purpose"],
        status=PaymentStatus(row["status"]), provider_ref=row["provider_ref"],
        reference_number=row["reference_number"], created_at=_utc(row["created_at"]),
        expires_at=_utc(row["expires_at"]), paid_at=_utc(row["paid_at"]), pricing=_pricing(row["pricing"]),
    )


class PostgresSubscriptionStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None, cipher: Any = None) -> None:
        self._pool = pool or PostgresPool(url)
        if cipher is None:
            from .field_crypto import FieldCipher

            cipher = FieldCipher.disabled()
        self._cipher = cipher

    def _seal(self, workspace_id: str, column: str, value: str | None) -> str | None:
        if value is None:
            return None
        return self._cipher.encrypt(value, context=subscription_encryption_context(workspace_id, column))

    async def get(self, workspace_id: str) -> Subscription | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(f"SELECT {_SUB} FROM aura_subscriptions WHERE workspace_id = $1", workspace_id)
        return _sub(row, self._cipher) if row else None

    async def put(self, s: Subscription) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                f"INSERT INTO aura_subscriptions ({_SUB}) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13) "
                "ON CONFLICT (workspace_id) DO UPDATE SET plan_id = EXCLUDED.plan_id, seats = EXCLUDED.seats, "
                "status = EXCLUDED.status, provider = EXCLUDED.provider, period_start = EXCLUDED.period_start, "
                "period_end = EXCLUDED.period_end, grace_until = EXCLUDED.grace_until, "
                "card_token = EXCLUDED.card_token, customer_profile_id = EXCLUDED.customer_profile_id, "
                "updated_at = EXCLUDED.updated_at, last_payment_id = EXCLUDED.last_payment_id, "
                "store_purchase_ref = EXCLUDED.store_purchase_ref",
                s.workspace_id, s.plan_id, s.seats, s.status.value, s.provider, s.period_start, s.period_end,
                s.grace_until, self._seal(s.workspace_id, "card_token", s.card_token),
                self._seal(s.workspace_id, "customer_profile_id", s.customer_profile_id), s.updated_at, s.last_payment_id,
                s.store_purchase_ref,
            )

    async def due(self, before: datetime) -> list[Subscription]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_SUB} FROM aura_subscriptions WHERE status IN ('active','past_due','grace','canceled') "
                "AND LEAST(period_end, COALESCE(grace_until, period_end)) < $1 ORDER BY period_end, workspace_id",
                before,
            )
        return [_sub(r, self._cipher) for r in rows]

    async def list_page(self, limit: int, after: str | None) -> list[Subscription]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_SUB} FROM aura_subscriptions WHERE ($1::text IS NULL OR workspace_id > $1) "
                "ORDER BY workspace_id LIMIT $2",
                after, limit,
            )
        return [_sub(r, self._cipher) for r in rows]


class PostgresPaymentStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def put(self, p: Payment) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                f"INSERT INTO aura_payments ({_PAY}) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14::jsonb) "
                "ON CONFLICT (id) DO UPDATE SET reference_number = EXCLUDED.reference_number, "
                "provider_ref = EXCLUDED.provider_ref",
                p.id, p.workspace_id, p.plan_id, p.seats, p.amount_piastres, p.method, p.purpose, p.status.value,
                p.provider_ref, p.reference_number, p.created_at, p.expires_at, p.paid_at,
                None if p.pricing is None else json.dumps(dict(p.pricing), sort_keys=True),
            )

    async def get(self, payment_id: str) -> Payment | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(f"SELECT {_PAY} FROM aura_payments WHERE id = $1", payment_id)
        return _pay(row) if row else None

    async def pending(self, *, before: datetime | None) -> list[Payment]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_PAY} FROM aura_payments WHERE status = 'pending' AND workspace_id IS NOT NULL "
                "AND ($1::timestamptz IS NULL OR created_at < $1) ORDER BY created_at, id",
                before,
            )
        return [_pay(r) for r in rows]

    async def for_workspace(self, workspace_id: str, *, limit: int, before: Payment | None = None) -> list[Payment]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_PAY} FROM aura_payments WHERE workspace_id = $1 "
                "AND ($3::timestamptz IS NULL OR (created_at, id) < ($3::timestamptz, $4::text)) "
                "ORDER BY created_at DESC, id DESC LIMIT $2",
                workspace_id, limit,
                None if before is None else before.created_at, None if before is None else before.id,
            )
        return [_pay(r) for r in rows]

    async def payable(self, workspace_id: str, *, now: datetime) -> list[Payment]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT {_PAY} FROM aura_payments WHERE workspace_id = $1 AND (status = 'received' "
                "OR (status = 'pending' AND (expires_at IS NULL OR expires_at > $2))) "
                "ORDER BY created_at DESC, id DESC",
                workspace_id, now,
            )
        return [_pay(r) for r in rows]

    async def mark(self, payment_id, status, *, provider_ref, paid_at, expected=(PaymentStatus.PENDING,)) -> Payment | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                f"UPDATE aura_payments SET status = $2, provider_ref = COALESCE($3, provider_ref), "
                f"paid_at = COALESCE($4, paid_at) WHERE id = $1 AND status = ANY($5::text[]) RETURNING {_PAY}",
                payment_id, status.value, provider_ref, paid_at, [e.value for e in expected],
            )
        return _pay(row) if row else None

    async def received(self) -> list[Payment]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(f"SELECT {_PAY} FROM aura_payments WHERE status = 'received' "
                                    "AND workspace_id IS NOT NULL ORDER BY created_at")
        return [_pay(r) for r in rows]


class PostgresBillingContactStore:
    """Table owned by Alembic revision 0027."""

    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def put(self, workspace_id: str, email: str, at: datetime, set_by: str = "") -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_billing_contacts (workspace_id, email, set_by, updated_at) VALUES ($1,$2,$3,$4) "
                "ON CONFLICT (workspace_id) DO UPDATE SET email = EXCLUDED.email, set_by = EXCLUDED.set_by, "
                "updated_at = EXCLUDED.updated_at",
                workspace_id, email, set_by, at,
            )

    async def get(self, workspace_id: str) -> tuple[str, str] | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT email, set_by FROM aura_billing_contacts WHERE workspace_id = $1", workspace_id)
        return (row["email"], row["set_by"]) if row is not None else None


class PostgresStoreBindingStore:
    """Tables owned by Alembic revision 0026."""

    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def put(self, b: StoreBinding) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO aura_store_bindings (token, workspace_id, created_by, created_at) VALUES ($1,$2,$3,$4) "
                "ON CONFLICT (token) DO NOTHING",
                b.token, b.workspace_id, b.created_by, b.created_at,
            )

    async def get(self, token: str) -> StoreBinding | None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT token, workspace_id, created_by, created_at FROM aura_store_bindings WHERE token = $1", token
            )
        return StoreBinding(row["token"], row["workspace_id"], row["created_by"], _utc(row["created_at"])) if row else None


class PostgresStoreEventLog:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def seen(self, provider: str, event_id: str) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            return bool(await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM aura_store_events WHERE provider = $1 AND event_id = $2)",
                provider, event_id,
            ))

    async def record(self, provider: str, event_id: str, at: datetime) -> bool:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "INSERT INTO aura_store_events (provider, event_id, received_at) VALUES ($1,$2,$3) "
                "ON CONFLICT (provider, event_id) DO NOTHING",
                provider, event_id, at,
            )
        return status.rsplit(" ", 1)[-1] == "1"


class _AdvisoryLock:
    def __init__(self, pool: Any, conn: Any, key: str) -> None:
        self._pool, self._conn, self._key = pool, conn, key

    async def release(self) -> None:
        if self._conn is None:
            return
        try:
            await self._conn.execute("SELECT pg_advisory_unlock(hashtextextended($1, 0))", self._key)
        finally:
            await self._pool.release(self._conn)
            self._conn = None


class PostgresBillingLocks:
    """Session advisory locks, held on a dedicated pooled connection, so they serialise billing
    work across every gateway worker and the cron process alike (review D1#2/#6).

    A workspace's lock is waited for at most ``lock_timeout_s`` (F38): an unbounded wait held a
    pooled connection per waiter, so a stuck holder -- or a burst of requests for one workspace --
    could drain the pool. The wait ends in a retryable 503 (Fawry and the stores redeliver; the
    cycle counts it and moves on). The holder's own work includes a provider call (20 s timeout),
    so the default leaves it room."""

    def __init__(self, url: str, *, pool: PostgresPool | None = None, lock_timeout_s: float = 30.0) -> None:
        self._pool = pool or PostgresPool(url)
        self._lock_timeout_ms = str(max(1, int(lock_timeout_s * 1000)))

    async def lock_workspace(self, workspace_id: str) -> _AdvisoryLock:
        pool = await self._pool._get_pool()
        conn = await pool.acquire()
        key = f"aura-billing:workspace:{workspace_id}"
        try:
            # ``lock_timeout`` bounds the advisory-lock wait; set LOCAL, so the pooled connection
            # goes back without it. The session-level lock outlives the transaction by design.
            async with conn.transaction():
                await conn.execute("SELECT set_config('lock_timeout', $1, true)", self._lock_timeout_ms)
                await conn.execute("SELECT pg_advisory_lock(hashtextextended($1, 0))", key)
        except BaseException as exc:
            await pool.release(conn)
            if getattr(exc, "sqlstate", None) == "55P03":  # lock_not_available
                raise DependencyUnavailableError(
                    "billing for this workspace is busy; try again", dependency="postgres",
                    details={"reason": "lock_timeout", "retry_after": 5},
                ) from exc
            raise
        return _AdvisoryLock(pool, conn, key)

    async def try_lock_cycle(self) -> _AdvisoryLock | None:
        pool = await self._pool._get_pool()
        conn = await pool.acquire()
        key = "aura-billing:cycle"
        try:
            acquired = await conn.fetchval("SELECT pg_try_advisory_lock(hashtextextended($1, 0))", key)
        except BaseException:
            await pool.release(conn)
            raise
        if not acquired:
            await pool.release(conn)
            return None
        return _AdvisoryLock(pool, conn, key)
