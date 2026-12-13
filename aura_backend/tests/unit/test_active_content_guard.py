"""Active HTML in an answer is defused before a client renders it.

The clients render answers as Markdown, which passes raw HTML through, so a model that repeats a
hostile page or tool result could hand the client a ``<script>``, an ``<iframe>``, an
``onerror=`` handler or a ``javascript:`` link. ``ActiveContentGuard`` rewrites only the
character that makes such markup live -- outside code -- and records a ``REDACT`` finding the way
the other redacting output guards do. Code blocks and inline code that *show* HTML are left
byte for byte.

The guard is exercised directly, through the real ``SafetyPipeline``, and through real kernel
turns (``run`` and ``stream``) on the in-memory container; the only stand-in is the scripted
echo model.
"""

from __future__ import annotations

import pytest

from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.safety import GuardAction, GuardStage
from aura_core.kernel import TurnRequest
from aura_core.llm.providers.echo import ScriptedTurn
from aura_core.safety import ActiveContentGuard
from aura_core.safety.guards import GroundednessGuard, default_output_guards
from aura_core.safety.pipeline import SafetyPipeline

GUARD = ActiveContentGuard()


def _check(text: str):
    return GUARD.evaluate(text, stage=GuardStage.OUTPUT)


NEUTRALISED = [
    # (answer, what it must become, label)
    ("Hi <script>alert(1)</script> there", "Hi &lt;script>alert(1)&lt;/script> there", "script_tag"),
    ("<SCRIPT src=//x></SCRIPT>", "&lt;SCRIPT src=//x>&lt;/SCRIPT>", "script_tag"),
    ("<iframe src=https://x.example></iframe>", "&lt;iframe src=https://x.example>&lt;/iframe>", "iframe_tag"),
    ("<object data=x.swf></object>", "&lt;object data=x.swf>&lt;/object>", "object_tag"),
    ("<embed src=x.swf>", "&lt;embed src=x.swf>", "embed_tag"),
    ('<img src=x onerror="alert(1)">', '&lt;img src=x onerror="alert(1)">', "event_handler"),
    ("<svg/onload=alert(1)>", "&lt;svg/onload=alert(1)>", "event_handler"),
    ("<IMG SRC=x OnError=alert(1)>", "&lt;IMG SRC=x OnError=alert(1)>", "event_handler"),
    # A ``>`` inside a quoted value does not end the tag early.
    ('<img alt=">" onerror=alert(1)>', '&lt;img alt=">" onerror=alert(1)>', "event_handler"),
    ("[click](javascript:alert(1))", "[click](unsafe:javascript:alert(1))", "javascript_url"),
    ("![pic]( JaVaScRiPt:alert(1))", "![pic]( unsafe:JaVaScRiPt:alert(1))", "javascript_url"),
    ("[x](<javascript:alert(1)>)", "[x](<unsafe:javascript:alert(1)>)", "javascript_url"),
    # Markdown and HTML both decode character references before the URL is used.
    ("[x](&#106;avascript:alert(1))", "[x](unsafe:&#106;avascript:alert(1))", "javascript_url"),
    ("[ref]: javascript:alert(1)\n\nSee [x][ref].", "[ref]: unsafe:javascript:alert(1)\n\nSee [x][ref].",
     "javascript_url"),
    ('<a href="javascript:alert(1)">x</a>', '&lt;a href="javascript:alert(1)">x</a>', "javascript_url"),
    # Browsers drop a tab inside a URL; an entity-encoded "j" is still a "j".
    ('<a href="java\tscript:alert(1)">x</a>', '&lt;a href="java\tscript:alert(1)">x</a>', "javascript_url"),
    ('<a href="&#x6A;avascript:alert(1)">x</a>', '&lt;a href="&#x6A;avascript:alert(1)">x</a>', "javascript_url"),
    ("Open <javascript:alert(1)>", "Open &lt;javascript:alert(1)>", "javascript_url"),
]


class TestWhatIsNeutralised:
    @pytest.mark.parametrize("answer, expected, label", NEUTRALISED)
    def test_active_markup_is_defused_and_recorded(self, answer: str, expected: str, label: str) -> None:
        verdict = _check(answer)
        assert verdict.action is GuardAction.REDACT
        assert verdict.reason == "active_content_neutralised"
        assert verdict.sanitised == expected
        assert label in {span.label for span in verdict.spans}
        assert label in verdict.detail

    @pytest.mark.parametrize("answer, expected, label", NEUTRALISED)
    def test_running_it_again_changes_nothing(self, answer: str, expected: str, label: str) -> None:
        assert _check(expected).action is GuardAction.ALLOW

    def test_spans_point_at_the_original_text(self) -> None:
        answer = "Fine. <iframe src=x></iframe> and [y](javascript:void(0))"
        verdict = _check(answer)
        tags = [s for s in verdict.spans if s.label == "iframe_tag"]
        assert [answer[s.start] for s in tags] == ["<", "<"]
        url = next(s for s in verdict.spans if s.label == "javascript_url")
        assert answer[url.start:].startswith("javascript:")

    def test_only_the_markup_changes(self) -> None:
        answer = "Here is the summary.\n\n<script>steal()</script>\n\nThe rest stays as written."
        sanitised = _check(answer).sanitised
        assert sanitised.replace("&lt;", "<") == answer


UNTOUCHED = [
    "A plain answer with no markup at all.",
    "The javascript: scheme runs code, so links using it are unsafe.",
    "Use <b>bold</b>, <em>emphasis</em> and <https://example.com> freely; x < y and y > z.",
    "<div class='onion = x'>a quoted value that merely looks like a handler</div>",
    "[a link](https://example.com/path_(with)_parens) and [another](mailto:me@example.com)",
    "Inline code shows `<script>alert(1)</script>` and ``<img src=x onerror=f()>`` as text.",
    "```html\n<script>alert(1)</script>\n<iframe src=x></iframe>\n<a href=\"javascript:x\">x</a>\n```\n",
    "~~~\n<embed src=x>\n[x](javascript:alert(1))\n~~~",
    # An unclosed fence runs to the end of the answer, as CommonMark renders it.
    "Example:\n\n```js\ndocument.body.innerHTML = '<img src=x onerror=alert(1)>';\n",
]


class TestWhatIsLeftAlone:
    @pytest.mark.parametrize("answer", UNTOUCHED)
    def test_harmless_or_code_content_is_allowed_unchanged(self, answer: str) -> None:
        verdict = _check(answer)
        assert verdict.action is GuardAction.ALLOW
        assert verdict.sanitised is None

    def test_code_is_kept_while_the_prose_around_it_is_defused(self) -> None:
        answer = (
            "Never paste `<script>` tags. For example:\n\n"
            "```html\n<script>alert(1)</script>\n```\n\n"
            "But this one is live: <script>alert(2)</script>"
        )
        sanitised = _check(answer).sanitised
        assert "`<script>`" in sanitised
        assert "```html\n<script>alert(1)</script>\n```" in sanitised
        assert sanitised.endswith("But this one is live: &lt;script>alert(2)&lt;/script>")

    def test_a_lone_backtick_does_not_hide_what_follows(self) -> None:
        assert _check("one ` tick, then <script>x</script>").action is GuardAction.REDACT

    def test_inline_code_does_not_reach_across_a_paragraph(self) -> None:
        # A renderer ends an inline code span at a blank line, so the script between is live.
        verdict = _check("`start\n\n<script>x</script>\n\nend`")
        assert verdict.sanitised == "`start\n\n&lt;script>x&lt;/script>\n\nend`"

    def test_a_shorter_fence_does_not_close_a_longer_one(self) -> None:
        verdict = _check("~~~~\n<embed>\n~~~\n<embed>\n~~~~~\n<embed>")
        assert verdict.sanitised == "~~~~\n<embed>\n~~~\n<embed>\n~~~~~\n&lt;embed>"

    def test_a_long_hostile_answer_is_checked_quickly(self) -> None:
        import time

        answer = ":" + "](" * 20000 + "`x` " * 20000 + "<script>"
        started = time.perf_counter()
        verdict = _check(answer)
        assert time.perf_counter() - started < 5.0
        assert verdict.sanitised.endswith("&lt;script>")


class TestWiring:
    def test_it_is_in_the_default_output_chain_after_groundedness(self) -> None:
        guards = default_output_guards()
        names = [g.name for g in guards]
        assert names[-1] == "active_content"
        assert names.index("groundedness") < names.index("active_content")
        assert isinstance(guards[names.index("groundedness")], GroundednessGuard)

    def test_it_can_be_left_out(self) -> None:
        names = [g.name for g in default_output_guards(neutralise_active_content=False)]
        assert "active_content" not in names

    def test_it_runs_on_output_only(self) -> None:
        assert GUARD.applies_to(GuardStage.OUTPUT)
        for stage in (GuardStage.INPUT, GuardStage.CONTEXT, GuardStage.TOOL_RESULT):
            assert not GUARD.applies_to(stage)

    async def test_the_pipeline_returns_the_neutralised_answer(self) -> None:
        decision = await SafetyPipeline().guard_output("See <img src=x onerror=alert(1)> here.")
        assert decision.allowed
        assert decision.text == "See &lt;img src=x onerror=alert(1)> here."
        verdict = next(v for v in decision.report.verdicts if v.guard == "active_content")
        assert verdict.action is GuardAction.REDACT

    async def test_it_composes_with_pii_redaction(self) -> None:
        decision = await SafetyPipeline().guard_output(
            "Write to jane.doe@example.com <iframe src=https://x.example></iframe>"
        )
        assert "jane.doe@example.com" not in decision.text
        assert "&lt;iframe" in decision.text and "<iframe" not in decision.text

    def test_the_container_pipeline_carries_it(self, container) -> None:
        assert "active_content" in container.safety.guard_names(GuardStage.OUTPUT)


HOSTILE = "Here is the page you asked about. <img src=x onerror=alert(document.cookie)> Done."
DEFUSED = "Here is the page you asked about. &lt;img src=x onerror=alert(document.cookie)> Done."
USER = UserId("active-content-user")


def _turn(session: str) -> TurnRequest:
    return TurnRequest(
        message="Summarise the page.", user_id=USER, session_id=SessionId(session), use_tools=False
    )


async def _history(container, session: str) -> str:
    conversation, _ = await container.kernel._deps.episodic.history(SessionId(session), USER)
    return " ".join(m.content for m in conversation)


class TestThroughAKernelTurn:
    async def test_run_returns_the_defused_answer(self, container) -> None:
        await container.startup()
        container.router.get("echo").queue(ScriptedTurn(text=HOSTILE))
        result = await container.kernel.run(_turn("ac-run"))
        assert "<img" not in result.text
        assert "&lt;img src=x onerror=" in result.text

    async def test_stream_sends_a_revision_and_keeps_the_defused_answer(self, container) -> None:
        """Tokens stream before the output guards can run, so the defused answer arrives as the
        same ``revision`` frame secret and PII redaction use -- and history keeps that version."""
        await container.startup()
        container.router.get("echo").queue(ScriptedTurn(text=HOSTILE))
        frames = [frame async for frame in container.kernel.stream(_turn("ac-stream"))]

        revisions = [f for f in frames if f["type"] == "revision"]
        assert revisions, "no revision frame carried the defused answer"
        assert revisions[-1]["reason"] == "output_guard_redaction"
        assert "&lt;img src=x onerror=" in revisions[-1]["text"]
        assert "<img" not in revisions[-1]["text"]
        assert frames[-1]["type"] == "done"

        stored = await _history(container, "ac-stream")
        assert "<img src=x" not in stored
