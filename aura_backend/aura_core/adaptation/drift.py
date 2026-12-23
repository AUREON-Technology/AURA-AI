"""The drift watch (adaptation upgrade, tier 4; roadmap AP11).

A deployed blueprint was compiled from one twin version. The connected system keeps changing
after that: a column is renamed, a table added, a document edited. Nothing used to notice until a
generated tool failed in someone's chat. :class:`DriftWatch` closes that loop:

1. **Check** (a background job, on a schedule or on request): take a twin snapshot, then compare
   the *structure* of the newest twin with the twin the live blueprint was compiled from
   (:func:`~aura_core.adaptation.twin.structural_diff`: statistics, labels and provenance left out).
2. **Impact**: map each change to the live tools that read what changed. A tool whose table or a
   column it reads was removed or renamed is ``paused`` (a call would fail or read the wrong
   thing); one whose inputs changed shape but are still there is marked ``review``.
3. **Finding**: record it as an open :class:`~aura_core.domain.adaptation_ops.DriftFinding` for the
   drift inbox. Paused tools refuse calls (with a plain reason) while the finding is open.
4. **Decide** (the Super Admin): *compile* a new blueprint version from the new twin -- it goes
   through evaluation, approval and deployment like any other, nothing auto-applies (ADR-024) --
   or *dismiss* the finding until the next check, which resumes the paused tools.

A later check that no longer sees the change resolves the open finding. Documents whose bytes
changed since approval are listed too; project knowledge already holds them (``knowledge.py``).
"""

from __future__ import annotations

import dataclasses
from typing import Any, Mapping, Sequence

from ..domain.adaptation_ops import DriftFinding, DriftState
from ..domain.ausm import AusmElement, ElementKind, ProjectTwin
from ..domain.blueprint import Blueprint, generated_tool_name
from ..domain.discovery import DiscoveryBudget
from ..domain.errors import ConflictError, NotFoundError
from ..domain.templates import TemplateKind
from ..observability.logging import get_logger
from .twin import structural_diff

__all__ = ["DriftWatch", "blueprint_impact", "MAX_LISTED_CHANGES"]

logger = get_logger("adaptation.drift")

#: Changes listed on one finding; the counts still cover every change.
MAX_LISTED_CHANGES = 500


def _name(element: AusmElement | None) -> str:
    if element is None:
        return ""
    value = element.properties.get("identifier")
    return str(value) if isinstance(value, str) else element.locator


def _tool_dependencies(bp: Blueprint, twin: ProjectTwin) -> dict[str, set[str]]:
    """Blueprint tool name -> the twin element ids it reads (its template's table and columns,
    plus its capability's target and evidence)."""
    entities: dict[tuple[str, str, str], AusmElement] = {}
    attributes: dict[tuple[str, str], str] = {}
    for element in twin.elements:
        if element.kind is ElementKind.ENTITY:
            schema = element.properties.get("schema")
            entities[(element.source_id, str(schema), _name(element))] = element
    for element in twin.of_kind(ElementKind.ATTRIBUTE):
        if element.parent:
            attributes[(element.parent, _name(element))] = element.id
    evidence = {f"{c.id}@{c.target}": {c.target, *c.evidence} for c in bp.capabilities}
    templates = {t.id: t for t in bp.templates}
    out: dict[str, set[str]] = {}
    for tool in bp.tools:
        deps = set(evidence.get(tool.capability, set()))
        template = templates.get(tool.template)
        if template is not None and template.kind is TemplateKind.SQL and template.sql is not None:
            sql = template.sql
            entity = entities.get((template.connector, sql.schema, sql.table))
            if entity is not None:
                deps.add(entity.id)
                read = ([c.name for c in sql.columns] + [f.column for f in sql.filters + sql.any_of]
                        + [a.column for a in sql.aggregates if a.column] + list(sql.group_by) + list(sql.order_by))
                for column in read:
                    found = attributes.get((entity.id, column))
                    # A column the template reads that the base twin does not hold under its
                    # table is itself a break waiting to happen: depend on a sentinel id.
                    deps.add(found if found is not None else f"missing:{entity.id}:{column}")
        out[tool.name] = deps
    return out


def blueprint_impact(bp: Blueprint, base: ProjectTwin, latest: ProjectTwin) -> dict[str, Any]:
    """``{"changes": [...], "affected_tools": [...], "documents": [...]}`` for one live blueprint."""
    diff = structural_diff(base, latest)
    before = {e.id: e for e in base.elements}
    after = {e.id: e for e in latest.elements}
    renamed = {r.old_id: r.new_id for r in diff.renames}
    changes: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    for element_id in diff.removed:
        element = before[element_id]
        entry = {"element": element_id, "kind": str(element.kind), "name": _name(element),
                 "change": "renamed" if element_id in renamed else "removed"}
        if element_id in renamed:
            entry["new_element"] = renamed[element_id]
            entry["new_name"] = _name(after.get(renamed[element_id]))
        changes.append(entry)
    renamed_targets = set(renamed.values())
    for element_id in diff.added:
        if element_id in renamed_targets:
            continue
        element = after[element_id]
        changes.append({"element": element_id, "kind": str(element.kind), "name": _name(element), "change": "added"})
    for change in diff.changed:
        element = after.get(change.id)
        entry = {"element": change.id, "kind": str(change.kind), "name": _name(element),
                 "change": "changed", "fields": list(change.fields)}
        if change.kind is ElementKind.DOCUMENT:
            documents.append({"element": change.id, "name": _name(element)})
        else:
            changes.append(entry)
    changes.sort(key=lambda c: (c["element"], c["change"]))

    broken = set(diff.removed)
    reshaped = {c.id for c in diff.changed if c.kind is not ElementKind.DOCUMENT}
    affected: list[dict[str, Any]] = []
    for tool, deps in sorted(_tool_dependencies(bp, base).items()):
        missing = {d for d in deps if d.startswith("missing:")}
        registry = generated_tool_name(bp.project.version, tool, bp.project.id)
        capability = next((t.capability for t in bp.tools if t.name == tool), "")
        if deps & broken or missing:
            affected.append({"tool": registry, "capability": capability, "effect": "paused"})
        elif deps & reshaped:
            affected.append({"tool": registry, "capability": capability, "effect": "review"})
    return {"changes": changes, "affected_tools": affected, "documents": documents,
            "total_changes": len(changes)}


class DriftWatch:
    def __init__(self, *, project_id: str, twins: Any, blueprints: Any, store: Any, compiler: Any,
                 clock: Any, budget: DiscoveryBudget | None = None, audit: Any = None, metrics: Any = None) -> None:
        self._project_id = project_id
        self._twins = twins
        self._blueprints = blueprints
        self._store = store
        self._compiler = compiler
        self._clock = clock
        self._budget = budget or DiscoveryBudget()
        self._audit = audit
        self._metrics = metrics
        self._paused: frozenset[str] = frozenset()

    # -- the check --------------------------------------------------------------------------

    async def check(self, *, by: str, progress: Any = None) -> dict[str, Any]:
        """Snapshot, compare with the live blueprint's twin, record or resolve the finding."""
        snapshot = await self._twins.snapshot(by=by, budget=self._budget, progress=progress)
        pointer = await self._blueprints.active(self._project_id)
        if pointer is None:
            return {"state": "no_live_blueprint", "twin_version": snapshot.version.version}
        record = await self._blueprints.get(self._project_id, pointer.version)
        if record is None:
            return {"state": "no_live_blueprint", "twin_version": snapshot.version.version}
        bp = record.blueprint
        base = await self._twins.get(bp.project.twin_version)
        latest = await self._twins.get(snapshot.version.version)
        if base is None or latest is None:
            raise ConflictError("the twin the live blueprint was compiled from is no longer stored",
                                details={"twin_version": bp.project.twin_version})
        if progress is not None:
            await progress(step="impact")
        impact = blueprint_impact(bp, base[1], latest[1])
        open_findings = await self._store.findings(self._project_id, state=DriftState.OPEN)
        now = self._clock.now()
        if not impact["changes"] and not impact["documents"]:
            for finding in open_findings:
                await self._store.put_finding(dataclasses.replace(finding, state=DriftState.RESOLVED,
                                                                  decided_at=now, decided_by="drift-watch"))
            await self.refresh()
            await self._record("check", by, "clean", {"twin_version": latest[0].version})
            return {"state": "clean", "twin_version": latest[0].version, "resolved": len(open_findings)}
        finding_id = f"drift_{pointer.version}_{latest[0].version}"
        finding = DriftFinding(
            id=finding_id, project_id=self._project_id, state=DriftState.OPEN, found_at=now,
            from_twin=bp.project.twin_version, to_twin=latest[0].version, active_version=pointer.version,
            changes=tuple(impact["changes"][:MAX_LISTED_CHANGES]), affected_tools=tuple(impact["affected_tools"]),
            documents=tuple(impact["documents"]),
        )
        existing = await self._store.get_finding(self._project_id, finding_id)
        if existing is not None and existing.state is not DriftState.OPEN:
            # Already decided for this exact live version and twin: do not reopen it.
            await self.refresh()
            return {"state": "already_decided", "finding": existing.summary()}
        for older in open_findings:
            if older.id != finding_id:
                await self._store.put_finding(dataclasses.replace(older, state=DriftState.RESOLVED,
                                                                  decided_at=now, decided_by="drift-watch"))
        await self._store.put_finding(finding)
        await self.refresh()
        await self._record("check", by, "drift", finding.summary())
        return {"state": "drift", "finding": finding.summary()}

    # -- decisions --------------------------------------------------------------------------

    async def findings(self, *, state: DriftState | None = None, limit: int = 50) -> Sequence[DriftFinding]:
        return await self._store.findings(self._project_id, state=state, limit=limit)

    async def get(self, finding_id: str) -> DriftFinding:
        finding = await self._store.get_finding(self._project_id, finding_id)
        if finding is None:
            raise NotFoundError("drift finding not found", details={"id": finding_id})
        return finding

    async def dismiss(self, finding_id: str, *, by: str) -> DriftFinding:
        """Keep the live version as is until the next check; its paused tools resume."""
        finding = await self._open(finding_id)
        dismissed = dataclasses.replace(finding, state=DriftState.DISMISSED, decided_by=by,
                                        decided_at=self._clock.now())
        await self._store.put_finding(dismissed)
        await self.refresh()
        await self._record("dismiss", by, "dismissed", dismissed.summary())
        return dismissed

    async def compile(self, finding_id: str, *, by: str, role_bindings: Mapping[str, Sequence[str]] | None = None,
                      allow_personal: Sequence[str] | None = None) -> tuple[DriftFinding, Any]:
        """Compile a new ``proposed`` blueprint from the finding's twin. It still has to pass the
        gate, be approved and be deployed; until then the paused tools stay paused.

        With neither ``role_bindings`` nor ``allow_personal`` given, the live version's choices
        carry over: its role bindings whose roles were rediscovered, and the tables whose personal
        columns it showed. The approver sees the result in the new version's review."""
        finding = await self._open(finding_id)
        if role_bindings is None and allow_personal is None:
            role_bindings, allow_personal = await self._carried_choices(finding)
        record = await self._compiler.compile(finding.to_twin, by=by, role_bindings=role_bindings,
                                              allow_personal=allow_personal)
        compiled = dataclasses.replace(finding, state=DriftState.COMPILED, decided_by=by,
                                       decided_at=self._clock.now(), compiled_version=record.version)
        await self._store.put_finding(compiled)
        await self.refresh()
        await self._record("compile", by, "compiled", compiled.summary())
        return compiled, record

    async def _carried_choices(self, finding: DriftFinding) -> tuple[dict[str, list[str]] | None, list[str]]:
        from .exposure import Exposure, classify

        record = await self._blueprints.get(self._project_id, finding.active_version)
        found = await self._twins.get(finding.to_twin)
        if record is None or found is None:
            return None, []
        twin = found[1]
        roles = {e.id for e in twin.of_kind(ElementKind.ROLE)}
        bindings: dict[str, list[str]] = {}
        for binding in record.blueprint.security.role_bindings:
            if binding.role in roles:
                bindings.setdefault(binding.aura_role, []).append(binding.role)
        entity_of = {(e.source_id, str(e.properties.get("schema")), e.properties.get("identifier")): e.id
                     for e in twin.of_kind(ElementKind.ENTITY)}
        allowed: set[str] = set()
        for template in record.blueprint.templates:
            sql = template.sql
            if sql is None:
                continue
            read = [c.name for c in sql.columns] + [a.column for a in sql.aggregates if a.column]
            if any(classify(name) is Exposure.PERSONAL for name in read):
                entity = entity_of.get((template.connector, sql.schema, sql.table))
                if entity is not None:
                    allowed.add(entity)
        return (bindings or None), sorted(allowed)

    async def _open(self, finding_id: str) -> DriftFinding:
        finding = await self.get(finding_id)
        if finding.state is not DriftState.OPEN:
            raise ConflictError("this drift finding was already decided", details={"state": finding.state.value})
        return finding

    # -- paused tools -----------------------------------------------------------------------

    async def refresh(self) -> frozenset[str]:
        """Reload the paused tool names from the open findings (each worker, every sync).

        A compiled finding keeps its tools paused too: the new version is not live yet, and the
        live one still reads what changed. Deploying any version retires the old tools anyway."""
        try:
            paused: set[str] = set()
            for state in (DriftState.OPEN, DriftState.COMPILED):
                for finding in await self._store.findings(self._project_id, state=state, limit=20):
                    paused |= finding.paused_tools
            self._paused = frozenset(paused)
        except Exception:  # the store briefly unreachable: keep the last known set
            logger.debug("drift refresh skipped", exc_info=True)
        return self._paused

    def is_paused(self, tool_name: str) -> bool:
        return tool_name in self._paused

    async def _record(self, action: str, by: str, outcome: str, detail: Mapping[str, Any]) -> None:
        if self._audit is None:
            return
        from ..ports.runtime import AuditEvent

        try:
            await self._audit.record(AuditEvent(action=f"adaptation.drift.{action}", actor=by,
                                                resource=f"drift:{self._project_id}", outcome=outcome,
                                                detail=dict(detail)))
        except Exception:  # pragma: no cover - defensive
            logger.debug("drift audit write failed", exc_info=True)
