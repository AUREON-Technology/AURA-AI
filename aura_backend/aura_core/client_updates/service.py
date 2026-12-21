"""The minimum app build per platform: the console's figure, else ``AURA_CLIENT_MIN_BUILD_<PLATFORM>``.

The gateway's client-version check (``api/client_updates.py``) reads :meth:`policy` on every request
that carries the app headers, so the figures are cached for ``ttl_s`` seconds: a change made on another
gateway worker reaches this one within that time, and the worker that took the change drops its copy at
once. Writes are audited (``client.min_build``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from ..domain.client_updates import CLIENT_PLATFORMS, MAX_BUILD, ClientMinBuild
from ..domain.errors import ValidationError
from ..ports.runtime import AuditEvent

__all__ = ["ClientUpdatePolicyService"]


@dataclass
class ClientUpdatePolicyService:
    #: ``list_all() / put(ClientMinBuild) / delete(platform)``; ``None``: environment defaults only.
    store: Any
    clock: Any
    audit: Any
    #: ``AURA_CLIENT_MIN_BUILD_<PLATFORM>``: used for a platform the console has no figure for.
    env_defaults: Mapping[str, int] = field(default_factory=dict)
    ttl_s: float = 30.0
    _cache: tuple[float, dict[str, ClientMinBuild]] | None = field(default=None, init=False, repr=False)

    async def _console(self) -> dict[str, ClientMinBuild]:
        if self.store is None:
            return {}
        now = self.clock.now().timestamp()
        if self._cache is not None and now - self._cache[0] < self.ttl_s:
            return self._cache[1]
        rows = {row.platform: row for row in await self.store.list_all() if row.platform in CLIENT_PLATFORMS}
        self._cache = (now, rows)
        return rows

    def _env(self, platform: str) -> int | None:
        value = self.env_defaults.get(platform)
        return value if isinstance(value, int) and value > 0 else None

    async def policy(self) -> dict[str, int | None]:
        """Each platform's minimum build in force; ``None`` means no minimum."""
        console = await self._console()
        return {
            platform: (console[platform].min_build if platform in console else self._env(platform))
            for platform in CLIENT_PLATFORMS
        }

    async def table(self) -> list[dict]:
        """For the console: each platform's figure in force, the console's and the environment's, and
        where the figure in force comes from (``console``, ``environment`` or ``none``)."""
        console = await self._console()
        rows = []
        for platform in CLIENT_PLATFORMS:
            row = console.get(platform)
            env = self._env(platform)
            if row is not None:
                in_force, source = row.min_build, "console"
            elif env is not None:
                in_force, source = env, "environment"
            else:
                in_force, source = None, "none"
            rows.append({
                "platform": platform,
                "min_build": in_force,
                "source": source,
                "console_min_build": row.min_build if row is not None else None,
                "environment_min_build": env,
                "updated_at": row.updated_at.isoformat() if row is not None else None,
                "updated_by": row.updated_by if row is not None else None,
            })
        return rows

    async def set_policy(self, actor: str, figures: Mapping[str, Any]) -> None:
        """Set the minimum build for every platform named in ``figures``; ``None`` (or 0) removes the
        console's figure, so the environment default (if any) applies again. Platforms not named are
        left as they are. Audited once (``client.min_build``) with each changed platform's before and after."""
        if self.store is None:
            raise ValidationError("app version minimums are not stored on this deployment")
        unknown = sorted(set(figures) - set(CLIENT_PLATFORMS))
        if unknown:
            raise ValidationError(f"unknown platform(s): {', '.join(unknown)}", details={"platforms": unknown})
        values: dict[str, int | None] = {}
        for platform, raw in figures.items():
            if raw is None:
                values[platform] = None
                continue
            if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= MAX_BUILD:
                raise ValidationError(
                    f"{platform} must be a whole build number of 1 or more, or empty for no minimum",
                    details={"platform": platform},
                )
            values[platform] = raw or None
        self._cache = None
        before = await self._console()
        changes: dict[str, dict[str, int | None]] = {}
        now = self.clock.now()
        for platform in CLIENT_PLATFORMS:
            if platform not in values:
                continue
            old = before[platform].min_build if platform in before else None
            new = values[platform]
            if old == new:
                continue
            if new is None:
                await self.store.delete(platform)
            else:
                await self.store.put(ClientMinBuild(platform=platform, min_build=new, updated_at=now, updated_by=actor))
            changes[platform] = {"from": old, "to": new}
        self._cache = None
        if changes:
            await self.audit.record(AuditEvent(
                action="client.min_build", actor=actor, outcome="ok", resource="client:update-policy",
                at=now, detail={"changes": changes},
            ))
