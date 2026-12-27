"""Models a person can use, and their standing preferences for how chats are answered.

    GET    /models                  what this deployment can serve, with each model's capabilities
    GET    /models/{model_id}       one of them
    GET    /me/model-settings       the caller's preferences, and what applies when they name nothing
    PUT    /me/model-settings       replace them (a field left out means "no preference")
    DELETE /me/model-settings       forget them

**A person chooses a routing policy, and may pin a named model for one chat.** Which model may see a
piece of content is decided by its data classification (ADR-030): a hosted provider receives only
``internal`` content however it is ranked, and self-hosting is a tested invariant. A routing policy
(``local_first``, ``cheapest``, ``fastest``, ``quality_first``, ``balanced``) and ``require_local``
steer the router *inside* those limits. A chat request may also name one model (``model``, an ``id``
from this catalog): then no other model answers and nothing fails over. If that model's ceiling is
below the content's classification the turn is refused (409 ``model_override_required``) unless the
operator allows the person to confirm (``user_model_override`` below, ``AURA_ALLOW_USER_MODEL_OVERRIDE``,
off by default) and they send ``confirm_model_override``; a model that may train on prompts is never
overridden. ``GET /models`` tells the person what each model can do and who runs it
(``privacy.third_party``, ``max_data_classification``), so the choice is an informed one.

**Only models on offer are listed, and only those are accepted** (``llm/choices.py``): one that costs more
than the price line a SuperAdmin set, or that was hidden by hand, is in neither. ``GET /models/{id}`` is a
404 for it, and a chat that names it (one kept since before the change, say) is refused with
``model_unavailable`` / ``not_offered``. Each entry says how to show it (``name``, ``maker``,
``hosted_by``, ``good_for``, ``pace``), whether a chat that uses the person's documents or memories may
go to it (``reads_documents``), whether it can be picked for coding work (``coding``), and when it is
only out of requests or budget, until when (``limit``).

**Preferences are defaults.** A chat request that names ``routing_policy``, ``require_local``,
``temperature`` or ``max_output_tokens`` wins over them; a field left unset there falls back to the
stored preference, then to the server default. ``require_local: true`` is refused while no local
model is configured, so a preference can never make every chat fail.

**What the catalog leaves out:** endpoints, keys, costs, capacity and pool settings (administrators'
``/admin/status`` and ``/admin/model-choices``), and that a costlier model exists. ``state`` and ``available`` are this worker's circuit view, like that route's.

No ``from __future__ import annotations``: the request model below is resolved by FastAPI by name.
"""

from datetime import datetime, timezone
from typing import Any, Callable

from ..domain.errors import ModelNotOfferedError, NotFoundError, ValidationError
from ..domain.model_settings import (
    MAX_OUTPUT_TOKENS, MAX_TEMPERATURE, MIN_OUTPUT_TOKENS, MIN_TEMPERATURE, ROUTING_POLICIES, SERVER_DEFAULTS,
    ModelSettings,
)

__all__ = ["offered_models", "register_model_ops", "require_offered"]


async def require_offered(router: Any, model_id: str) -> None:
    """Refuse a chat that names a model which is not on offer, before anything is spent on it."""
    if router.get(model_id) is not None:
        if router.choices is None:
            return
        await router.choices.refresh()
        if router.choices.refusal(model_id) is None:
            return
    raise ModelNotOfferedError(
        "the model this chat asks for is not on offer", details={"provider": model_id, "reason": "not_offered"}
    )


def _pace(entry: dict[str, Any]) -> str:
    """One word for how a model works, from what its slot declares: the strong ones are worth waiting for."""
    if entry["quality_tier"] >= 3:
        return "strong"
    return "fast" if entry["speed_tier"] >= 3 else "balanced"


async def offered_models(container: Any) -> list[dict[str, Any]]:
    """The catalog a person sees: the models on offer, and how to show each."""
    router = container.router
    await router.refresh_limits()
    choices = router.choices
    declared = {p.name: p for p in container.settings.llm.providers}
    out: list[dict[str, Any]] = []
    for entry in router.catalog():
        name = entry["id"]
        if choices is not None and choices.refusal(name) is not None:
            continue
        config = declared.get(name)
        limit = router.pick_limit(name)
        out.append({
            **entry,
            "name": getattr(config, "label", "") or entry["model"],
            "maker": getattr(config, "maker", "") or None,
            "hosted_by": getattr(config, "hosted_by", "") or None,
            "good_for": list(getattr(config, "good_for", ())),
            "pace": _pace(entry),
            "reads_documents": choices.reads_private_chat(name) if choices is not None else (
                entry["privacy"]["max_data_classification"] == "sensitive"
            ),
            "coding": choices.writes_code(name) if choices is not None else entry["supports"]["tools"],
            "limit": {"retry_at": limit["retry_at"]} if limit is not None else None,
        })
    return out


def register_model_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
) -> None:
    # Imported here, not at module scope: vendor SDKs are reached lazily (ADR-001, enforced by
    # tests/architecture/test_dependency_rules.py).
    from pydantic import BaseModel, Field

    class ModelSettingsRequest(BaseModel):
        routing_policy: str | None = Field(default=None, description="One of the five routing policies, or null.")
        require_local: bool | None = None
        temperature: float | None = Field(default=None, ge=MIN_TEMPERATURE, le=MAX_TEMPERATURE)
        max_output_tokens: int | None = Field(default=None, ge=MIN_OUTPUT_TOKENS, le=MAX_OUTPUT_TOKENS)

    def store() -> Any:
        found = getattr(container, "model_settings", None)
        if found is None:
            raise NotFoundError("model settings are not stored on this deployment")
        return found

    def person(caller: Any) -> Any:
        if caller.is_service:
            raise NotFoundError("a service key has no model settings")
        return caller.user_id

    def effective(settings: ModelSettings) -> dict[str, Any]:
        return {
            key: (getattr(settings, key) if getattr(settings, key) is not None else default)
            for key, default in SERVER_DEFAULTS.items()
        }

    @router.get("/models")
    async def list_models(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content={
            "models": await offered_models(container),
            "routing_policies": list(ROUTING_POLICIES),
            # Whether a person may confirm sending content above a pinned model's data ceiling
            # (AURA_ALLOW_USER_MODEL_OVERRIDE). Off: pinning a model for content above its ceiling is refused.
            "user_model_override": bool(getattr(container.router, "allows_classification_override", False)),
            "state_scope": "worker",
        })

    @router.get("/models/{model_id}")
    async def get_model(request: Request, model_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        for entry in await offered_models(container):
            if entry["id"] == model_id:
                return JSONResponse(content=entry)
        raise NotFoundError("model not found", details={"model_id": model_id})

    @router.get("/me/model-settings")
    async def get_settings(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = person(caller)
        stored = await store().get(owner) or ModelSettings()
        return JSONResponse(content={
            "settings": stored.as_dict(),
            "effective": effective(stored),
            "defaults": dict(SERVER_DEFAULTS),
            "routing_policies": list(ROUTING_POLICIES),
        })

    @router.put("/me/model-settings", dependencies=idempotent)
    async def put_settings(
        request: Request, payload: ModelSettingsRequest, caller: Any = Depends(principal)
    ) -> Any:
        """Replace the caller's preferences. Fields left out are cleared, not kept."""
        await enforce_rate_limit(request, caller, "read")
        owner = person(caller)
        wanted = ModelSettings(
            routing_policy=payload.routing_policy, require_local=payload.require_local,
            temperature=payload.temperature, max_output_tokens=payload.max_output_tokens,
        )
        if wanted.require_local and not any(m["local"] for m in container.router.catalog()):
            raise ValidationError(
                "require_local needs a local model, and none is configured on this deployment",
                details={"field": "require_local"},
            )
        now = container.clock.now() if getattr(container, "clock", None) else datetime.now(timezone.utc)
        stored = await store().put(owner, wanted, at=now)
        return JSONResponse(content={"settings": stored.as_dict(), "effective": effective(stored)})

    @router.delete("/me/model-settings", dependencies=idempotent)
    async def delete_settings(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        removed = await store().delete(person(caller))
        return JSONResponse(content={"deleted": removed, "effective": effective(ModelSettings())})
