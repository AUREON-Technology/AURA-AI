"""Chat backups seen from a whole turn: what the person is told, and what a backup is shown.

``test_chat_backups.py`` holds the routing rules; here the real kernel runs a chat over them.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.config.settings import AuraSettings, LLMSettings, ProviderConfig
from aura_core.domain import ProviderCapabilities
from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION
from aura_core.domain.identifiers import DocumentId, UserId
from aura_core.domain.llm import DataClassification, ModelPool, RoutingPolicy, WorkloadClass
from aura_core.kernel import TurnRequest
from aura_core.kernel.kernel import AIKernel, KernelDependencies
from aura_core.llm import ChatBackups, DailySpend, ProviderRouter
from aura_core.llm.providers.echo import EchoProvider
from aura_core.llm.workload import workload_scope

USER = UserId("test-user")


def _provider(name: str, **caps) -> EchoProvider:
    base = dict(model_id=name, context_window=8192, max_output_tokens=512, supports_tools=True)
    base.update(caps)
    return EchoProvider(name=name, capabilities=ProviderCapabilities(**base))


def _fleet() -> tuple[EchoProvider, EchoProvider, EchoProvider]:
    """The main provider, a coding-only paid one and AURA's own small model."""
    return (
        _provider("main", quality_tier=3, third_party=True,
                  max_data_classification=DataClassification.SENSITIVE),
        _provider("paid", quality_tier=2, third_party=True, context_window=128_000,
                  max_data_classification=DataClassification.SENSITIVE,
                  workloads=frozenset({WorkloadClass.ENGINEER}),
                  cost_per_1k_input_usd=0.001, cost_per_1k_output_usd=0.003),
        _provider("vps", quality_tier=1, context_window=4096, max_output_tokens=300),
    )


def _router(providers, *, daily_usd: float = 1.0) -> ProviderRouter:
    spend = DailySpend({"paid": daily_usd})
    return ProviderRouter(
        list(providers), default_policy=RoutingPolicy.QUALITY_FIRST, spend=spend,
        backups=ChatBackups(("paid", "vps"), spend=spend, timeouts={"vps": 180.0}),
    )


def _use(container, router: ProviderRouter) -> None:
    deps = container.kernel._deps
    deps.router = router
    for engine in (deps.reasoner, deps.planner):
        if engine is not None and hasattr(engine, "_router"):
            engine._router = router


def _turn(message="How many days of annual leave do I get?", **overrides) -> TurnRequest:
    base = dict(message=message, user_id=USER, use_tools=False, use_knowledge=True)
    base.update(overrides)
    return TurnRequest(**base)


@pytest.fixture
async def handbook_container(container, handbook):
    await container.startup()
    await container.knowledge.ingest(
        content=handbook, title="Handbook", document_id=DocumentId("handbook"), owner_id=USER,
    )
    return container


class TestATurnServedByABackup:
    async def test_a_paid_backup_answers_without_the_persons_documents(
        self, handbook_container, handbook
    ) -> None:
        main, paid, vps = _fleet()
        router = _router((main, paid, vps))
        router.quota.cooldown("main", 600)
        _use(handbook_container, router)

        frames = [f async for f in handbook_container.kernel.stream(_turn())]

        done = frames[-1]
        assert done["type"] == "done" and done["provider"] == "paid"
        assert {"chat_backup", "private_context_skipped"} <= set(done["degraded_reasons"])
        assert "backup" not in [f["type"] for f in frames], "only the slow model needs a notice"
        shown = "\n".join(m.content for call in paid.calls for m in call.conversation)
        first_line = next(line for line in handbook.splitlines() if len(line.strip()) > 30)
        assert paid.call_count == 1 and first_line.strip() not in shown
        assert vps.call_count == 0

    async def test_the_small_model_is_announced_before_its_first_word(self, container) -> None:
        await container.startup()
        main, paid, vps = _fleet()
        router = _router((main, paid, vps), daily_usd=0.0)
        router.quota.cooldown("main", 600)
        _use(container, router)

        frames = [f async for f in container.kernel.stream(_turn("Say hello", use_knowledge=False))]

        kinds = [f["type"] for f in frames]
        assert kinds.index("backup") < kinds.index("token")
        assert next(f for f in frames if f["type"] == "backup")["role"] == "small"
        assert frames[-1]["provider"] == "vps"
        assert "chat_backup_small" in frames[-1]["degraded_reasons"]

    async def test_an_ordinary_turn_says_nothing_of_backups(self, container) -> None:
        await container.startup()
        _use(container, _router(_fleet()))
        frames = [f async for f in container.kernel.stream(_turn("Say hello", use_knowledge=False))]
        assert frames[-1]["provider"] == "main"
        assert not [r for r in frames[-1]["degraded_reasons"] if r.startswith("chat_backup")]
        assert "backup" not in [f["type"] for f in frames]

    async def test_with_nothing_left_the_stream_gives_the_time(self, container) -> None:
        await container.startup()
        main, paid, _ = _fleet()
        router = _router((main, paid), daily_usd=0.0)
        router.quota.cooldown("main", 600)
        _use(container, router)
        frames = [f async for f in container.kernel.stream(_turn("Say hello", use_knowledge=False))]
        assert frames[-1]["type"] == "error"
        assert frames[-1]["error"] == "all_providers_failed"
        assert frames[-1]["details"]["reason"] == "limit_reached"
        assert frames[-1]["details"]["retry_at"]


class TestTheSmallModelDoesNotShrinkOtherChats:
    def _kernel(self) -> tuple[AIKernel, ProviderRouter]:
        providers = _fleet()
        configs = tuple(
            ProviderConfig(
                name=p.name, kind="echo", context_window=p.capabilities.context_window,
                max_output_tokens=p.capabilities.max_output_tokens,
                max_prompt_tokens=700 if p.name == "vps" else 0,
            )
            for p in providers
        )
        settings = AuraSettings(llm=LLMSettings(providers=configs, max_prompt_tokens=3000))
        router = _router(providers, daily_usd=0.0)
        kernel = AIKernel(KernelDependencies(router=router, prompts=None, context=None, settings=settings))
        return kernel, router

    def test_its_window_counts_only_when_it_is_all_that_is_left(self) -> None:
        kernel, router = self._kernel()
        request = TurnRequest(message="hi", user_id=USER)
        with workload_scope(kernel._workload_hint(request)):
            assert (kernel._context_window(request), kernel._max_prompt_tokens(request)) == (8192, 3000)
            router.quota.cooldown("main", 600)
            assert (kernel._context_window(request), kernel._max_prompt_tokens(request)) == (4096, 700)


class TestACodingTurnAtItsProvidersCap:
    """What a person sees when the provider that does the coding has spent its day's amount."""

    @staticmethod
    def _fleet(main_ceiling):
        main = _provider("main", quality_tier=2, third_party=True, max_data_classification=main_ceiling)
        coder = _provider(
            "coder", quality_tier=3, third_party=True, context_window=128_000,
            max_data_classification=DataClassification.SENSITIVE,
            workloads=frozenset({WorkloadClass.ENGINEER}), pools=frozenset({ModelPool.CODER}),
            cost_per_1k_input_usd=0.004, cost_per_1k_output_usd=0.02,
        )
        return main, coder

    async def _frames(self, container, main, coder, *, cap):
        await container.startup()
        await container.engineer_consent.accept(
            USER, ENGINEER_CONSENT_NOTICE_VERSION, at=datetime.now(timezone.utc)
        )
        _use(container, ProviderRouter(
            [main, coder], default_policy=RoutingPolicy.QUALITY_FIRST, spend=DailySpend({"coder": cap}),
        ))
        turn = _turn("Explain what this function does", agent="engineer", use_knowledge=False,
                     capabilities=("engineer_agent",))
        return [f async for f in container.kernel.stream(turn)]

    async def test_below_the_cap_it_does_the_work(self, container) -> None:
        main, coder = self._fleet(DataClassification.INTERNAL)
        frames = await self._frames(container, main, coder, cap=3.0)
        assert frames[-1]["type"] == "done" and frames[-1]["provider"] == "coder"

    async def test_at_the_cap_it_stops_and_says_when_it_starts_again(self, container) -> None:
        """No other provider may read private code, so nothing is sent anywhere."""
        main, coder = self._fleet(DataClassification.INTERNAL)
        frames = await self._frames(container, main, coder, cap=0.000001)
        assert frames[-1]["type"] == "error"
        assert frames[-1]["details"]["reason"] == "limit_reached"
        assert frames[-1]["details"]["retry_at"].endswith("00:00:00+00:00")
        assert not main.calls and not coder.calls

    async def test_a_provider_that_may_read_private_code_takes_over(self, container) -> None:
        main, coder = self._fleet(DataClassification.SENSITIVE)
        frames = await self._frames(container, main, coder, cap=0.000001)
        assert frames[-1]["type"] == "done" and frames[-1]["provider"] == "main"
        assert not coder.calls
