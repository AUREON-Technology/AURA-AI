"""Which models people may choose by name, for the console (2026-12-24).

    GET /api/v3/admin/model-choices    SuperAdmin: the price line, every model with its price and why it is
                                       or is not on offer, and what picks have used today
    PUT /api/v3/admin/model-choices    SuperAdmin: change the line or the hidden models. Audited.

The rule is ``llm/choices.py``. Prices are shown here and nowhere else: ``GET /models`` never carries one.
"""

# No `from __future__ import annotations`: the request model is defined inside the register
# function, and FastAPI must resolve its annotation at decoration time (as in v3.py).
from typing import Any, Callable, Optional

from ..domain.errors import NotFoundError, ValidationError
from ..llm.choices import MAX_LINE_USD_PER_M, usd_per_million

__all__ = ["register_model_choice_ops"]


def register_model_choice_ops(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable,
    idempotent: list, Depends: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    class ChoiceModelRow(BaseModel):
        id: str
        name: str
        model: str
        maker: Optional[str]
        hosted_by: Optional[str]
        #: USD per million tokens; null when no price is declared (AURA's own models).
        input_usd_per_m: Optional[float]
        output_usd_per_m: Optional[float]
        offered: bool
        #: Why it is not on offer: ``hidden``, ``above_price_line``, ``no_price``, ``no_daily_cap``,
        #: ``price_problem``, ``backup_only`` or ``not_a_chat_model``. Null when it is.
        reason: Optional[str]
        hidden: bool
        reads_documents: bool
        coding: bool
        #: The provider whose daily cap it counts towards (its own id when it has its own).
        account: str
        #: It serves only people who pick it; false for one AURA also uses by itself.
        pick_only: bool

    class ChoiceProblem(BaseModel):
        id: str
        problem: str

    class PickSpend(BaseModel):
        account: str
        daily_cap_usd: float
        spent_today_usd: float
        #: The part of the cap picks may use, and have used; null when picks have no limit of their own.
        picks_cap_usd: Optional[float]
        picks_spent_today_usd: Optional[float]

    class ModelChoicesView(BaseModel):
        #: The prices in force.
        max_input_usd_per_m: float
        max_output_usd_per_m: float
        #: ``console`` or ``environment`` (``AURA_PICKER_MAX_*_USD_PER_M``), for each.
        max_input_source: str
        max_output_source: str
        default_input_usd_per_m: float
        default_output_usd_per_m: float
        models: list[ChoiceModelRow]
        #: Models of ``AURA_PICKER_MODELS`` that could not be set up.
        problems: list[ChoiceProblem]
        spend: list[PickSpend]
        spend_resets_at: str
        updated_at: Optional[str]
        updated_by: Optional[str]
        #: How long another gateway worker may keep following the line it read before a change.
        cache_seconds: int

    class ModelChoicesRequest(BaseModel):
        """Only the fields sent change. A price of null goes back to the deployment's own setting."""

        model_config = ConfigDict(extra="forbid")

        max_input_usd_per_m: Optional[float] = Field(default=None, ge=0, le=MAX_LINE_USD_PER_M)
        max_output_usd_per_m: Optional[float] = Field(default=None, ge=0, le=MAX_LINE_USD_PER_M)
        #: Every model hidden by hand (the whole list, by id).
        hidden: Optional[list[str]] = Field(default=None, max_length=100)

    def choices() -> Any:
        found = getattr(container.router, "choices", None)
        if found is None:
            raise NotFoundError("this deployment has no model picker")
        return found

    def row(entry: dict, config: Any, rule: Any) -> dict:
        name = entry["id"]
        caps = container.router.get(name).capabilities
        prices = (caps.cost_per_1k_input_usd, caps.cost_per_1k_output_usd)
        priced = max(prices) > 0
        reason = rule.refusal(name)
        return {
            "id": name,
            "name": getattr(config, "label", "") or entry["model"],
            "model": entry["model"],
            "maker": getattr(config, "maker", "") or None,
            "hosted_by": getattr(config, "hosted_by", "") or None,
            "input_usd_per_m": usd_per_million(prices[0]) if priced else None,
            "output_usd_per_m": usd_per_million(prices[1]) if priced else None,
            "offered": reason is None,
            "reason": reason,
            "hidden": name in rule.policy.hidden,
            "reads_documents": rule.reads_private_chat(name),
            "coding": rule.writes_code(name),
            "account": getattr(config, "like", "") or name,
            "pick_only": caps.pick_only,
        }

    async def view() -> dict:
        rule = choices()
        await container.router.refresh_limits()
        settings = container.settings.llm
        declared = {p.name: p for p in settings.providers}
        policy, line = rule.policy, rule.line
        spend = container.router.spend.snapshot()
        return {
            "max_input_usd_per_m": line[0],
            "max_output_usd_per_m": line[1],
            "max_input_source": "environment" if policy.max_input_usd_per_m is None else "console",
            "max_output_source": "environment" if policy.max_output_usd_per_m is None else "console",
            "default_input_usd_per_m": settings.picker_max_input_usd_per_m,
            "default_output_usd_per_m": settings.picker_max_output_usd_per_m,
            "models": [row(e, declared.get(e["id"]), rule) for e in container.router.catalog()],
            "problems": [{"id": name, "problem": problem} for name, problem in settings.picker_problems],
            "spend": [
                {
                    "account": account, "daily_cap_usd": day["daily_cap_usd"],
                    "spent_today_usd": day["spent_today_usd"], "picks_cap_usd": day.get("picks_cap_usd"),
                    "picks_spent_today_usd": day.get("picks_spent_today_usd"),
                }
                for account, day in spend["providers"].items()
            ],
            "spend_resets_at": spend["resets_at"],
            "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
            "updated_by": policy.updated_by or None,
            "cache_seconds": int(rule.ttl_s),
        }

    @router.get("/admin/model-choices", response_model=ModelChoicesView)
    async def admin_model_choices(caller=Depends(principal)) -> dict:
        """The price line, every configured model with its price and why it is or is not on offer, and
        what people's picks have used of each daily cap today."""
        require_super_admin(caller)
        await choices().refresh(force=True)
        return await view()

    @router.put("/admin/model-choices", dependencies=idempotent, response_model=ModelChoicesView)
    async def set_model_choices(payload: ModelChoicesRequest, caller=Depends(principal)) -> dict:
        """Change the price line or the hidden models. Takes effect at once on this worker and within
        ``cache_seconds`` on the others. Audited (``models.choices``)."""
        require_super_admin(caller)
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise ValidationError("name a price or the hidden models to change")
        if changes.get("hidden", ()) is None:
            raise ValidationError("hidden must be a list", details={"field": "hidden"})
        await choices().set_policy(caller.email or str(caller.user_id), changes)
        return await view()
