"""One Track AP runtime per company (ADR-019 amended).

A :class:`ProjectRuntime` is everything one company needs to be attached to its system: its
connectors (a scoped view of the shared registry), discovery, twin service, planner, compiler,
project knowledge, deployment, drift watch and job runner. The stores underneath are shared and
keyed by ``project_id``; the services above them are not, because each holds its company's live
blueprint, its tool registrations and its agents.

:class:`ProjectRuntimes` builds a company's runtime the first time anything asks for it, loads its
live blueprint, and from then on keeps every worker on the store's pointers (a company created or
switched off on another worker is picked up at the next sync). The legacy project ``p0`` is built
eagerly by the container, exactly as before companies existed, and handed over with :meth:`adopt`.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from ..domain.companies import LEGACY_PROJECT_ID
from ..domain.errors import NotFoundError
from ..observability.logging import get_logger
from .companies import CompanyRegistry

__all__ = ["ProjectRuntime", "ProjectRuntimes"]

logger = get_logger("adaptation.runtimes")


@dataclass(slots=True)
class ProjectRuntime:
    project_id: str
    connectors: Any
    discovery: Any
    twins: Any
    planner: Any
    compiler: Any
    knowledge: Any
    deployment: Any
    drift: Any
    jobs: Any


class ProjectRuntimes:
    def __init__(self, *, build: Callable[[str], ProjectRuntime], companies: CompanyRegistry,
                 default_company: Callable[[], str] = lambda: "") -> None:
        self._build = build
        self._companies = companies
        self._default = default_company
        self._runtimes: dict[str, ProjectRuntime] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def adopt(self, runtime: ProjectRuntime) -> None:
        """Register a runtime the container built itself (the legacy project)."""
        self._runtimes[runtime.project_id] = runtime

    @property
    def built(self) -> Mapping[str, ProjectRuntime]:
        return dict(self._runtimes)

    def current(self, company_id: str) -> ProjectRuntime | None:
        """The runtime already built for a company, without building one."""
        return self._runtimes.get(company_id)

    async def default_id(self) -> str:
        """The company the unscoped admin routes act on: the configured one, else the only
        company there is, else the legacy project."""
        configured = self._default()
        if configured:
            return configured
        stored = await self._companies.list()
        if len(stored) == 1:
            return stored[0].id
        return LEGACY_PROJECT_ID

    async def get(self, company_id: str, *, allow_disabled: bool = False) -> ProjectRuntime:
        """The company's runtime, built and loaded on first use. ``NotFoundError`` for a company
        that does not exist, or is switched off unless ``allow_disabled`` (an operator inspecting
        what a switched-off company holds)."""
        company = await self._companies.find(company_id)
        if company is None or (not company.serves and not allow_disabled):
            raise NotFoundError("company not found", details={"company": company_id})
        runtime = self._runtimes.get(company_id)
        if runtime is not None:
            return runtime
        async with self._locks.setdefault(company_id, asyncio.Lock()):
            runtime = self._runtimes.get(company_id)
            if runtime is None:
                runtime = self._build(company_id)
                if company.serves:
                    # Never raises: a blueprint that cannot load leaves the core personas serving.
                    await runtime.deployment.startup()
                    await runtime.drift.refresh()
                self._runtimes[company_id] = runtime
        return runtime

    async def startup(self) -> None:
        """Build and load every serving company's runtime. One that fails is logged, not fatal."""
        try:
            companies = await self._companies.list()
        except Exception:
            logger.warning("could not list companies at startup", exc_info=True)
            return
        for company in companies:
            if company.serves and company.id not in self._runtimes:
                try:
                    await self.get(company.id)
                except Exception:
                    logger.warning("company runtime failed to start", extra={"company": company.id}, exc_info=True)

    async def sync(self) -> None:
        """Bring this worker in line with the stores: load a company created elsewhere, drop the
        agents of one switched off elsewhere, and reconcile every live blueprint pointer."""
        try:
            companies = {c.id: c for c in await self._companies.list()}
        except Exception:
            logger.debug("company sync skipped", exc_info=True)
            companies = {}
        legacy = await self._companies.find(LEGACY_PROJECT_ID)
        if legacy is not None:
            companies.setdefault(legacy.id, legacy)
        for company in companies.values():
            runtime = self._runtimes.get(company.id)
            try:
                if runtime is None:
                    if company.serves:
                        await self.get(company.id)
                    continue
                if company.serves:
                    await runtime.deployment.sync()
                else:
                    await runtime.deployment.unload()
                await runtime.drift.refresh()
            except Exception:  # pragma: no cover - defensive; sync() already swallows store errors
                logger.exception("company sync failed", extra={"company": company.id})

    async def readiness(self) -> dict[str, Any]:
        """For the PUBLIC ``/health/ready``: the default company's fields (unchanged shape) plus
        counts. Never a company name, state, version or digest -- that report is open to anyone, and
        listing them would undo the rule that nobody learns which companies exist (the company
        routes answer one 404 for every refusal). Per-company state is :meth:`statuses`, Super Admin only."""
        default = self._runtimes.get(await self.default_id()) or self._runtimes.get(LEGACY_PROJECT_ID)
        base: dict[str, Any] = (await default.deployment.readiness() if default is not None
                                else {"healthy": True, "state": "core_only"})
        states = [(await rt.deployment.readiness()).get("state") for rt in self._runtimes.values()]
        return {**base, "companies": {"live": states.count("active"), "degraded": states.count("degraded")}}

    async def statuses(self) -> dict[str, dict[str, Any]]:
        """Each built company's blueprint status, by company id. For Super Admin routes only."""
        return {pid: await rt.deployment.readiness() for pid, rt in sorted(self._runtimes.items())}

    async def shutdown(self) -> None:
        for runtime in list(self._runtimes.values()):
            try:
                await runtime.jobs.shutdown()
            except Exception:  # pragma: no cover - defensive
                logger.debug("company jobs shutdown failed", exc_info=True)
