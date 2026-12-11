"""``create_pdf``: the agent writes a document, the person keeps it in their library (ADR-074).

The real tool over the real in-memory store and the real renderer: nothing inside is mocked.
"""

from __future__ import annotations

import pytest

from aura_core.adapters.generated_documents import InMemoryGeneratedDocumentStore
from aura_core.adapters.pdf_renderer import FpdfDocumentRenderer
from aura_core.adapters.runtime import FrozenClock
from aura_core.agents.registry import build_default_agent_registry
from aura_core.domain.documents import RenderLimits
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.generated_documents import DocumentLimits
from aura_core.domain.identifiers import UserId
from aura_core.domain.tools import ToolCategory, ToolSensitivity
from aura_core.ports.runtime import ToolContext
from aura_core.tools.documents import CREATE_PDF_TOOL_NAME, build_document_tools
from aura_core.tools.policy import ToolPolicy

ARABIC_BODY = "# تقرير\nمرحباً بكم في **أورا** مع (Project Plan) v3.2."


def ctx(user: str = "u1", *, task_id: str | None = None, turn: str = "turn-1",
        tainted: bool = False) -> ToolContext:
    return ToolContext(user_id=UserId(user), correlation_id=turn, deadline_s=60.0, tainted=tainted,
                       metadata={"task_id": task_id} if task_id else {})


class Rig:
    def __init__(self, clock, limits: DocumentLimits | None = None, **kwargs) -> None:
        self.store = InMemoryGeneratedDocumentStore()
        self.limits = limits or DocumentLimits()
        (self.tool,) = build_document_tools(
            store=self.store, renderer=FpdfDocumentRenderer(), clock=clock, limits=self.limits, **kwargs)

    async def run(self, context: ToolContext, **arguments) -> str:
        return await self.tool.execute(arguments, context)


@pytest.fixture
def rig(clock) -> Rig:
    return Rig(clock)


async def test_it_files_a_pdf_for_the_caller_and_says_where_it_went(rig: Rig) -> None:
    said = await rig.run(ctx("u1"), title="خطة المشروع", content=ARABIC_BODY)
    (doc,) = await rig.store.list("u1", 10)
    assert doc.title == "خطة المشروع" and doc.media_type == "application/pdf"
    assert doc.language == "ar" and doc.page_count == 1 and doc.size_bytes > 1000
    assert doc.id in said and "1 page," in said and "Arabic" in said and "My documents" in said
    _, data = await rig.store.read("u1", doc.id)
    assert data.startswith(b"%PDF-")


async def test_nobody_else_sees_it(rig: Rig) -> None:
    await rig.run(ctx("u1"), title="Private", content="secret plan")
    assert await rig.store.list("u2", 10) == []
    (doc,) = await rig.store.list("u1", 10)
    assert await rig.store.read("u2", doc.id) is None


async def test_the_owner_cannot_be_chosen_by_the_caller(rig: Rig) -> None:
    from aura_core.domain.errors import ValidationError

    with pytest.raises(ValidationError):  # validate_arguments refuses an undeclared parameter
        from aura_core.tools.schema import validate_arguments

        validate_arguments(rig.tool.spec, {"title": "t", "content": "c", "owner_id": "u2"})
    assert [p.name for p in rig.tool.spec.parameters] == ["title", "content", "language"]


async def test_a_chat_turn_and_a_project_task_are_recorded_as_such(rig: Rig) -> None:
    await rig.run(ctx(turn="turn-7"), title="From chat", content="body")
    await rig.run(ctx(task_id="task-9"), title="From task", content="body")
    docs = {d.title: d for d in await rig.store.list("u1", 10)}
    assert (docs["From chat"].source_kind, docs["From chat"].source_id) == ("chat", "turn-7")
    assert (docs["From task"].source_kind, docs["From task"].source_id) == ("task", "task-9")


async def test_language_auto_follows_the_text_and_an_explicit_choice_wins(rig: Rig) -> None:
    await rig.run(ctx(turn="a"), title="One", content="Plain English text here.")
    await rig.run(ctx(turn="b"), title="Two", content="Plain English text here.", language="ar")
    langs = {d.title: d.language for d in await rig.store.list("u1", 10)}
    assert langs == {"One": "en", "Two": "ar"}


@pytest.mark.parametrize("arguments, fragment", [
    ({"title": "  ", "content": "x"}, "must not be empty"),
    ({"title": "t", "content": " \n "}, "must not be empty"),
    ({"title": "x" * 201, "content": "x"}, "longer than 200 characters"),
    ({"title": "t", "content": "![chart](https://evil.example/x.png)"}, "images and HTML are not supported"),
    ({"title": "t", "content": "<script>alert(1)</script>"}, "images and HTML are not supported"),
])
async def test_a_bad_request_says_what_is_wrong_and_stores_nothing(rig: Rig, arguments, fragment) -> None:
    with pytest.raises(ToolExecutionError, match=fragment):
        await rig.run(ctx(), **arguments)
    assert await rig.store.list("u1", 10) == []


async def test_content_over_the_character_cap_is_refused_before_any_rendering(clock) -> None:
    rig = Rig(clock, max_content_chars=1_000)
    with pytest.raises(ToolExecutionError, match="longer than 1000 characters"):
        await rig.run(ctx(), title="t", content="x" * 1_001)
    await rig.run(ctx(turn="ok"), title="t", content="x" * 1_000)  # inclusive at the cap


async def test_a_document_past_the_page_cap_is_refused_and_not_stored(clock) -> None:
    rig = Rig(clock, render_limits=RenderLimits(max_pages=2))
    with pytest.raises(ToolExecutionError, match="more than 2 pages"):
        await rig.run(ctx(), title="t", content="\n\n".join("word " * 200 for _ in range(60)))
    assert await rig.store.list("u1", 10) == []


async def test_each_library_limit_is_named_in_the_refusal(clock) -> None:
    one_doc = Rig(clock, DocumentLimits(max_documents=1))
    await one_doc.run(ctx(turn="a"), title="First", content="x")
    with pytest.raises(ToolExecutionError, match=r"library is full \(1 documents\).*limit documents"):
        await one_doc.run(ctx(turn="b"), title="Second", content="y")
    assert len(await one_doc.store.list("u1", 10)) == 1

    tiny_file = Rig(clock, DocumentLimits(max_document_bytes=1_000))
    with pytest.raises(ToolExecutionError, match="limit document_bytes"):
        await tiny_file.run(ctx(), title="t", content="x")

    small_total = Rig(clock, DocumentLimits(max_document_bytes=15_000, max_total_bytes=15_000))
    await small_total.run(ctx(turn="a"), title="A", content="one")
    with pytest.raises(ToolExecutionError, match="no room left.*limit total_bytes"):
        await small_total.run(ctx(turn="b"), title="B", content="two")


async def test_a_limit_refusal_is_not_something_to_retry(rig: Rig) -> None:
    with pytest.raises(ToolExecutionError) as caught:
        await rig.run(ctx(), title="", content="x")
    assert caught.value.retryable is False


async def test_the_same_document_twice_in_one_turn_is_filed_once(rig: Rig) -> None:
    await rig.run(ctx(turn="t1"), title="Once", content="same body")
    with pytest.raises(ToolExecutionError, match="already created in this turn"):
        await rig.run(ctx(turn="t1"), title="Once", content="same body")
    await rig.run(ctx(turn="t1"), title="Once", content="a different body")   # not a repeat
    await rig.run(ctx(turn="t2"), title="Once", content="same body")           # another turn
    assert len(await rig.store.list("u1", 10)) == 3


async def test_a_character_the_font_lacks_is_reported_to_the_agent(rig: Rig) -> None:
    said = await rig.run(ctx(), title="t", content="a smile 😀 here", language="en")
    assert '1 character could not be shown and appear as "?"' in said


async def test_a_title_with_path_separators_and_quotes_is_stored_as_text_only(rig: Rig) -> None:
    await rig.run(ctx(), title='../../etc/passwd "x"\nline', content="body")
    (doc,) = await rig.store.list("u1", 10)
    assert doc.title.startswith("../../etc/passwd")


async def test_no_message_or_log_carries_the_content(clock, caplog) -> None:
    rig = Rig(clock, DocumentLimits(max_documents=1))
    secret = "ULTRA-SECRET-PHRASE-1234"
    with caplog.at_level("DEBUG"):
        await rig.run(ctx(turn="a"), title="Title-ABC", content=secret)
        with pytest.raises(ToolExecutionError) as caught:
            await rig.run(ctx(turn="b"), title="Other", content=secret + " two")
    assert secret not in str(caught.value) and secret not in caplog.text
    assert "Title-ABC" not in caplog.text


def test_the_declaration_matches_the_decisions() -> None:
    (create_pdf,) = build_document_tools(
        store=InMemoryGeneratedDocumentStore(), renderer=FpdfDocumentRenderer(),
        clock=FrozenClock(), limits=DocumentLimits())
    spec = create_pdf.spec
    assert spec.name == CREATE_PDF_TOOL_NAME == "create_pdf"
    assert spec.category is ToolCategory.DATA and spec.sensitivity is ToolSensitivity.PERSONAL
    # OD-6: it writes only to the owner's own library, so it is not side-effecting, needs no
    # confirmation and is not workspace-local (that set is pinned by an architecture test).
    assert not spec.side_effecting and not spec.requires_confirmation and not spec.workspace_local
    assert spec.required_capability is None and spec.audit_target == ()
    assert spec.timeout_s == 60.0 and spec.max_concurrency == 2
    required = {p.name for p in spec.parameters if p.required}
    assert required == {"title", "content"}


def test_a_quarantined_turn_may_run_it_without_asking() -> None:
    """OD-6 / SEC-005: the controls are the quotas, the owner-only library and the delete button."""
    (create_pdf,) = build_document_tools(
        store=InMemoryGeneratedDocumentStore(), renderer=FpdfDocumentRenderer(), clock=FrozenClock(),
        limits=DocumentLimits())
    decision = ToolPolicy().evaluate(create_pdf.spec, context=ctx(tainted=True), capabilities=())
    assert decision.allowed and not decision.requires_confirmation


def test_every_persona_is_granted_it() -> None:
    registry = build_default_agent_registry()
    for spec in registry:
        assert spec.permits_tool("create_pdf"), f"{spec.id} cannot use create_pdf (decision OD-5)"



async def test_the_container_registers_it_and_a_real_turn_of_the_tool_stores_a_pdf(container) -> None:
    """The wiring: registered, over the container's own store, and working end to end."""
    assert "create_pdf" in container.tools
    tool = container.tools.get("create_pdf")
    said = await tool.execute({"title": "Wired", "content": "# Hi\nbody"}, ctx("wired-user"))
    (doc,) = await container.generated_documents.list("wired-user", 10)
    assert doc.id in said and doc.source_kind == "chat"


def test_the_kill_switch_leaves_the_tool_unregistered(monkeypatch) -> None:
    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    monkeypatch.setenv("AURA_PDF_TOOL_ENABLED", "false")
    try:
        off = Container(load_settings(refresh=True, validate=False))
        assert "create_pdf" not in off.tools
    finally:  # settings are cached process-wide: do not leave the switch off for the next test
        monkeypatch.undo()
        load_settings(refresh=True, validate=False)
