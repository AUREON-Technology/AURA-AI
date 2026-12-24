"""Operator HTTP surface for kernel services already on the container.

Kept out of ``v3.py`` so the gateway adapter does not become a monolith.
Every mutating handler writes an audit event. SuperAdmin-only routes are
marked with ``require_super_admin``.
"""

import asyncio
from datetime import datetime
from typing import Any, Callable, Literal, Sequence

from ..domain.errors import (
    ConflictError,
    FeatureDisabledError,
    KnowledgeError,
    NotFoundError,
    ValidationError,
)
from ..domain.identifiers import DocumentId
from ..domain.knowledge import (
    DEFAULT_ALLOWED_LICENSES,
    IndexIdentity,
    KnowledgeSource,
    LicenseStatus,
    SourceType,
    TrustTier,
)
from ..knowledge.content_policy import ALLOWED_KEY, HELD_KEY, is_adult_content
from ..knowledge.source_retirement import active_documents, documents_of_source, retire_source_documents
from ..learning.approval import ApprovalKind
from ..learning.open_apis import MAX_TOPIC_CHARS, MAX_TOPICS, reads_topics, wikipedia_topics
from ..learning.refresh_runs import RefreshRunTracker
from ..mlops.model_registry import ModelStage
from ..observability.logging import get_logger
from .admin_operations import operations_for

logger = get_logger("api.v3.admin")

#: Approval kinds only a Super Admin may decide (approve or reject).
_SUPER_ADMIN_APPROVAL_KINDS = frozenset(
    {ApprovalKind.CONNECTOR_REGISTRATION, ApprovalKind.BLUEPRINT_DEPLOYMENT}
)


def _source_payload(
    source: KnowledgeSource, allowed_licenses: Sequence[str] = DEFAULT_ALLOWED_LICENSES,
    fetcher: str | None = None,
) -> dict[str, Any]:
    payload = {
        "id": source.id,
        "type": str(source.type),
        "uri": source.uri,
        "enabled": source.enabled,
        "trust_tier": int(source.trust_tier),
        "schedule_cron": source.schedule_cron,
        "max_documents": source.max_documents,
        "max_bytes_per_document": source.max_bytes_per_document,
        "last_success_at": source.last_success_at.isoformat() if source.last_success_at else None,
        "last_cursor": source.last_cursor,
        "owner": source.owner_id.value if source.owner_id else None,
        "name": source.name,
        "publisher": source.publisher,
        "domains": list(source.domains),
        "language": source.language,
        "license_spdx": source.license_spdx,
        "license_status": str(source.license_status),
        "attribution": source.attribution,
        # False means the nightly refresh will skip it: a global source needs an approved licence
        # on the allow-list (D-001). Shown so an operator does not have to infer it.
        "ingestible": source.permits_global_corpus(allowed_licenses),
        # Who force-added it past the licence checks, when, why and what was skipped (ADR-078).
        # Only while the force is what lets it in; the record itself stays on the row.
        "license_override": (
            dict(source.license_override)
            if source.license_status is LicenseStatus.OVERRIDDEN and source.license_override
            else None
        ),
    }
    if source.owner_id is None and reads_topics(source):
        # The topics a Wikipedia source reads, its own or the defaults (2026-12-24).
        payload["topics"] = list(wikipedia_topics(source))
    if fetcher is not None:
        # Which reader the refresh uses for it: an official API ("api:arxiv"), the site reader
        # ("site": feed, sitemap or links) or the single page ("page"). Learning/source_router.py.
        payload["fetcher"] = fetcher
    return payload


def _checked_licence(spdx: str | None, allowed: Sequence[str]) -> LicenseStatus:
    """The status a stated licence earns: approved if it is on the allow-list, else a refusal.

    Stating the licence is the Super Admin's attestation that they read the source's terms.
    Nothing stated leaves the status unknown, which keeps the source registered but inert.
    """
    if not spdx or not spdx.strip():
        return LicenseStatus.UNKNOWN
    if spdx.strip().lower() not in {a.strip().lower() for a in allowed}:
        raise ValidationError(
            "this licence is not accepted for the global corpus",
            details={"license_spdx": spdx, "allowed": list(allowed)},
        )
    return LicenseStatus.APPROVED


#: The licence checks a forced add can skip, named in the override record and the audit event.
LICENCE_NOT_STATED = "licence_not_stated"
LICENCE_NOT_ON_ALLOW_LIST = "licence_not_on_allow_list"


def _skipped_licence_checks(spdx: str | None, allowed: Sequence[str]) -> list[str]:
    """Which licence checks a source with this licence would fail (empty: it passes them all).

    Without a licence the source would be registered but inert; with one outside the allow-list
    it would be refused. Either way the nightly refresh would not fetch it (D-001).
    """
    if not spdx or not spdx.strip():
        return [LICENCE_NOT_STATED]
    if spdx.strip().lower() not in {a.strip().lower() for a in allowed}:
        return [LICENCE_NOT_ON_ALLOW_LIST]
    return []


def _force_reason(force: bool, reason: str | None) -> str | None:
    """The reason a forced add must give, cleaned; ``None`` when nothing is forced."""
    if not force:
        if reason is not None and reason.strip():
            raise ValidationError("force_reason is only used with force=true")
        return None
    cleaned = (reason or "").strip()
    if len(cleaned) < 3:
        raise ValidationError(
            "a forced add needs force_reason: say why the licence checks are skipped"
        )
    return cleaned


def _clean_domains(domains: Sequence[str]) -> tuple[str, ...]:
    cleaned = tuple(dict.fromkeys(d.strip().lower() for d in domains if d and d.strip()))
    if any(len(d) > 64 for d in cleaned):
        raise ValidationError("a domain is at most 64 characters")
    return cleaned


def _parse_index_name(physical_name: str, fallback: IndexIdentity) -> IndexIdentity:
    parts = physical_name.rsplit("__", 3)
    if len(parts) != 4 or not parts[1].startswith("v"):
        raise ValidationError(
            "physical_name must look like logical__vN__model__dimension",
            details={"physical_name": physical_name},
        )
    logical, version, model, dimension = parts
    return IndexIdentity(
        logical_name=logical,
        schema_version=int(version[1:]),
        embedding_model_id=model,
        dimension=int(dimension),
        distance=fallback.distance,
    )


def _ollama(container: Any) -> Any:
    from ..llm.providers.ollama import OllamaProvider

    for provider in container.providers:
        if isinstance(provider, OllamaProvider):
            return provider
    return None


def register_admin_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    require_admin: Callable,
    require_super_admin: Callable,
    audit_admin: Callable,
    Body: Any,
    Depends: Any,
    HTTPException: Any,
    JSONResponse: Any,
    Query: Any,
    Request: Any,
    idempotent: Any = (),
) -> None:
    from pydantic import BaseModel, Field

    class SourceCreateRequest(BaseModel):
        # The id becomes a path segment (PATCH/DELETE /admin/sources/{source_id}), so it may not
        # contain anything a URL path treats specially -- '/', '?', '#', '%' -- nor be '.' or
        # '..' (audit INT-030). Starting with a letter or digit rules out the last two.
        id: str = Field(
            min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
        )
        type: str = "web"
        uri: str = Field(min_length=8, max_length=2000)
        trust_tier: int = 2
        enabled: bool = True
        max_documents: int = Field(default=1000, ge=1, le=50_000)
        max_bytes_per_document: int = Field(default=5 * 1024 * 1024, ge=1024)
        schedule_cron: str = "0 2 * * *"
        # Provenance (WP3). All optional: without a licence the source is registered but inert.
        name: str = Field(default="", max_length=200)
        publisher: str = Field(default="", max_length=200)
        domains: list[str] = Field(default_factory=list, max_length=20)
        language: str | None = Field(default=None, max_length=16)
        license_spdx: str | None = Field(default=None, max_length=64)
        attribution: str = Field(default="", max_length=500)
        # Super Admin only (ADR-078): register the source even when its licence is missing or
        # outside the allow-list, so the refresh fetches it anyway. Needs force_reason, and is
        # recorded on the source and in the audit log.
        force: bool = False
        force_reason: str | None = Field(default=None, max_length=500)

    class SourceProvenanceRequest(BaseModel):
        name: str | None = Field(default=None, max_length=200)
        publisher: str | None = Field(default=None, max_length=200)
        domains: list[str] | None = Field(default=None, max_length=20)
        language: str | None = Field(default=None, max_length=16)
        license_spdx: str | None = Field(default=None, max_length=64)
        attribution: str | None = Field(default=None, max_length=500)
        # True marks the source restricted (never ingested, whatever licence it states); False
        # lifts that and falls back to what the stated licence earns. Left out, a restricted
        # source stays restricted even when its licence text is corrected (D3).
        restricted: bool | None = None
        # As on registration (ADR-078): accept the stated (or already stored) licence past the
        # checks. Does not lift a takedown by itself; send restricted=false with it for that.
        force: bool = False
        force_reason: str | None = Field(default=None, max_length=500)

    class SourceForceAllRequest(BaseModel):
        # Why every unlicensed source is let in at once (ADR-078 amendment): recorded on each
        # source and in the audit log, as a single forced add's reason is.
        force_reason: str = Field(min_length=3, max_length=500)

    class SourceLeftAlone(BaseModel):
        id: str
        # per_user_source, taken_down or already_in
        why: str

    class SourceForceAllResult(BaseModel):
        # What Force all did: the ids it forced, the ids it approved, and the ones it left, with why.
        forced: list[str]
        approved: list[str]
        left: list[SourceLeftAlone]

    class SourceTakedownRequest(BaseModel):
        reason: str = Field(min_length=3, max_length=500)

    class SourceTopicsRequest(BaseModel):
        # Empty puts the source back on the default topics.
        topics: list[str] = Field(max_length=MAX_TOPICS)

    class HeldArticleAllowRequest(BaseModel):
        source_id: str = Field(min_length=1, max_length=128)
        document_id: str = Field(min_length=1, max_length=512)
        # False takes an earlier Allow back, so the article is held again.
        allowed: bool = True

    class HeldArticleRemoveRequest(BaseModel):
        document_id: str = Field(min_length=1, max_length=512)

    class SourceReply(BaseModel):
        source: dict[str, Any]

    class HeldArticle(BaseModel):
        document_id: str
        title: str
        uri: str | None = None
        source_id: str
        # Stored and hidden from every search, or left out by the last refresh.
        stored: bool
        can_allow: bool

    class HeldBackReply(BaseModel):
        articles: list[HeldArticle]
        allowed: list[HeldArticle]

    class HeldArticleAllowReply(BaseModel):
        document_id: str
        allowed: bool

    class HeldArticleRemoveReply(BaseModel):
        document_id: str
        removed: bool

    class RefreshTriggerRequest(BaseModel):
        # A dry run is the default: it fetches and gates every source and reports what would be
        # applied, and writes nothing. Changing the corpus has to be asked for.
        dry_run: bool = True

    class SourceEnableRequest(BaseModel):
        enabled: bool

    class IndexRollbackRequest(BaseModel):
        physical_name: str = Field(min_length=1, max_length=512)

    class ApprovalDecideRequest(BaseModel):
        approved: bool
        note: str = ""

    class ModelTransitionRequest(BaseModel):
        to: str
        approval_id: str | None = None
        canary_percent: int = Field(default=0, ge=0, le=100)
        force: bool = False

    class ModelRollbackRequest(BaseModel):
        to_version: str = Field(min_length=1, max_length=64)

    class LocalModelPullRequest(BaseModel):
        name: str = Field(min_length=1, max_length=200)

    class LearningApprovalRequest(BaseModel):
        base_model: str = ""

    class FineTuneJobRequest(BaseModel):
        approval_id: str = Field(min_length=1, max_length=128)
        base_model: str = ""
        run_inline: bool = True

    class ModelImportRequest(BaseModel):
        model_id: str = Field(default="aura-ft", min_length=1, max_length=128)
        version: str = Field(min_length=1, max_length=64)
        artefact_uri: str = Field(min_length=1, max_length=512)
        approval_id: str = Field(min_length=1, max_length=128)
        dataset_digest: str = Field(min_length=1, max_length=128)
        provider_kind: str = "ollama"
        base_model: str = ""
        notes: str = ""

    class PromotionApprovalRequest(BaseModel):
        model_id: str = Field(min_length=1, max_length=128)
        version: str = Field(min_length=1, max_length=64)
        summary: str = ""

    def _override_record(caller: Any, reason: str, skipped: Sequence[str], spdx: str | None) -> dict:
        return {
            "by": caller.email or caller.user_id.value,
            "by_user_id": caller.user_id.value,
            "at": container.clock.now().isoformat(),
            "reason": reason,
            "skipped_checks": list(skipped),
            "license_spdx": spdx,
        }

    async def _audit_force(
        request: Any, caller: Any, source_id: str, record: dict, previous_status: str | None
    ) -> None:
        # Its own action, so every forced add is one filter away in the audit log.
        await audit_admin(
            request, caller, "admin.source.force", source_id, "ok",
            detail={
                "skipped_checks": record["skipped_checks"],
                "license_spdx": record["license_spdx"],
                "reason": record["reason"],
                "previous_status": previous_status,
            },
        )

    @router.get("/admin/audit")
    async def list_audit(
        caller=Depends(principal),
        actor: str | None = Query(default=None),
        action: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
        before: datetime | None = Query(default=None),
    ) -> JSONResponse:
        """Newest first. ``next_before`` (when a full page came back) is the ``before`` for the
        next, older page (audit A5: events past the newest 100 were unreachable)."""
        require_admin(caller)
        events = await container.audit.query(actor=actor, action=action, before=before, limit=limit)
        oldest = events[-1].at if events and len(events) == limit else None
        return JSONResponse(content={
            "events": [event.as_dict() for event in events],
            "next_before": oldest.isoformat() if oldest is not None else None,
        })

    @router.get("/admin/sources")
    async def list_sources(caller=Depends(principal)) -> JSONResponse:
        require_admin(caller)
        registry = container.sources
        listing = getattr(registry, "list_all", None)
        sources = await listing() if listing else await registry.list_enabled()
        allowed = container.settings.knowledge.allowed_licenses
        describe = getattr(container.source_fetcher, "describe", None)
        return JSONResponse(content={"sources": [
            _source_payload(s, allowed, describe(s) if describe else None) for s in sources
        ]})

    @router.post("/admin/sources", dependencies=list(idempotent))
    async def create_source(
        request: Request, payload: SourceCreateRequest, caller=Depends(principal)
    ) -> JSONResponse:
        require_super_admin(caller)
        source_type = SourceType(payload.type)
        owner_id = None
        if source_type is SourceType.CONNECTOR:
            # AP10: a connector's documents are its project's knowledge, and untrusted text. The
            # owner is never caller-chosen; the trust tier is capped rather than silently lowered.
            twins = getattr(container, "twins", None)
            if twins is None:
                raise FeatureDisabledError("Track AP is not enabled on this install", feature="track_ap")
            if payload.trust_tier > int(TrustTier.COMMUNITY):
                raise ValidationError("connector content is untrusted: trust_tier must be 0 or 1",
                                      details={"trust_tier": payload.trust_tier})
            from ..adaptation.knowledge import project_owner

            owner_id = project_owner(twins.project_id)
        allowed = container.settings.knowledge.allowed_licenses
        reason = _force_reason(payload.force, payload.force_reason)
        if reason is not None:
            # Checked here as well as at the top: the force is what bypasses the policy, so it
            # must never depend on the route's own guard staying Super Admin only.
            require_super_admin(caller)
            if owner_id is not None:
                raise ValidationError("force applies to global sources only")
        spdx = (payload.license_spdx or "").strip() or None
        override = None
        skipped = _skipped_licence_checks(spdx, allowed) if reason is not None else []
        if skipped:
            license_status = LicenseStatus.OVERRIDDEN
            override = _override_record(caller, reason, skipped, spdx)
        else:
            # A connector's documents belong to its project, so the global licence policy does
            # not apply to it; for any other source a stated licence is checked before anything is
            # stored. A forced add whose licence passes anyway is an ordinary approval.
            license_status = (
                LicenseStatus.UNKNOWN if owner_id is not None
                else _checked_licence(payload.license_spdx, allowed)
            )
        source = KnowledgeSource(
            id=payload.id,
            type=source_type,
            uri=payload.uri,
            enabled=payload.enabled,
            trust_tier=TrustTier(payload.trust_tier),
            owner_id=owner_id,
            max_documents=payload.max_documents,
            max_bytes_per_document=payload.max_bytes_per_document,
            schedule_cron=payload.schedule_cron,
            name=payload.name.strip(),
            publisher=payload.publisher.strip(),
            domains=_clean_domains(payload.domains),
            language=(payload.language or "").strip() or None,
            license_spdx=spdx,
            license_status=license_status,
            attribution=payload.attribution.strip(),
            license_override=override,
        )
        await container.sources.register(source)
        await audit_admin(
            request, caller, "admin.source.register", source.id, "ok",
            detail={"license_spdx": source.license_spdx, "license_status": str(source.license_status)},
        )
        if override is not None:
            await _audit_force(request, caller, source.id, override, None)
        return JSONResponse(content={"source": _source_payload(source, allowed)})

    @router.put("/admin/sources/{source_id}/provenance")
    async def update_source_provenance(
        request: Request,
        source_id: str,
        payload: SourceProvenanceRequest,
        caller=Depends(principal),
    ) -> JSONResponse:
        """Add or correct a source's provenance and licence (WP3, D-001).

        Naming a licence on the allow-list approves it; one outside the list is refused and
        nothing changes. Super Admin only: stating the licence attests the terms were read.
        """
        require_super_admin(caller)
        existing = await container.sources.get(source_id)
        if existing is None:
            raise NotFoundError(f"unknown source {source_id!r}")
        allowed = container.settings.knowledge.allowed_licenses
        license_status = None
        override = None
        if payload.restricted is not None and existing.owner_id is not None:
            raise ValidationError("restricted applies to global sources only")
        reason = _force_reason(payload.force, payload.force_reason)
        if reason is not None:
            require_super_admin(caller)
            if existing.owner_id is not None:
                raise ValidationError("force applies to global sources only")
            if payload.restricted is True:
                raise ValidationError("force and restricted=true contradict each other")
            if existing.license_status is LicenseStatus.RESTRICTED and payload.restricted is not False:
                # A takedown is lifted only on purpose (D3), forced or not.
                raise ValidationError(
                    "this source was taken down; send restricted=false with force to bring it back"
                )
        if existing.owner_id is None and reason is not None:
            spdx = (
                payload.license_spdx.strip() if payload.license_spdx is not None
                else existing.license_spdx
            ) or None
            skipped = _skipped_licence_checks(spdx, allowed)
            if skipped:
                license_status = LicenseStatus.OVERRIDDEN
                override = _override_record(caller, reason, skipped, spdx)
            else:
                license_status = LicenseStatus.APPROVED
        elif existing.owner_id is None:
            if payload.restricted is True:
                license_status = LicenseStatus.RESTRICTED
            elif payload.license_spdx is not None:
                checked = _checked_licence(payload.license_spdx, allowed)
                # A takedown is not undone by editing the licence text: lifting it is explicit.
                if existing.license_status is LicenseStatus.RESTRICTED and payload.restricted is not False:
                    license_status = None
                else:
                    license_status = checked
            elif payload.restricted is False and existing.license_status is not LicenseStatus.OVERRIDDEN:
                license_status = _checked_licence(existing.license_spdx, allowed)
        await container.sources.update_provenance(
            source_id,
            name=payload.name.strip() if payload.name is not None else None,
            publisher=payload.publisher.strip() if payload.publisher is not None else None,
            domains=_clean_domains(payload.domains) if payload.domains is not None else None,
            language=payload.language.strip() if payload.language is not None else None,
            license_spdx=payload.license_spdx.strip() if payload.license_spdx is not None else None,
            license_status=license_status,
            attribution=payload.attribution.strip() if payload.attribution is not None else None,
            license_override=override,
        )
        await audit_admin(
            request, caller, "admin.source.provenance", source_id, "ok",
            detail={"license_spdx": payload.license_spdx, "restricted": payload.restricted,
                    "force": payload.force},
        )
        if override is not None:
            await _audit_force(request, caller, source_id, override, str(existing.license_status))
        updated = await container.sources.get(source_id)
        return JSONResponse(content={"source": _source_payload(updated, allowed)})

    @router.post(
        "/admin/sources/force-all",
        dependencies=list(idempotent),
        response_model=SourceForceAllResult,
    )
    async def force_all_sources(
        request: Request, payload: SourceForceAllRequest, caller=Depends(principal)
    ) -> JSONResponse:
        """Force every global source the licence checks keep out, in one action (ADR-078).

        Each one is forced exactly as ``PUT /admin/sources/{id}/provenance`` with ``force`` would
        force it: an ``overridden`` status, the override record and an ``admin.source.force``
        audit entry. Left alone, and listed with why: per-user (connector) sources, sources that
        were taken down (lifting a takedown stays a deliberate, per-source act) and sources that
        are already in. Enabled or not is not changed.
        """
        require_super_admin(caller)
        reason = _force_reason(True, payload.force_reason) or ""
        allowed = container.settings.knowledge.allowed_licenses
        registry = container.sources
        listing = getattr(registry, "list_all", None)
        sources = await listing() if listing else await registry.list_enabled()
        forced: list[str] = []
        approved: list[str] = []
        left: list[dict[str, str]] = []
        for source in sorted(sources, key=lambda s: s.id):
            if source.owner_id is not None:
                left.append({"id": source.id, "why": "per_user_source"})
                continue
            if source.license_status is LicenseStatus.RESTRICTED:
                left.append({"id": source.id, "why": "taken_down"})
                continue
            if source.permits_global_corpus(allowed):
                left.append({"id": source.id, "why": "already_in"})
                continue
            spdx = source.license_spdx or None
            skipped = _skipped_licence_checks(spdx, allowed)
            if skipped:
                override = _override_record(caller, reason, skipped, spdx)
                await registry.update_provenance(
                    source.id, license_status=LicenseStatus.OVERRIDDEN, license_override=override
                )
                await _audit_force(request, caller, source.id, override, str(source.license_status))
                forced.append(source.id)
            else:
                # An allow-listed licence that was never approved: approving is all it needs.
                await registry.update_provenance(source.id, license_status=LicenseStatus.APPROVED)
                approved.append(source.id)
        await audit_admin(
            request, caller, "admin.source.force_all", "sources", "ok",
            detail={"reason": reason, "forced": forced, "approved": approved,
                    "left": [entry["id"] for entry in left]},
        )
        return JSONResponse(content={"forced": forced, "approved": approved, "left": left})

    @router.patch("/admin/sources/{source_id}")
    async def enable_source(
        request: Request,
        source_id: str,
        payload: SourceEnableRequest,
        caller=Depends(principal),
    ) -> JSONResponse:
        require_admin(caller)
        await container.sources.set_enabled(source_id, payload.enabled)
        await audit_admin(
            request, caller, "admin.source.enable", source_id, "ok",
            detail={"enabled": payload.enabled},
        )
        source = await container.sources.get(source_id)
        allowed = container.settings.knowledge.allowed_licenses
        return JSONResponse(
            content={"source": _source_payload(source, allowed) if source else {"id": source_id}}
        )

    async def _retire(source: KnowledgeSource):
        """Retire a source's documents, then drop what the corpus's caches kept of them."""
        report = await retire_source_documents(
            container.knowledge, container.documents, source.id, owner_id=source.owner_id
        )
        if report.retired and container.cag is not None:
            await container.cag.invalidate(source.owner_id)
        return report

    @router.get("/admin/sources/{source_id}/documents")
    async def source_documents(source_id: str, caller=Depends(principal)) -> JSONResponse:
        """How many live documents a source has contributed: what the delete dialog asks about."""
        require_admin(caller)
        source = await container.sources.get(source_id)
        if source is None:
            raise NotFoundError(f"unknown source {source_id!r}")
        documents = await documents_of_source(
            container.documents, source.id, owner_id=source.owner_id
        )
        return JSONResponse(content={
            "source_id": source.id,
            "count": len(documents),
            "documents": [
                {"id": d.id.value, "title": d.title, "version": d.version} for d in documents[:20]
            ],
        })

    @router.delete("/admin/sources/{source_id}")
    async def delete_source(
        request: Request,
        source_id: str,
        documents: Literal["retire", "keep"] | None = Query(default=None),
        caller=Depends(principal),
    ) -> JSONResponse:
        """Remove a source; for a global one, say what happens to its documents (D3).

        A global source that has live documents is not deleted until the caller chooses:
        ``documents=retire`` removes them from the corpus first, ``documents=keep`` leaves them
        live and deletes only the registry row. Without a choice the answer is 409 with the count,
        so nothing is decided silently in either direction.
        """
        require_super_admin(caller)
        source = await container.sources.get(source_id)
        retirement = None
        if source is not None and source.owner_id is None:
            live = await documents_of_source(container.documents, source.id, owner_id=None)
            if live and documents is None:
                raise ConflictError(
                    "this source has live documents; choose documents=retire or documents=keep",
                    details={"source_id": source_id, "live_documents": len(live),
                             "choices": ["retire", "keep"]},
                )
            if live and documents == "retire":
                retirement = await _retire(source)
                if not retirement.complete:
                    # The row stays so the delete can be run again and finish the rest.
                    await audit_admin(
                        request, caller, "admin.source.delete", source_id, "partial",
                        detail=retirement.as_dict(),
                    )
                    raise KnowledgeError(
                        "some documents could not be retired; the source was not deleted",
                        details=retirement.as_dict(),
                    )
        removed = await container.sources.remove(source_id)
        await audit_admin(
            request, caller, "admin.source.delete", source_id, "ok" if removed else "missing",
            detail={"documents": documents, **(retirement.as_dict() if retirement else {})},
        )
        content: dict[str, Any] = {"deleted": bool(removed)}
        if retirement is not None:
            content["retirement"] = retirement.as_dict()
        return JSONResponse(content=content)

    @router.post("/admin/sources/{source_id}/takedown", dependencies=list(idempotent))
    async def takedown_source(
        request: Request,
        source_id: str,
        payload: SourceTakedownRequest,
        caller=Depends(principal),
    ) -> JSONResponse:
        """Withdraw a global source: stop fetching it and remove everything it contributed (D3).

        The source stays registered, marked ``restricted``, so the decision and its reason remain
        visible and a later licence edit cannot quietly bring it back. Order matters: the source
        is made unfetchable first, so a refresh running at the same moment cannot re-ingest what
        is being removed. Safe to run again after a partial result.
        """
        require_super_admin(caller)
        source = await container.sources.get(source_id)
        if source is None:
            raise NotFoundError(f"unknown source {source_id!r}")
        if source.owner_id is not None:
            raise ValidationError("takedown applies to global sources only")
        await container.sources.update_provenance(source_id, license_status=LicenseStatus.RESTRICTED)
        await container.sources.set_enabled(source_id, False)
        retirement = await _retire(source)
        await audit_admin(
            request, caller, "admin.source.takedown", source_id,
            "ok" if retirement.complete else "partial",
            detail={"reason": payload.reason, **retirement.as_dict()},
        )
        updated = await container.sources.get(source_id)
        allowed = container.settings.knowledge.allowed_licenses
        return JSONResponse(content={
            "source": _source_payload(updated, allowed) if updated else {"id": source_id},
            "retirement": retirement.as_dict(),
        })

    @router.put("/admin/sources/{source_id}/topics", response_model=SourceReply)
    async def set_source_topics(
        request: Request, source_id: str, payload: SourceTopicsRequest, caller=Depends(principal),
    ) -> dict[str, Any]:
        """Choose what a Wikipedia source reads. Takes effect at the next refresh; articles already
        stored stay."""
        require_super_admin(caller)
        source = await container.sources.get(source_id)
        if source is None:
            raise NotFoundError(f"unknown source {source_id!r}")
        if source.owner_id is not None or not reads_topics(source):
            raise ValidationError("only a Wikipedia source with no article, category or search reads topics")
        topics = list(dict.fromkeys(" ".join(t.split()) for t in payload.topics if t.strip()))
        if any(len(t) > MAX_TOPIC_CHARS or "\x00" in t for t in topics):
            raise ValidationError(f"a topic is at most {MAX_TOPIC_CHARS} characters")
        await container.sources.update_metadata(source_id, {"topics": topics})
        await audit_admin(request, caller, "admin.source.topics", source_id, "ok", detail={"topics": topics})
        updated = await container.sources.get(source_id)
        return {"source": _source_payload(updated, container.settings.knowledge.allowed_licenses)}

    # -- adult articles held back (knowledge/content_policy.py, 2026-12-24) ----------------

    async def _all_sources() -> list[KnowledgeSource]:
        listing = getattr(container.sources, "list_all", None)
        return list(await (listing() if listing else container.sources.list_enabled()))

    @router.get("/admin/knowledge/held-back", response_model=HeldBackReply)
    async def held_back(caller=Depends(principal)) -> dict[str, Any]:
        """The public library's adult articles: stored ones, hidden from every search, and ones the
        last refresh did not store. ``allowed`` lists those a Super Admin let through."""
        require_admin(caller)
        sources = {s.id: s for s in await _all_sources() if s.owner_id is None}
        allow = {str(d) for s in sources.values() for d in (s.metadata or {}).get(ALLOWED_KEY) or ()}
        articles: dict[str, dict[str, Any]] = {}
        async for document in active_documents(container.documents, owner_id=None):
            if document.id.value in allow or is_adult_content(document.title, document.content):
                source_id = str(document.metadata.get("source_id") or "")
                articles[document.id.value] = {
                    "document_id": document.id.value, "title": document.title,
                    "uri": document.source_uri, "source_id": source_id, "stored": True,
                    "can_allow": source_id in sources,
                }
        for source in sources.values():
            for entry in (source.metadata or {}).get(HELD_KEY) or ():
                if isinstance(entry, dict) and entry.get("id"):
                    articles.setdefault(str(entry["id"]), {
                        "document_id": str(entry["id"]), "title": str(entry.get("title") or ""),
                        "uri": entry.get("uri"), "source_id": source.id, "stored": False, "can_allow": True,
                    })
        rows = sorted(articles.values(), key=lambda a: (a["source_id"], a["title"]))
        return {
            "articles": [a for a in rows if a["document_id"] not in allow],
            "allowed": [a for a in rows if a["document_id"] in allow],
        }

    @router.post("/admin/knowledge/held-back/allow", dependencies=list(idempotent), response_model=HeldArticleAllowReply)
    async def allow_held_article(
        request: Request, payload: HeldArticleAllowRequest, caller=Depends(principal),
    ) -> dict[str, Any]:
        """Let one held article into search (every worker follows within a minute), or hold it again.
        One the refresh did not store is stored by its next run."""
        require_super_admin(caller)
        source = await container.sources.get(payload.source_id)
        if source is None or source.owner_id is not None:
            raise NotFoundError(f"unknown library source {payload.source_id!r}")
        allowed = [str(d) for d in (source.metadata or {}).get(ALLOWED_KEY) or () if str(d) != payload.document_id]
        if payload.allowed:
            allowed.append(payload.document_id)
        await container.sources.update_metadata(source.id, {ALLOWED_KEY: allowed})
        await audit_admin(
            request, caller, "admin.library.allow" if payload.allowed else "admin.library.hold",
            payload.document_id, "ok", detail={"source_id": source.id},
        )
        return {"document_id": payload.document_id, "allowed": payload.allowed}

    @router.post("/admin/knowledge/held-back/remove", dependencies=list(idempotent), response_model=HeldArticleRemoveReply)
    async def remove_held_article(
        request: Request, payload: HeldArticleRemoveRequest, caller=Depends(principal),
    ) -> dict[str, Any]:
        """Delete one held article from the library. Only a held one: this is not a way to delete
        any document by id."""
        require_super_admin(caller)
        document = await container.documents.get(DocumentId(payload.document_id))
        if document is None or document.owner_id is not None:
            raise NotFoundError("that article is not in the public library")
        if not is_adult_content(document.title, document.content):
            raise ValidationError("that article is not held back")
        chunks = await container.knowledge.delete_document(document.id, owner_id=None)
        if container.cag is not None:
            await container.cag.invalidate(None)
        await audit_admin(
            request, caller, "admin.library.remove", document.id.value, "ok",
            detail={"title": document.title, "chunks_removed": chunks},
        )
        return {"document_id": document.id.value, "removed": True}

    @router.post("/admin/knowledge/documents/{document_id}/cag-pin")
    async def admin_pin_cag(
        request: Request, document_id: str, caller=Depends(principal)
    ) -> JSONResponse:
        """Pin a global INTERNAL/VERIFIED document into every user's CAG handbook."""
        require_admin(caller)
        if container.cag is None:
            raise FeatureDisabledError("CAG is disabled on this install", feature="cag")
        from ..domain.identifiers import DocumentId

        document = await container.cag.set_pin(
            DocumentId(document_id), owner_id=None, pinned=True
        )
        await audit_admin(
            request, caller, "admin.cag.pin", document_id, "ok",
            detail={"version": document.version},
        )
        return JSONResponse(
            content={
                "document_id": document.id.value,
                "version": document.version,
                "cag_pinned": document.cag_pinned,
            }
        )

    @router.delete("/admin/knowledge/documents/{document_id}/cag-pin")
    async def admin_unpin_cag(
        request: Request, document_id: str, caller=Depends(principal)
    ) -> JSONResponse:
        require_admin(caller)
        if container.cag is None:
            raise FeatureDisabledError("CAG is disabled on this install", feature="cag")
        from ..domain.identifiers import DocumentId

        document = await container.cag.set_pin(
            DocumentId(document_id), owner_id=None, pinned=False
        )
        await audit_admin(request, caller, "admin.cag.unpin", document_id, "ok")
        return JSONResponse(
            content={
                "document_id": document.id.value,
                "version": document.version,
                "cag_pinned": document.cag_pinned,
            }
        )

    @router.get("/admin/indexes")
    async def list_indexes(caller=Depends(principal)) -> JSONResponse:
        require_admin(caller)
        active = await container.index_manager.active_identity()
        names_fn = getattr(container.vectors, "index_names", None)
        names = list(names_fn()) if names_fn else []
        if active and active.physical_name not in names:
            names.append(active.physical_name)
        return JSONResponse(
            content={
                "active": active.physical_name if active else None,
                "indexes": [
                    {"physical_name": name, "active": active is not None and name == active.physical_name}
                    for name in names
                ],
            }
        )

    @router.post("/admin/index/rollback")
    async def rollback_index(
        request: Request, payload: IndexRollbackRequest, caller=Depends(principal)
    ) -> JSONResponse:
        require_admin(caller)
        current = container.index_manager.identity_for_current_embedder()
        target = _parse_index_name(payload.physical_name, current)
        restored = await container.index_manager.rollback(target)
        await audit_admin(request, caller, "admin.index.rollback", restored.physical_name, "ok")
        return JSONResponse(content={"index": restored.physical_name, "rolled_back": True})

    refresh_runs = RefreshRunTracker(container.cache_backend)
    #: Strong references to in-flight refresh tasks: the event loop keeps only a weak one, so a
    #: task nobody holds can be collected before it finishes.
    background_refreshes: set[asyncio.Task] = set()

    async def _execute_refresh(run) -> None:
        try:
            report = await container.refresh_pipeline.run(dry_run=run.dry_run)
        except Exception as exc:
            logger.warning("triggered knowledge refresh failed", extra={"error": type(exc).__name__})
            await refresh_runs.finish(run, error=type(exc).__name__)
            return
        if not run.dry_run and container.cag is not None:
            # A real run can supersede a pinned global document; drop the prefix built from it.
            try:
                await container.cag.invalidate(None)
            except Exception:
                logger.warning("CAG invalidation after a refresh failed")
        await refresh_runs.finish(run, report=report.as_dict())

    @router.post("/admin/refresh", status_code=202)
    async def trigger_refresh(
        request: Request, payload: RefreshTriggerRequest, caller=Depends(principal)
    ) -> JSONResponse:
        """Start the knowledge refresh now, in the background, and return at once.

        The same pipeline the nightly job runs (ADR-008): fetch each enabled source, gate it,
        apply it, and rebuild the index only when it is stale. Needed on a deployment with no
        Celery worker, where nothing else would ever run it. A dry run (the default) needs Admin
        and writes nothing; a real run changes the live corpus and needs Super Admin. Only one
        run exists at a time: a second request while one is running is a 409 that names it.
        Poll ``GET /admin/refresh/latest`` for the outcome.
        """
        if payload.dry_run:
            require_admin(caller)
        else:
            require_super_admin(caller)
        actor = caller.email or caller.user_id.value
        run = await refresh_runs.start(dry_run=payload.dry_run, triggered_by=actor)
        if run is None:
            current = await refresh_runs.latest()
            raise ConflictError(
                "a knowledge refresh is already running",
                details={"run": current.as_dict() if current else None},
            )
        await audit_admin(
            request, caller, "admin.refresh.trigger", "knowledge", "started",
            detail={"run_id": run.run_id, "dry_run": run.dry_run},
        )
        task = asyncio.create_task(_execute_refresh(run))
        background_refreshes.add(task)
        task.add_done_callback(background_refreshes.discard)
        return JSONResponse(status_code=202, content={"run": run.as_dict()})

    @router.get("/admin/refresh/latest")
    async def latest_refresh(caller=Depends(principal)) -> JSONResponse:
        """The latest triggered run (shared across workers) and its report.

        ``report`` is that run's report when there is one, else this worker's last scheduled one,
        so the response keeps the shape it had before runs could be triggered.
        """
        require_admin(caller)
        run = await refresh_runs.latest()
        local = getattr(container.refresh_pipeline, "last_report", None)
        report = run.report if run is not None and run.report is not None else (
            local.as_dict() if local else None
        )
        return JSONResponse(content={
            "report": report,
            "run": run.as_dict() if run is not None else None,
        })

    @router.get("/admin/scorecard")
    async def scorecard(
        caller=Depends(principal), hours: int = Query(default=24, ge=1, le=24 * 30),
    ) -> JSONResponse:
        """Phase G1: the roadmap's own scorecard, live -- real turns from
        `container.telemetry_sink` over the trailing window, plus whatever eval suites have a
        recorded baseline (`evaluation/suites/*_baseline.json`, `RegressionGate.save_baseline`'s
        own format). Retrieval quality numbers are only as fresh as the last time someone ran
        that suite and saved its baseline; this endpoint reads what is on disk, it does not
        re-run the suite itself -- that stays a deliberate, explicit CI/operator action.
        """
        require_admin(caller)
        import json
        from datetime import datetime, timedelta, timezone
        from pathlib import Path

        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        turns = await container.telemetry_sink.recent_summary(since=since)

        suites_dir = Path(__file__).resolve().parents[2] / "evaluation" / "suites"
        retrieval: dict[str, Any] = {}
        if suites_dir.is_dir():
            for baseline_path in sorted(suites_dir.glob("*_baseline.json")):
                try:
                    payload = json.loads(baseline_path.read_text())
                except (OSError, ValueError):
                    continue
                suite = payload.get("suite", baseline_path.stem)
                retrieval[suite] = payload.get("metrics", {})

        return JSONResponse(
            content={
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "window_hours": hours,
                "turns": turns,
                "retrieval": retrieval,
            }
        )

    @router.get("/admin/model-monitor")
    async def model_monitor_report(caller=Depends(principal)) -> JSONResponse:
        """The last production-inference monitoring pass (ADR-052): per-model metrics against their pinned
        baselines, and which ones drifted. Empty until the job (``AURA_MODEL_MONITOR_ENABLED``) has run."""
        require_admin(caller)
        from ..learning.model_monitor import last_report

        report = await last_report(container.cache_backend)
        return JSONResponse(content={
            "enabled": container.settings.learning.model_monitor_enabled, "report": report})

    @router.post("/admin/model-monitor/rebaseline")
    async def model_monitor_rebaseline(
        caller=Depends(principal), model: str | None = Query(default=None, max_length=80),
    ) -> JSONResponse:
        """Pin each monitored series' latest observation as its new baseline -- the deliberate step after an
        intended model change. Audited."""
        require_admin(caller)
        from ..learning.model_monitor import rebaseline
        from ..ports.runtime import AuditEvent

        result = await rebaseline(container.cache_backend, model=model)
        try:
            await container.audit.record(AuditEvent(
                action="model_monitor.rebaseline", actor=caller.email or caller.user_id.value,
                actor_role=caller.role, resource=f"model:{model or '*'}", outcome="ok",
                detail={"series": len(result["rebaselined"])}))
        except Exception:
            logger.warning("model monitor rebaseline audit write failed", exc_info=False)
        return JSONResponse(content=result)

    @router.get("/admin/approvals")
    async def list_approvals(
        caller=Depends(principal),
        status: str | None = Query(default=None),
        kind: str | None = Query(default=None),
    ) -> JSONResponse:
        require_admin(caller)
        from ..learning.approval import ApprovalKind, ApprovalStatus

        status_enum = ApprovalStatus(status) if status else None
        kind_enum = ApprovalKind(kind) if kind else None
        rows = await container.approvals._store.list(status=status_enum, kind=kind_enum)
        return JSONResponse(content={"approvals": [row.as_dict() for row in rows]})

    @router.post("/admin/approvals/{approval_id}/decide", dependencies=list(idempotent))
    async def decide_approval(
        request: Request,
        approval_id: str,
        payload: ApprovalDecideRequest,
        caller=Depends(principal),
    ) -> JSONResponse:
        require_admin(caller)
        # Track AP's gates are a Super Admin's decision by design (ADR-021 section 5, ADR-024
        # section 3; ``learning/approval.py``). Activate and deploy already require SuperAdmin;
        # without this an Admin could still be the person who approved or rejected them (audit
        # INT-006). Rejecting is a decision too, so both directions are refused.
        existing = await container.approvals.get(approval_id)
        if existing is not None and existing.kind in _SUPER_ADMIN_APPROVAL_KINDS:
            require_super_admin(caller)
        decided = await container.approvals.decide(
            approval_id,
            approved=payload.approved,
            by=caller.email or caller.user_id.value,
            note=payload.note,
        )
        await audit_admin(
            request, caller, "admin.approval.decide", approval_id,
            "approved" if payload.approved else "rejected",
        )
        return JSONResponse(content={"approval": decided.as_dict()})

    @router.get("/admin/models")
    async def list_models(caller=Depends(principal)) -> JSONResponse:
        require_admin(caller)
        versions = await container.models.list_versions()
        return JSONResponse(content={"models": [version.as_dict() for version in versions]})

    @router.post("/admin/models/{model_id}/transition")
    async def transition_model(
        request: Request,
        model_id: str,
        payload: ModelTransitionRequest,
        caller=Depends(principal),
        version: str = Query(min_length=1),
    ) -> JSONResponse:
        require_admin(caller)
        # ``force`` skips the stage graph (e.g. straight to production without a canary). The
        # approval gate on production still holds, but skipping the staged rollout is a decision
        # with the same weight as the Super Admin-only gates above, so an Admin may not make it.
        if payload.force:
            require_super_admin(caller)
        promoted = await container.models.transition(
            model_id,
            version,
            to=ModelStage(payload.to),
            approval_id=payload.approval_id,
            canary_percent=payload.canary_percent,
            actor=caller.email or caller.user_id.value,
            force=payload.force,
        )
        await audit_admin(request, caller, "admin.model.transition", promoted.key, "ok")
        return JSONResponse(content={"model": promoted.as_dict()})

    @router.post("/admin/models/{model_id}/rollback")
    async def rollback_model(
        request: Request,
        model_id: str,
        payload: ModelRollbackRequest,
        caller=Depends(principal),
    ) -> JSONResponse:
        require_admin(caller)
        restored = await container.models.rollback(
            model_id,
            to_version=payload.to_version,
            actor=caller.email or caller.user_id.value,
        )
        await audit_admin(request, caller, "admin.model.rollback", restored.key, "ok")
        return JSONResponse(content={"model": restored.as_dict()})

    @router.get("/admin/learning/recommendation")
    async def learning_recommendation(caller=Depends(principal)) -> JSONResponse:
        require_admin(caller)
        recommendation, stored = await container.finetune.recommend(persist=True)
        payload = recommendation.as_dict()
        if stored is not None:
            payload["dataset"] = stored.as_dict()
        return JSONResponse(content={"recommendation": payload})

    @router.post("/admin/learning/request-approval", dependencies=list(idempotent))
    async def learning_request_approval(
        request: Request,
        payload: LearningApprovalRequest,
        caller=Depends(principal),
    ) -> JSONResponse:
        require_admin(caller)
        approval, recommendation = await container.finetune.request_approval(
            base_model=payload.base_model or None,
        )
        await audit_admin(
            request, caller, "admin.learning.request_approval", approval.id, "ok",
            detail={"digest": approval.artefact_digest},
        )
        return JSONResponse(
            content={
                "approval": approval.as_dict(),
                "recommendation": recommendation.as_dict(),
            }
        )

    @router.get("/admin/learning/datasets/{digest}")
    async def learning_export_dataset(
        digest: str,
        caller=Depends(principal),
        format: str = Query(default="chatml"),
    ) -> JSONResponse:
        require_admin(caller)
        text = await container.datasets.export(digest, fmt=format)
        return JSONResponse(
            content={"digest": digest, "format": format, "jsonl": text}
        )

    @router.post("/admin/learning/jobs", dependencies=list(idempotent))
    async def launch_finetune_job(
        request: Request,
        payload: FineTuneJobRequest,
        caller=Depends(principal),
    ) -> JSONResponse:
        require_super_admin(caller)
        job = await container.finetune_jobs.enqueue(
            approval_id=payload.approval_id,
            base_model=payload.base_model,
        )
        await audit_admin(
            request, caller, "admin.learning.job_enqueue", job.id, "ok",
            detail={"approval": payload.approval_id, "digest": job.dataset_digest},
        )
        if payload.run_inline:
            # Runs on the gateway's own trainer, which is always `scripted` in both compose
            # files: the job ends NOT_TRAINED with the reason in `error` and registers no model.
            # Real LoRA needs run_inline=false: the job stays QUEUED until worker-training
            # (compose profile `training`, the `training` Celery queue) runs
            # tasks.finetune_job_task / drain_finetune_queue_task against it.
            job = await container.finetune_jobs.run(job.id)
        else:
            logger.info(
                "fine-tune job queued for the training worker",
                extra={"job": job.id},
            )
        return JSONResponse(content={"job": job.as_dict()})

    @router.get("/admin/learning/jobs")
    async def list_finetune_jobs(caller=Depends(principal)) -> JSONResponse:
        require_admin(caller)
        rows = await container.finetune_jobs.list()
        return JSONResponse(content={"jobs": [j.as_dict() for j in rows]})

    @router.get("/admin/learning/jobs/{job_id}")
    async def get_finetune_job(job_id: str, caller=Depends(principal)) -> JSONResponse:
        require_admin(caller)
        job = await container.finetune_jobs.get(job_id)
        return JSONResponse(content={"job": job.as_dict()})

    @router.post("/admin/models/import", dependencies=list(idempotent))
    async def import_model_artefact(
        request: Request,
        payload: ModelImportRequest,
        caller=Depends(principal),
    ) -> JSONResponse:
        """Register a locally available Ollama/GGUF tag as CANDIDATE without training.

        Escape hatch for CPU VPS: train on a GPU box, import the tag here, then
        promote through the same approval gates.
        """
        require_super_admin(caller)
        await container.approvals.require(
            payload.approval_id, expected_digest=payload.dataset_digest
        )
        from ..mlops.model_registry import ModelStage, ModelVersion

        version = ModelVersion(
            model_id=payload.model_id,
            version=payload.version,
            provider_kind=payload.provider_kind,
            base_model=payload.base_model,
            stage=ModelStage.CANDIDATE,
            artefact_uri=payload.artefact_uri,
            dataset_digest=payload.dataset_digest,
            approval_id=payload.approval_id,
            notes=payload.notes or "imported artefact",
        )
        registered = await container.models.register(version)
        await audit_admin(
            request, caller, "admin.model.import", registered.key, "ok",
            detail={"artefact": payload.artefact_uri, "digest": payload.dataset_digest},
        )
        return JSONResponse(content={"model": registered.as_dict()})

    @router.post("/admin/models/{model_id}/request-promotion", dependencies=list(idempotent))
    async def request_model_promotion(
        request: Request,
        model_id: str,
        payload: PromotionApprovalRequest,
        caller=Depends(principal),
        version: str = Query(min_length=1),
    ) -> JSONResponse:
        """Create a MODEL_PROMOTION approval bound to model_id@version."""
        require_admin(caller)
        from ..learning.approval import ApprovalKind

        current = await container.models.get(model_id, version)
        summary = payload.summary or f"Promote {current.key} to production"
        approval = await container.approvals.request(
            kind=ApprovalKind.MODEL_PROMOTION,
            summary=summary,
            artefact_digest=current.key,
            payload={
                "model_id": model_id,
                "version": version,
                "artefact_uri": current.artefact_uri,
                "dataset_digest": current.dataset_digest,
                "metrics": dict(current.metrics),
            },
            requested_by=caller.email or caller.user_id.value,
        )
        await audit_admin(
            request, caller, "admin.model.request_promotion", current.key, "ok",
            detail={"approval": approval.id},
        )
        return JSONResponse(content={"approval": approval.as_dict(), "model": current.as_dict()})

    @router.get("/admin/local-models")
    async def list_local_models(caller=Depends(principal)) -> JSONResponse:
        require_admin(caller)
        provider = _ollama(container)
        if provider is None:
            return JSONResponse(content={"models": [], "available": False})
        models = await provider.list_models()
        return JSONResponse(
            content={
                "available": True,
                "models": [
                    {
                        "name": m.name,
                        "size_bytes": m.size_bytes,
                        "parameter_size": m.parameter_size,
                        "quantization": m.quantization,
                        "family": m.family,
                        "loaded": m.loaded,
                    }
                    for m in models
                ],
            }
        )

    @router.post("/admin/local-models/pull")
    async def pull_local_model(
        request: Request, payload: LocalModelPullRequest, caller=Depends(principal),
        background: bool = Query(default=False),
    ) -> JSONResponse:
        """Pull a model onto the local Ollama host. A pull can take many minutes: with
        ``?background=true`` the answer is ``202`` and an operation to poll at
        ``GET /admin/operations/{id}`` (audit A6), instead of a request a proxy cuts off."""
        require_super_admin(caller)
        provider = _ollama(container)
        if provider is None:
            raise FeatureDisabledError("no local Ollama provider is configured", feature="local_models")

        async def pull() -> dict[str, Any]:
            last: dict[str, Any] = {}
            async for event in provider.pull_model(payload.name):
                last = dict(event)
            await audit_admin(request, caller, "admin.local_model.pull", payload.name, "ok")
            return {"pulled": payload.name, "progress": last}

        if not background:
            return JSONResponse(content=await pull())
        operation = await operations_for(container).start(
            "local_model_pull", target=payload.name,
            started_by=caller.email or caller.user_id.value, work=pull,
        )
        if operation is None:
            raise ConflictError("a model pull is already running", details={"kind": "local_model_pull"})
        return JSONResponse(status_code=202, content={"operation": operation.as_dict()})

    @router.get("/admin/operations/{operation_id}")
    async def get_admin_operation(operation_id: str, caller=Depends(principal)) -> JSONResponse:
        """A background admin operation (audit A6): ``running``, ``succeeded`` with ``result``,
        or ``failed`` with ``error``. Readable from any worker."""
        require_admin(caller)
        operation = await operations_for(container).get(operation_id)
        if operation is None:
            raise NotFoundError("no such operation", details={"operation_id": operation_id})
        return JSONResponse(content={"operation": operation.as_dict()})

    # ``:path`` so a namespaced Ollama tag (``library/llama3:8b``, ``user/model``) reaches the
    # handler: the gateway sees the path already percent-decoded, so ``%2F`` is a real '/'
    # by the time routing runs (audit INT-031).
    @router.delete("/admin/local-models/{name:path}")
    async def delete_local_model(
        request: Request, name: str, caller=Depends(principal)
    ) -> JSONResponse:
        require_super_admin(caller)
        provider = _ollama(container)
        if provider is None:
            raise FeatureDisabledError("no local Ollama provider is configured", feature="local_models")
        deleted = await provider.delete_model(name)
        await audit_admin(request, caller, "admin.local_model.delete", name, "ok")
        return JSONResponse(content={"deleted": bool(deleted)})

