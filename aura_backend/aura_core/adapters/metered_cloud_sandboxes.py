"""``MeteredCloudSandboxStore``: hours metering for any ``CloudSandboxStore``.

Boot-to-destroy is exactly the life of an attachment in the store, so the meter is a wrapper
rather than a change to the runner: a span opens when a sandbox is attached and closes when it is
detached or its row deleted, whichever worker does it, and whichever store (in-memory, Postgres)
holds the rows. Everything else is forwarded unchanged.

**A metering failure never fails the sandbox call.** The sandbox exists either way; refusing to
record it would only make it unmetered *and* unusable. The gap is closed by
:meth:`reconcile`, which the janitor runs: it opens a span for any attached sandbox that has none
and closes any span whose sandbox is no longer attached. Both directions are idempotent.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Awaitable, Callable

from ..domain.cloud_sandbox import SandboxSpan
from ..observability.logging import get_logger
from ..ports.cloud_limits import SandboxUsageStore
from ..ports.coding import CloudSandbox, CloudSandboxStore

__all__ = ["MeteredCloudSandboxStore"]

logger = get_logger("adapters.metered_cloud_sandboxes")


class MeteredCloudSandboxStore:
    def __init__(
        self, inner: CloudSandboxStore, usage: SandboxUsageStore, *, clock: Any,
        scope_of: Callable[[str], Awaitable[str | None]] | None = None,
    ) -> None:
        self._inner = inner
        self._usage = usage
        self._clock = clock
        self._scope_of = scope_of

    def __getattr__(self, name: str) -> Any:  # every method that is not metered
        return getattr(self._inner, name)

    async def _scope(self, owner: str | None) -> str | None:
        if owner is None or self._scope_of is None:
            return None
        try:
            return await self._scope_of(owner)
        except Exception:
            logger.warning("could not tell whose allowance a sandbox counts against", exc_info=True)
            return None

    async def _begin(self, row: CloudSandbox, sandbox_id: str, at: datetime) -> None:
        await self._usage.begin(SandboxSpan(
            key=row.key, sandbox_id=sandbox_id, owner_id=row.owner_id,
            scope_id=await self._scope(row.owner_id), started_at=at,
        ))

    async def attach(
        self, key: str, sandbox_id: str, *, expected_checkpoint: str | None, at: datetime
    ) -> bool:
        attached = await self._inner.attach(
            key, sandbox_id, expected_checkpoint=expected_checkpoint, at=at)
        if attached:
            try:
                row = await self._inner.get(key)
                if row is not None:
                    await self._begin(row, sandbox_id, at)
            except Exception:
                logger.warning("a sandbox was booted but its hours were not recorded "
                               "(the sweep will record them)", exc_info=True)
        return attached

    async def detach(self, key: str, sandbox_id: str, *, lost: bool = False) -> bool:
        detached = await self._inner.detach(key, sandbox_id, lost=lost)
        if detached:
            try:
                await self._usage.end(key, sandbox_id, at=self._clock.now())
            except Exception:
                logger.warning("a sandbox was removed but its hours were not closed "
                               "(the sweep will close them)", exc_info=True)
        return detached

    async def delete(
        self, key: str, *, sandbox_id: str | None, checkpoint_name: str | None
    ) -> bool:
        deleted = await self._inner.delete(
            key, sandbox_id=sandbox_id, checkpoint_name=checkpoint_name)
        if deleted:
            try:
                await self._usage.end(key, None, at=self._clock.now())
            except Exception:
                logger.warning("a workspace was deleted but its hours were not closed "
                               "(the sweep will close them)", exc_info=True)
        return deleted

    async def reconcile(self) -> dict[str, int]:
        """Make the spans agree with the rows. Safe to repeat, from any worker."""
        now = self._clock.now()
        rows = {row.key: row for row in await self._inner.list_rows()}
        opened = closed = 0
        known = {(s.key, s.sandbox_id) for s in await self._usage.open_spans()}
        for row in rows.values():
            if row.sandbox_id is not None and (row.key, row.sandbox_id) not in known:
                await self._begin(row, row.sandbox_id, row.booted_at or now)
                opened += 1
        for key, sandbox_id in known:
            row = rows.get(key)
            if row is None or row.sandbox_id != sandbox_id:
                closed += await self._usage.end(key, sandbox_id, at=now)
        return {"spans_opened": opened, "spans_closed": closed}
