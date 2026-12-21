"""ADR-084: files, charts and pictures a chat makes, end to end through the real tools and store.

The renderers, the in-memory store and the tools are real; only the image service is a fake, because
the real one is a paid outside call that stays off until the owner sets its token.
"""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import timedelta

import pytest

from aura_core.adapters.generated_documents import InMemoryGeneratedDocumentStore
from aura_core.adapters.media_renderers import BuiltinFileRenderer, build_csv, draw_chart
from aura_core.adapters.pdf_renderer import FpdfDocumentRenderer
from aura_core.domain.errors import ToolExecutionError, ValidationError
from aura_core.domain.generated_documents import DocumentLimits, kind_for
from aura_core.domain.identifiers import UserId
from aura_core.domain.media import (
    RenderedFile,
    SafetyVerdict,
    SheetSpec,
    parse_chart,
    parse_sheets,
    parse_video,
)
from aura_core.ports.runtime import ToolContext
from aura_core.tools.generated_media import (
    Admission,
    GeneratedAllowance,
    build_generated_media_tools,
    prompt_uses_private_content,
)

PNG_1PX = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f"
           b"\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7V\xbd\xfa\x00\x00\x00"
           b"\x00IEND\xaeB`\x82")


def ctx(user: str = "u1", turn: str = "turn-1") -> ToolContext:
    return ToolContext(user_id=UserId(user), correlation_id=turn, deadline_s=60.0, tainted=False, metadata={})


class CountingAllowance(GeneratedAllowance):
    """A plan that allows ``room`` of each kind and keeps files ``days``."""

    def __init__(self, room: int = 10, days: int | None = None, sandbox: bool = True) -> None:
        self.room, self.days, self.sandbox = room, days, sandbox
        self.used: dict[str, int] = {}

    async def admit(self, context, kind):
        from aura_core.domain.plans import PlanLimitError

        if self.used.get(kind, 0) >= self.room:
            raise PlanLimitError("this month's allowance is used", limit=kind, plan="free",
                                 used=self.used.get(kind, 0), allowed=self.room)
        self.used[kind] = self.used.get(kind, 0) + 1

        async def give_back() -> None:
            self.used[kind] -= 1

        return Admission(give_back)

    async def storage(self, context):
        return None, self.days

    async def allows(self, context, feature):
        return self.sandbox


class FakeImages:
    def __init__(self, allowed: bool = True) -> None:
        self.allowed = allowed
        self.prompts: list[str] = []

    async def check_prompt(self, prompt: str) -> SafetyVerdict:
        return SafetyVerdict(self.allowed, "" if self.allowed else "S2")

    async def generate(self, request):
        self.prompts.append(request.prompt)
        return RenderedFile(PNG_1PX, "image/png", width=request.width, height=request.height, preview=PNG_1PX)


class Rig:
    def __init__(self, clock, *, allowance=None, images=None) -> None:
        self.store = InMemoryGeneratedDocumentStore()
        self.made: list[dict] = []
        self.allowance = allowance or CountingAllowance()
        tools = build_generated_media_tools(
            store=self.store, clock=clock, limits=DocumentLimits(),
            renderer=BuiltinFileRenderer(pdf=FpdfDocumentRenderer()), images=images,
            allowance=self.allowance, on_made=self.made.append,
        )
        self.tools = {t.spec.name: t for t in tools}

    async def run(self, name: str, context: ToolContext | None = None, **arguments) -> str:
        return await self.tools[name].execute(arguments, context or ctx())


# ---------------------------------------------------------------------------------------------
# what the model may ask for
# ---------------------------------------------------------------------------------------------


class TestParsing:
    def test_sheets_need_rows_and_keep_numbers(self) -> None:
        (sheet,) = parse_sheets([{"name": "Q1", "rows": [["Month", "Sales"], ["Jan", 12.5]]}])
        assert sheet.name == "Q1" and sheet.rows[1] == ("Jan", 12.5)
        with pytest.raises(ValidationError):
            parse_sheets([])

    def test_a_chart_needs_one_value_per_label(self) -> None:
        spec = parse_chart({"kind": "bar", "title": "Sales", "labels": ["a", "b"],
                            "series": [{"name": "s", "values": [1, 2]}]})
        assert spec.kind == "bar" and spec.series[0].values == (1.0, 2.0)
        with pytest.raises(ValidationError):
            parse_chart({"kind": "bar", "title": "Sales", "labels": ["a", "b"],
                         "series": [{"name": "s", "values": [1]}]})

    def test_a_video_stays_inside_its_length(self) -> None:
        video = parse_video([{"text": "Hello", "seconds": 4}], title="Intro", language="en", max_seconds=30)
        assert video.seconds == 4
        with pytest.raises(ValidationError):
            parse_video([{"text": "Long", "seconds": 25}, {"text": "Longer", "seconds": 25}],
                        title="Too long", language="en", max_seconds=30)


# ---------------------------------------------------------------------------------------------
# the built-in renderers
# ---------------------------------------------------------------------------------------------


class TestRenderers:
    def test_csv_cannot_smuggle_a_formula(self) -> None:
        data = build_csv(SheetSpec("S", (("name", "note"), ("a", "=HYPERLINK(\"x\")"))))
        assert data.startswith(b"\xef\xbb\xbf") and b"'=HYPERLINK" in data

    def test_a_chart_is_a_png(self) -> None:
        spec = parse_chart({"kind": "pie", "title": "المبيعات", "labels": ["أ", "ب"],
                            "series": [{"name": "s", "values": [3, 5]}]}, language="ar")
        assert draw_chart(spec, 400, 300).startswith(b"\x89PNG")

    def test_word_and_excel_are_real_office_files(self) -> None:
        renderer = BuiltinFileRenderer(pdf=FpdfDocumentRenderer())
        docx = asyncio.run(renderer.render_document("docx", "خطة", "# خطة\nمرحبا **بكم**", "ar"))
        with zipfile.ZipFile(io.BytesIO(docx.data)) as z:
            body = z.read("word/document.xml").decode()
        assert "<w:bidi/>" in body and "مرحبا" in body
        xlsx = asyncio.run(renderer.render_sheets("xlsx", "Q1", parse_sheets([{"rows": [["a"], [1]]}]), "en"))
        with zipfile.ZipFile(io.BytesIO(xlsx.data)) as z:
            assert "xl/worksheets/sheet1.xml" in z.namelist()


# ---------------------------------------------------------------------------------------------
# the tools
# ---------------------------------------------------------------------------------------------


async def test_make_file_stores_a_card_for_the_caller_only(clock) -> None:
    rig = Rig(clock)
    said = await rig.run("make_file", title="Q1 report", format="docx", content="# Q1\nAll good.")
    (doc,) = await rig.store.list("u1", 10)
    assert doc.kind == "document" and doc.name == "Q1 report.docx"
    assert rig.made == [doc.as_ref()] and "card" in said and doc.id not in said
    assert await rig.store.list("u2", 10) == [] and await rig.store.read("u2", doc.id) is None


async def test_each_format_lands_as_its_kind(clock) -> None:
    rig = Rig(clock)
    await rig.run("make_file", title="Notes", format="md", content="Just text")
    await rig.run("make_file", title="Table", format="csv", sheets=[{"rows": [["a", "b"], [1, 2]]}])
    await rig.run("make_chart", title="Trend", kind="line", labels=["Jan", "Feb"],
                  series=[{"name": "Sales", "values": [1, 3]}])
    kinds = {d.title: d.kind for d in await rig.store.list("u1", 10)}
    assert kinds == {"Notes": "text", "Table": "sheet", "Trend": "chart"}
    chart = next(d for d in await rig.store.list("u1", 10) if d.kind == "chart")
    assert chart.has_preview and (await rig.store.read_preview("u1", chart.id)).startswith(b"\x89PNG")


async def test_a_used_allowance_refuses_and_makes_nothing(clock) -> None:
    rig = Rig(clock, allowance=CountingAllowance(room=1))
    await rig.run("make_file", title="One", format="md", content="x")
    with pytest.raises(ToolExecutionError) as refused:
        await rig.run("make_file", title="Two", format="md", content="x")
    assert refused.value.details["limit"] == "files" and "nothing was made" in refused.value.message
    assert len(await rig.store.list("u1", 10)) == 1


async def test_a_failed_render_gives_the_allowance_back(clock) -> None:
    rig = Rig(clock, allowance=CountingAllowance(room=1))
    with pytest.raises(ToolExecutionError):
        await rig.run("make_file", title="Empty", format="pdf", content="   ")
    await rig.run("make_file", title="Fine", format="md", content="x")
    assert rig.allowance.used["files"] == 1


async def test_a_free_plan_file_expires(clock) -> None:
    rig = Rig(clock, allowance=CountingAllowance(days=30))
    await rig.run("make_file", title="Kept a month", format="md", content="x")
    (doc,) = await rig.store.list("u1", 10)
    assert doc.expires_at == clock.now() + timedelta(days=30)
    assert await rig.store.purge_expired(clock.now() + timedelta(days=31)) == 1
    assert await rig.store.list("u1", 10) == []


async def test_an_expired_file_reads_as_gone_before_the_purge(clock) -> None:
    """Review of #590 (2026-12-21): past its retention a file cannot be read, listed or counted,
    even before the daily purge deletes it."""
    rig = Rig(clock, allowance=CountingAllowance(days=30))
    rig.store._clock = clock  # the rig's store, reading expiry by the test's clock
    await rig.run("make_file", title="Kept a month", format="md", content="x")
    (doc,) = await rig.store.list("u1", 10)
    clock._now = clock.now() + timedelta(days=31)
    assert await rig.store.list("u1", 10) == [] and await rig.store.read("u1", doc.id) is None
    assert (await rig.store.usage("u1")).documents == 0
    assert await rig.store.purge_expired(clock.now()) == 1


async def test_create_image_is_marked_ai_made(clock) -> None:
    images = FakeImages()
    rig = Rig(clock, images=images)
    await rig.run("create_image", prompt="a lighthouse at dawn", shape="wide")
    (doc,) = await rig.store.list("u1", 10)
    assert doc.kind == "image" and doc.ai_generated and (doc.width, doc.height) == (1024, 576)
    # The model cannot spell, so every prompt asks for no words (2026-12-21 picture test).
    assert images.prompts == ["a lighthouse at dawn No words, letters, numbers or labels anywhere in the picture."]


async def test_make_diagram_draws_the_steps_as_a_chart_file(clock) -> None:
    rig = Rig(clock)
    text = await rig.run("make_diagram", title="Agentic AI workflow",
                         steps=[{"label": "Goal", "detail": "What the person wants"}, "Plan", "Act", "Check"],
                         loops=[{"from": 4, "to": 2, "label": "on a failure"}])
    (doc,) = await rig.store.list("u1", 10)
    assert doc.kind == "chart" and doc.media_type == "image/png" and not doc.ai_generated
    assert doc.width == 1080  # phone width; it grows downward with each step
    assert "Made" in text and rig.allowance.used["files"] == 1


async def test_make_diagram_refuses_a_loop_forward(clock) -> None:
    rig = Rig(clock)
    with pytest.raises(ToolExecutionError):
        await rig.run("make_diagram", title="W", steps=["a", "b"], loops=[{"from": 1, "to": 2}])
    assert await rig.store.list("u1", 10) == []


async def test_a_refused_prompt_makes_nothing_and_is_recorded_without_the_prompt(clock) -> None:
    rig = Rig(clock, images=FakeImages(allowed=False))
    with pytest.raises(ToolExecutionError) as refused:
        await rig.run("create_image", prompt="something unsafe")
    assert refused.value.details["limit"] == "safety"
    assert await rig.store.list("u1", 10) == [] and rig.allowance.used["images"] == 0
    (report,) = await rig.store.list_reports()
    assert report.kind == "refusal" and "unsafe" not in report.reason and "S2" in report.reason


async def test_no_image_tool_without_the_image_service(clock) -> None:
    assert "create_image" not in Rig(clock).tools


def test_a_turn_that_read_private_content_holds_the_image_prompt() -> None:
    from aura_core.domain.llm import DataClassification
    from aura_core.llm.sensitivity import data_scope, escalate

    assert prompt_uses_private_content() is False
    with data_scope(DataClassification.PUBLIC):
        escalate(DataClassification.SENSITIVE, "public_web_output")
        assert prompt_uses_private_content() is False
        escalate(DataClassification.SENSITIVE, "memory")
        assert prompt_uses_private_content() is True


def test_attached_files_and_earlier_private_turns_hold_the_image_prompt() -> None:
    """Chat files reach the turn as caller evidence; an earlier private turn as session history.
    Both are private, so a picture prompt from such a turn waits for the person (ADR-084 d7)."""
    from aura_core.domain.llm import DataClassification
    from aura_core.llm.sensitivity import data_scope, escalate

    for reason in ("caller_evidence", "session_history", "image_input", "delegated_parent", "engineer_workspace"):
        with data_scope(DataClassification.PUBLIC):
            escalate(DataClassification.SENSITIVE, reason)
            assert prompt_uses_private_content() is True, reason
    with data_scope(DataClassification.SENSITIVE):
        assert prompt_uses_private_content() is True


def test_the_policy_holds_a_tool_whose_condition_says_so(clock) -> None:
    from aura_core.tools.policy import ToolPolicy

    rig = Rig(clock, images=FakeImages())
    spec = rig.tools["create_image"].spec
    policy = ToolPolicy()
    calm = policy.evaluate(spec, context=ctx(), arguments={"prompt": "x"})
    object.__setattr__(spec, "confirm_when", lambda *_: True)
    held = policy.evaluate(spec, context=ctx(), arguments={"prompt": "x"})
    assert held.requires_confirmation and not calm.requires_confirmation


def test_kind_for_tells_media_types_apart() -> None:
    assert kind_for("image/png") in ("image", "chart") and kind_for("video/mp4") == "video"
    assert kind_for("text/csv") == "sheet" and kind_for("text/markdown") == "text"


# ---------------------------------------------------------------------------------------------
# the sandbox path and the render queue
# ---------------------------------------------------------------------------------------------


def _sandbox(max_files: int = 8):
    from aura_core.adapters.coding_fakes import InMemorySandboxRunner
    from aura_core.adapters.sandbox_media import ServerSandboxMediaRunner

    admitted: list[str] = []

    async def admit(user_id: str) -> None:
        admitted.append(user_id)

    runner = ServerSandboxMediaRunner(runner=InMemorySandboxRunner(), admit=admit, enabled=True,
                                      max_files=max_files, max_file_bytes=1_000_000)
    return runner, admitted


async def test_code_files_come_back_from_out_only() -> None:
    runner, admitted = _sandbox()
    script = (
        "open('out/notes.md','w').write('# hi')\n"
        "open('out/data.csv','w').write('a,b\\n1,2')\n"
        "open('stray.txt','w').write('not returned')\n"
    )
    made = await runner.run_python("u1", script, timeout_s=30)
    assert sorted(f.name for f in made) == ["data.csv", "notes.md"] and admitted == ["u1"]
    assert next(f for f in made if f.name == "notes.md").data == b"# hi"


async def test_code_that_fails_says_why() -> None:
    runner, _ = _sandbox()
    with pytest.raises(ToolExecutionError) as failed:
        await runner.run_python("u1", "raise SystemExit('broken on purpose')", timeout_s=30)
    assert "broken on purpose" in failed.value.message


async def test_the_sandbox_tool_files_each_made_file_and_skips_unknown_types(clock) -> None:
    runner, _ = _sandbox()
    store = InMemoryGeneratedDocumentStore()
    tools = build_generated_media_tools(
        store=store, clock=clock, limits=DocumentLimits(), sandbox=runner, allowance=CountingAllowance())
    tool = next(t for t in tools if t.spec.name == "make_files_with_code")
    said = await tool.execute({"title": "Export", "code": (
        "open('out/a.md','w').write('# a')\nopen('out/b.exe','wb').write(b'MZ')\n")}, ctx())
    assert [d.name for d in await store.list("u1", 10)] == ["a.md"] and "b.exe" in said


async def test_the_sandbox_is_for_plans_that_include_it(clock) -> None:
    runner, admitted = _sandbox()
    tools = build_generated_media_tools(
        store=InMemoryGeneratedDocumentStore(), clock=clock, limits=DocumentLimits(), sandbox=runner,
        allowance=CountingAllowance(sandbox=False))
    tool = next(t for t in tools if t.spec.name == "make_files_with_code")
    with pytest.raises(ToolExecutionError) as refused:
        await tool.execute({"title": "x", "code": "print(1)"}, ctx())
    assert refused.value.details["limit"] == "plan" and admitted == []


def test_a_render_request_survives_the_queue_round_trip() -> None:
    from aura_core.adapters.queued_renderer import render_request, rendered_to_wire, rendered_from_wire

    renderer = BuiltinFileRenderer(pdf=FpdfDocumentRenderer())
    wire = asyncio.run(render_request(renderer, {"op": "chart", "chart": parse_chart(
        {"kind": "bar", "title": "T", "labels": ["a"], "series": [{"name": "s", "values": [1]}]}).as_dict()}))
    back = rendered_from_wire(wire)
    assert back.media_type == "image/png" and back.data.startswith(b"\x89PNG")
    assert rendered_from_wire(rendered_to_wire(back)).data == back.data


@pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None, reason="ffmpeg is not installed here")
async def test_a_made_video_is_an_mp4_with_a_poster() -> None:
    runner, _ = _sandbox()
    spec = parse_video([{"text": "مرحبا", "seconds": 1}, {"text": "Second", "seconds": 1}],
                       title="Intro", language="ar", max_seconds=30)
    video = await runner.render_video("u1", spec, timeout_s=120)
    assert video.media_type == "video/mp4" and video.data[4:8] == b"ftyp"
    assert video.duration_ms == 2000 and video.preview.startswith(b"\x89PNG")


def test_a_turn_collects_its_made_files_once_per_step_and_all_at_the_end() -> None:
    from aura_core.kernel.turn_scope import record_generated_file, take_unshown_generated_files, turn_lookup_scope

    record_generated_file({"id": "outside"})  # no turn: nothing to collect, and no error
    with turn_lookup_scope() as lookups:
        record_generated_file({"id": "a"})
        assert take_unshown_generated_files() == [{"id": "a"}]
        record_generated_file({"id": "b"})
        assert take_unshown_generated_files() == [{"id": "b"}] and take_unshown_generated_files() == []
        assert lookups.generated_files == [{"id": "a"}, {"id": "b"}]
