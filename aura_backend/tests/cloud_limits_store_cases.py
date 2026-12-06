"""What every ``CloudConsentStore`` and ``SandboxUsageStore`` must do. In-memory in the default
suite, Postgres in ``tests/load``."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from aura_core.domain.cloud_sandbox import SandboxSpan
from aura_core.domain.identifiers import UserId

T0 = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)


def _id() -> str:
    return uuid.uuid4().hex


class CloudConsentStoreCases:
    async def test_accept_get_withdraw_and_accept_again(self, consent) -> None:
        user = UserId(_id())
        assert await consent.get(user) is None
        assert await consent.withdraw(user, at=T0) is None

        accepted = await consent.accept(user, "v1", at=T0)
        assert (accepted.notice_version, accepted.withdrawn_at) == ("v1", None)
        assert accepted.is_current("v1")

        withdrawn = await consent.withdraw(user, at=T0 + timedelta(hours=1))
        again = await consent.withdraw(user, at=T0 + timedelta(hours=2))
        assert withdrawn.withdrawn_at == T0 + timedelta(hours=1)
        assert again.withdrawn_at == withdrawn.withdrawn_at  # the first withdrawal stays
        assert not (await consent.get(user)).is_current("v1")

        renewed = await consent.accept(user, "v2", at=T0 + timedelta(days=1))
        assert renewed.withdrawn_at is None and renewed.is_current("v2")

    async def test_erasure_deletes_the_row_and_only_that_one(self, consent) -> None:
        mine, theirs = UserId(_id()), UserId(_id())
        await consent.accept(mine, "v1", at=T0)
        await consent.accept(theirs, "v1", at=T0)

        assert await consent.delete_for_owner(mine) == 1
        assert await consent.delete_for_owner(mine) == 0
        assert await consent.get(mine) is None
        assert await consent.get(theirs) is not None


def _span(key: str, owner: str | None, scope: str | None, start: datetime,
          end: datetime | None = None, box: str | None = None) -> SandboxSpan:
    return SandboxSpan(key=key, sandbox_id=box or f"box-{key}", owner_id=owner, scope_id=scope,
                       started_at=start, ended_at=end)


class SandboxUsageStoreCases:
    async def test_seconds_are_clipped_to_the_window_and_a_running_span_counts_to_now(
        self, usage
    ) -> None:
        scope = _id()
        await usage.begin(_span(_id(), "a", scope, T0 + timedelta(hours=1), T0 + timedelta(hours=3)))
        await usage.begin(_span(_id(), "a", scope, T0 + timedelta(hours=10)))  # running
        now = T0 + timedelta(hours=12)

        whole = await usage.seconds_used(
            start=T0, end=T0 + timedelta(days=30), scope_id=scope, now=now)
        clipped = await usage.seconds_used(
            start=T0 + timedelta(hours=2), end=T0 + timedelta(hours=11), scope_id=scope, now=now)

        assert whole == 4 * 3600  # 2 h finished + 2 h running
        assert clipped == 3600 + 3600  # 1 h of the first, 1 h of the second inside the window

    async def test_scope_owner_and_platform_totals_differ(self, usage) -> None:
        scope, other = _id(), _id()
        ana, ben = _id(), _id()
        before = await usage.seconds_used(start=T0, end=T0 + timedelta(days=30), now=T0 + timedelta(days=2))
        await usage.begin(_span(_id(), ana, scope, T0, T0 + timedelta(hours=1)))
        await usage.begin(_span(_id(), ben, scope, T0, T0 + timedelta(hours=2)))
        await usage.begin(_span(_id(), ben, other, T0, T0 + timedelta(hours=4)))
        window = dict(start=T0, end=T0 + timedelta(days=30), now=T0 + timedelta(days=2))

        assert await usage.seconds_used(scope_id=scope, **window) == 3 * 3600
        assert await usage.seconds_used(owner_id=ben, **window) == 6 * 3600
        assert await usage.seconds_used(**window) - before == 7 * 3600

    async def test_begin_and_end_are_idempotent(self, usage) -> None:
        key = _id()
        span = _span(key, "a", "s", T0)
        await usage.begin(span)
        await usage.begin(span)
        assert [s.key for s in await usage.open_spans()].count(key) == 1

        assert await usage.end(key, span.sandbox_id, at=T0 + timedelta(hours=1)) == 1
        assert await usage.end(key, span.sandbox_id, at=T0 + timedelta(hours=9)) == 0
        assert await usage.seconds_used(
            start=T0, end=T0 + timedelta(days=1), scope_id="s", now=T0 + timedelta(days=1)
        ) >= 3600

    async def test_end_without_a_sandbox_closes_every_open_span_of_the_key(self, usage) -> None:
        key, owner = _id(), _id()
        await usage.begin(_span(key, owner, "s", T0, box="one"))
        await usage.begin(_span(key, owner, "s", T0 + timedelta(hours=2), box="two"))
        assert await usage.running_count_for(owner) == 2

        assert await usage.end(key, None, at=T0 + timedelta(hours=3)) == 2
        assert await usage.running_count_for(owner) == 0

    async def test_running_counts_and_erasure(self, usage) -> None:
        mine, theirs = _id(), _id()
        base = await usage.running_count()
        await usage.begin(_span(_id(), mine, "s", T0))
        await usage.begin(_span(_id(), mine, "s", T0, T0 + timedelta(hours=1)))
        await usage.begin(_span(_id(), theirs, "s", T0))

        assert await usage.running_count() == base + 2
        assert await usage.running_count_for(mine) == 1

        assert await usage.delete_for_owner(mine) == 2
        assert await usage.running_count_for(mine) == 0
        assert await usage.running_count_for(theirs) == 1
