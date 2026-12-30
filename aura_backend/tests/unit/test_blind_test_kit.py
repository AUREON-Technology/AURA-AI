"""The blind test kit (deploy/finetune/aura-egy): the questions checker, asking within a limit, the
page that hides the models, and the rules that turn choices into a result. No model is called: the
answers come from a stand-in, or from a server on this machine."""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[3] / "deploy" / "finetune" / "aura-egy"
sys.path.insert(0, str(KIT))

from blindtest import ask, page, questions, result  # noqa: E402

KEYS = {"BLIND_TEST_GROQ_KEY": "groq-secret", "BLIND_TEST_OPENROUTER_KEY": "router-secret"}
TEMPLATE = (KIT / "scoring_page.html").read_text(encoding="utf-8")


def _write(path: Path, rows: list[str], header: str = "id,kind,question,author") -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8-sig")
    return path


@pytest.fixture
def setup() -> ask.Setup:
    return ask.load_setup(KIT)


@pytest.fixture
def ten() -> list[questions.Question]:
    return questions.load(KIT / "questions.example.csv")


class TestQuestions:
    def test_the_example_file_is_good(self, ten) -> None:
        assert questions.problems(ten, count=10) == []

    @pytest.mark.parametrize(("change", "said"), [
        ({"text": "كلمني على 0100 123 4567 لو سمحت بكرة"}, "a long number"),
        ({"text": "كلمني على ٠١٠٠١٢٣٤٥٦٧ لو سمحت بكرة"}, "a long number"),
        ({"text": "ابعت رد مناسب على الإيميل mona@example.com لو سمحت"}, "an email address"),
        ({"text": "لخصلي الكلام اللي في الصفحة دي https://example.com/a"}, "a link"),
        ({"text": "how do I renew my passport in Egypt?"}, "not mostly in Arabic"),
        ({"text": "ازيك"}, "4 characters"),
        ({"kind": "poems"}, "is not one of"),
        ({"author": ""}, "no author"),
        ({"id": "002"}, "used 2 times"),
        ({"text": "عايز أبطّل سهر و أنام بدري ؛ أبدأ منين ؟؟"}, "almost the same as"),
    ])
    def test_each_fault_is_named(self, ten, change, said) -> None:
        found = questions.problems([replace(ten[0], **change), *ten[1:]], count=10)
        assert any(said in line for line in found), found

    def test_too_few_one_author_and_one_kind_are_named(self, ten) -> None:
        found = " / ".join(questions.problems([replace(q, author="mona", kind="chat") for q in ten]))
        assert "needs 300" in found and "only one author" in found and "no questions of the kind" in found

    def test_years_and_prices_are_not_personal_data(self, ten) -> None:
        good = replace(ten[0], text="مرتبي 12,500 جنيه من سنة 2024، أوفر منه إزاي 3000 في الشهر؟")
        assert questions.problems([good, *ten[1:]], count=10) == []

    def test_a_missing_column_and_another_encoding_are_said_plainly(self, tmp_path) -> None:
        with pytest.raises(questions.QuestionsError, match="missing: author"):
            questions.load(_write(tmp_path / "q.csv", ["1,chat,س"], header="id,kind,question"))
        (tmp_path / "w.csv").write_bytes("id,kind,question,author\n1,chat,سؤال,منى\n".encode("cp1256"))
        with pytest.raises(questions.QuestionsError, match="CSV UTF-8"):
            questions.load(tmp_path / "w.csv")

    def test_a_question_may_hold_a_comma_and_a_line_break(self, tmp_path) -> None:
        path = _write(tmp_path / "q.csv", ['1,writing,"ظبط الرسالة دي:\nأهلا، عامل إيه؟",منى'])
        assert questions.load(path)[0].text == "ظبط الرسالة دي:\nأهلا، عامل إيه؟"


def _reply(text: str = "إجابة كويسة", tokens: int = 100, finish: str = "stop") -> dict:
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 150, "completion_tokens": tokens}}


class TestAsking:
    def test_the_four_models_get_auras_own_words(self, setup) -> None:
        from aura_core.prompts.library import _CORE_IDENTITY

        assert setup.system == re.sub(r"\{\{[#/]arabic_reply\}\}", "", _CORE_IDENTITY)
        assert [m.model for m in setup.models] == [
            "openai/gpt-oss-120b", "google/gemma-4-31b-it", "meta/muse-glimmer-30b", "qwen/qwen3.8-27b"]

    def test_three_hundred_questions_fit_in_five_dollars(self, setup) -> None:
        many = [questions.Question(str(i), "chat", "س" * 150, "mona") for i in range(300)]
        assert sum(ask.worst_total(setup, many).values()) < 5

    def test_nothing_is_sent_when_the_worst_case_is_over_the_limit(self, setup, ten, tmp_path) -> None:
        def post(*_):
            raise AssertionError("sent")

        with pytest.raises(ask.AskError, match="Nothing was sent"):
            ask.ask_all(setup, ten, tmp_path / "a.jsonl", max_usd=0.01, environ=KEYS, post=post)
        with pytest.raises(ask.AskError, match="BLIND_TEST_GROQ_KEY"):
            ask.ask_all(setup, ten, tmp_path / "a.jsonl", max_usd=5, environ={}, post=post)
        assert not (tmp_path / "a.jsonl").exists()

    def test_the_command_sends_nothing_without_a_limit(self, tmp_path) -> None:
        done = subprocess.run(
            [sys.executable, str(KIT / "blind_test.py"), "--work", str(tmp_path / "w"), "ask",
             str(KIT / "questions.example.csv"), "--count", "10"], capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        assert "Nothing was sent" in done.stdout and not (tmp_path / "w").exists()

    def test_every_model_answers_every_question_once_and_a_second_run_asks_nothing(self, setup, ten, tmp_path) -> None:
        sent = []

        def post(model, key, body):
            sent.append((model.id, body["messages"][1]["content"]))
            assert key == KEYS[model.key_env]
            return _reply()

        out = tmp_path / "a.jsonl"
        for _ in range(2):
            rows = ask.ask_all(setup, ten, out, max_usd=5, environ=KEYS, post=post, say=lambda _: None)
        assert len(sent) == len(set(sent)) == 40 and len(rows) == 40
        assert rows == ask.read_rows(out)
        assert not any(secret in out.read_text(encoding="utf-8") for secret in KEYS.values())
        today = next(r for r in rows if r["model"] == "today")
        assert today["usd"] == pytest.approx((150 * 0.33 + 100 * 0.71) / 1e6)

    def test_openrouter_may_only_use_companies_that_keep_nothing_at_the_listed_price(self, setup, ten) -> None:
        bodies = {m.id: ask.request_body(setup, m, ten[0]) for m in setup.models}
        assert "provider" not in bodies["today"]
        assert bodies["muse"]["provider"] == {
            "data_collection": "deny", "max_price": {"prompt": 0.44, "completion": 1.9}}

    def test_failures_are_tried_again_written_down_and_counted(self, setup, ten, tmp_path) -> None:
        calls: dict[str, int] = {}

        def post(model, key, body):
            calls[model.id] = calls.get(model.id, 0) + 1
            if model.id == "gemma" and calls["gemma"] == 1:
                raise TimeoutError
            if model.id == "muse":
                return _reply("  ", tokens=2048)
            return _reply()

        waits: list[float] = []
        rows = ask.ask_all(setup, ten[:1], tmp_path / "a.jsonl", max_usd=5, environ=KEYS, post=post,
                           sleep=waits.append, say=lambda _: None)
        by_id = {r["model"]: r for r in rows}
        assert calls == {"today": 1, "gemma": 2, "muse": ask.ATTEMPTS, "qwen": 1}
        assert by_id["gemma"]["answer"] and by_id["muse"]["error"] == "an empty answer"
        gemma = next(m for m in setup.models if m.id == "gemma")
        assert by_id["gemma"]["usd"] > ask.worst_cost(setup, gemma, ten[0])  # the lost try is counted too
        assert by_id["muse"]["usd"] == pytest.approx(ask.ATTEMPTS * (150 * 0.44 + 2048 * 1.9) / 1e6)
        assert sum(rows_["usd"] for rows_ in rows) < 5

    def test_retries_cannot_pass_the_limit(self, setup, ten, tmp_path) -> None:
        limit = sum(ask.worst_total(setup, ten[:2]).values())

        def post(*_):
            raise TimeoutError

        rows = ask.ask_all(setup, ten[:2], tmp_path / "a.jsonl", max_usd=limit, environ=KEYS, post=post,
                           sleep=lambda _: None, say=lambda _: None)
        assert sum(r["usd"] for r in rows) <= limit + 1e-9
        assert any(r["error"] == "your limit was reached" for r in rows)

    def test_a_changed_question_needs_a_new_folder(self, setup, ten, tmp_path) -> None:
        out = tmp_path / "a.jsonl"
        ask.ask_all(setup, ten[:1], out, max_usd=5, environ=KEYS, post=lambda *_: _reply(), say=lambda _: None)
        with pytest.raises(ask.AskError, match="was changed"):
            ask.ask_all(setup, [replace(ten[0], text="سؤال تاني خالص")], out, max_usd=5, environ=KEYS)

    def test_a_plain_http_address_is_refused(self, tmp_path) -> None:
        raw = json.loads((KIT / "models.json").read_text(encoding="utf-8"))
        raw["providers"]["groq"]["base_url"] = "http://api.example.com/v1"
        (tmp_path / "models.json").write_text(json.dumps(raw), encoding="utf-8")
        (tmp_path / "system_prompt.txt").write_text("x", encoding="utf-8")
        with pytest.raises(ask.AskError, match="https"):
            ask.load_setup(tmp_path)

    def test_the_real_request_and_a_redirect_that_is_not_followed(self, setup, ten, tmp_path) -> None:
        seen: list[tuple[str, str, dict]] = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, self.headers["Authorization"], body))
                if body["model"] == "moved":
                    self.send_response(302)
                    self.send_header("Location", "/elsewhere")
                    self.end_headers()
                    return
                data = json.dumps(_reply()).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                seen.append((self.path, self.headers.get("Authorization", ""), {}))
                self.send_error(500)

            def log_message(self, *_) -> None:
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/v1"
            models = (replace(setup.models[0], base_url=url), replace(setup.models[1], base_url=url, model="moved"))
            rows = ask.ask_all(replace(setup, models=models), ten[:1], tmp_path / "a.jsonl", max_usd=5, environ=KEYS,
                               sleep=lambda _: None, say=lambda _: None)
        finally:
            server.shutdown()
            server.server_close()
        by_id = {r["model"]: r for r in rows}
        assert by_id["today"]["answer"] == "إجابة كويسة"
        assert "HTTP 302" in by_id["gemma"]["error"]
        assert {path for path, _, _ in seen} == {"/v1/chat/completions"}
        assert ("Bearer groq-secret" in {auth for _, auth, _ in seen})


def _rows(setup: ask.Setup, count: int = 40) -> list[dict]:
    return [{"model": m.id, "question": f"q{i}", "text": f"سؤال رقم {i}", "answer": f"إجابة {hash((m.id, i)) % 10**9}",
             "cut": False, "usd": 0.001, "seconds": 1.0} for i in range(count) for m in setup.models]


def _data(html: str) -> dict:
    return json.loads(re.search(r"const DATA = (.*);\n", html).group(1))


class TestThePage:
    def test_it_never_says_which_model_wrote_what(self, setup) -> None:
        html, _ = page.build(setup, _rows(setup), "mona", TEMPLATE, seed="s")
        for m in setup.models:
            assert m.name not in html and m.model not in html and f'"{m.id}"' not in html
        assert set(_data(html)) == {"page", "scorer", "items"}
        assert set(_data(html)["items"][0]) == {"n", "q", "a", "b"}

    def test_the_key_opens_it_and_the_sides_are_mixed(self, setup) -> None:
        rows = _rows(setup)
        answers = {(r["model"], r["question"]): r["answer"] for r in rows}
        html, key = page.build(setup, rows, "mona", TEMPLATE, seed="s")
        items = _data(html)["items"]
        assert len(items) == 120 and {(k["question"], k["rival"]) for k in key["items"].values()} == {
            (f"q{i}", m) for i in range(40) for m in ("gemma", "muse", "qwen")}
        for item in items:
            k = key["items"][item["n"]]
            other = "b" if k["today"] == "a" else "a"
            assert item[k["today"]] == answers["today", k["question"]]
            assert item[other] == answers[k["rival"], k["question"]]
        assert 40 <= sum(k["today"] == "a" for k in key["items"].values()) <= 80

    def test_each_round_shows_every_question_once_with_the_models_spread(self, setup) -> None:
        _, key = page.build(setup, _rows(setup), "mona", TEMPLATE, seed="s")
        first = [key["items"][str(n)] for n in range(1, 41)]
        assert len({k["question"] for k in first}) == 40
        assert {k["rival"] for k in first} == {"gemma", "muse", "qwen"}

    def test_two_people_get_two_orders(self, setup, tmp_path) -> None:
        page.write(tmp_path, setup, _rows(setup), ["mona", "omar"], TEMPLATE)
        keys = json.loads((tmp_path / "key.json").read_text(encoding="utf-8"))
        assert keys["mona"]["items"] != keys["omar"]["items"] and keys["mona"]["page"] != keys["omar"]["page"]
        with pytest.raises(ask.AskError, match="already has a page"):
            page.write(tmp_path, setup, _rows(setup), ["mona"], TEMPLATE)

    def test_an_answer_cannot_break_out_of_the_page(self, setup) -> None:
        rows = _rows(setup, 1)
        rows[0]["answer"] = "</script><script>alert(1)</script><img src=x onerror=alert(1)>\u2028"
        html, _ = page.build(setup, rows, "mona", TEMPLATE, seed="s")
        assert html.count("</script>") == TEMPLATE.count("</script>") == 1
        assert any(rows[0]["answer"] in (i["a"], i["b"]) for i in _data(html)["items"])

    def test_a_question_one_model_missed_is_left_out_for_all(self, setup) -> None:
        rows = _rows(setup, 3)
        next(r for r in rows if r["model"] == "muse" and r["question"] == "q1")["answer"] = ""
        pairs, left_out = page.pair_up(setup, rows)
        assert left_out == ["q1"] and len(pairs) == 6

    def test_an_answer_that_names_its_maker_is_pointed_out(self, setup) -> None:
        rows = _rows(setup, 2)
        rows[3]["answer"] = "أنا Qwen من شركة Alibaba"
        assert page.names_a_maker(rows) == ["q0 (qwen)"]


def _score(key: dict, prefer) -> dict:
    """What a scorer's file holds when ``prefer(question, rival)`` says today, rival, same or bad."""
    out = {}
    for number, item in key["items"].items():
        choice, flags = prefer(item["question"], item["rival"])
        other = "b" if item["today"] == "a" else "a"
        out[number] = {"pick": {"today": item["today"], "rival": other}.get(choice, choice), item["today"]: flags, other: []}
    return {"scorer": key["scorer"], "page": key["page"], "choices": out}


class TestTheResult:
    def _run(self, setup, tmp_path, *preferences, count: int = 300):
        rows = _rows(setup, count)
        names = ["mona", "omar", "sara"][: len(preferences)]
        page.write(tmp_path, setup, rows, names, TEMPLATE)
        keys = json.loads((tmp_path / "key.json").read_text(encoding="utf-8"))
        paths = []
        for name, prefer in zip(names, preferences):
            path = tmp_path / f"scores-{name}.json"
            path.write_text(json.dumps(_score(keys[name], prefer)), encoding="utf-8")
            paths.append(path)
        worked = result.work_out(setup, keys, result.read_scores(paths, keys), rows)
        return worked, result.report(setup, worked, [])

    @staticmethod
    def _wins(rival: str, of_100: int, faults_of_100: int):
        def prefer(question: str, other: str):
            n = int(question[1:]) % 100
            flags = ["unnatural"] if n < faults_of_100 else []
            return ("rival" if other == rival and n < of_100 or other != rival and n < 45 else "today"), flags
        return prefer

    def test_a_model_people_prefer_is_a_switch(self, setup, tmp_path) -> None:
        scorer = self._wins("gemma", 60, 50)
        worked, text = self._run(setup, tmp_path, scorer, scorer)
        assert (worked["verdict"], worked["model"]) == ("switch", "gemma")
        assert next(m for m in worked["models"] if m["id"] == "gemma")["share"] == pytest.approx(0.6)
        assert "Switch: people prefer Gemma 4 31B" in text

    def test_a_good_enough_model_is_a_stop(self, setup, tmp_path) -> None:
        scorer = self._wins("gemma", 50, 19)
        assert self._run(setup, tmp_path, scorer, scorer)[0]["verdict"] == "stop"

    def test_a_gap_goes_on_with_a_model_whose_trained_version_can_be_served(self, setup, tmp_path) -> None:
        scorer = self._wins("gemma", 54, 20)
        worked, _ = self._run(setup, tmp_path, scorer, scorer)
        assert worked["verdict"] == "go_on" and worked["model"] in ("muse", "qwen")

    def test_a_small_lead_on_few_choices_is_not_a_win(self, setup, tmp_path) -> None:
        scorer = self._wins("gemma", 58, 50)
        worked, text = self._run(setup, tmp_path, scorer, scorer, count=100)
        assert worked["verdict"] == "go_on"
        assert "fewer than 200 clear choices" in text

    def test_one_person_or_a_half_done_page_decides_nothing(self, setup, tmp_path) -> None:
        scorer = self._wins("gemma", 90, 50)
        worked, text = self._run(setup, tmp_path, scorer, count=40)
        assert worked["verdict"] == "unfinished" and "Not finished yet" in text

    def test_a_page_nobody_sent_back_is_still_to_score(self, setup, tmp_path) -> None:
        rows = _rows(setup, 5)
        page.write(tmp_path, setup, rows, ["mona", "omar", "sara"], TEMPLATE)
        keys = json.loads((tmp_path / "key.json").read_text(encoding="utf-8"))
        scores = {n: _score(keys[n], lambda *_: ("rival", []))["choices"] for n in ("mona", "omar")}
        worked = result.work_out(setup, keys, scores, rows)
        assert worked["still_to_score"] == {"sara": 15} and worked["verdict"] == "unfinished"

    def test_one_question_is_one_vote_and_a_split_is_not_a_choice(self, setup, tmp_path) -> None:
        always = lambda choice: lambda *_: (choice, [])  # noqa: E731
        worked, _ = self._run(setup, tmp_path, always("rival"), always("today"), count=30)
        assert all((m["clear"], m["split"]) == (0, 30) for m in worked["models"])
        assert worked["agreement"] == 0

    def test_two_of_three_people_decide(self, setup, tmp_path) -> None:
        always = lambda choice: lambda *_: (choice, [])  # noqa: E731
        worked, _ = self._run(setup, tmp_path, always("rival"), always("rival"), always("today"), count=30)
        assert all(m["better"] == 30 for m in worked["models"])

    def test_both_bad_counts_against_today(self, setup, tmp_path) -> None:
        worked, _ = self._run(setup, tmp_path, lambda *_: ("bad", []), lambda *_: ("bad", []), count=30)
        assert worked["fault_share"]["today"] == 1 and worked["verdict"] == "go_on"

    def test_a_file_from_another_test_is_refused(self, setup, tmp_path) -> None:
        _, key = page.build(setup, _rows(setup, 2), "mona", TEMPLATE, seed="one")
        _, other = page.build(setup, _rows(setup, 2), "mona", TEMPLATE, seed="two")
        path = tmp_path / "scores-mona.json"
        path.write_text(json.dumps(_score(other, lambda *_: ("same", []))), encoding="utf-8")
        with pytest.raises(ask.AskError, match="another test"):
            result.read_scores([path], {"mona": key})

    def test_the_mark_is_above_what_luck_gives(self) -> None:
        assert result.by_luck(171, 300) < result.LUCK  # 57 of 100
        assert result.by_luck(138, 250) > result.LUCK  # 55 of 100
        assert result.by_luck(0, 0) == 1.0 and result.by_luck(1, 1) == 0.5
        rng = random.Random(7)
        lucky = sum(sum(rng.random() < 0.5 for _ in range(250)) >= 143 for _ in range(2000)) / 2000
        assert lucky < result.LUCK


def test_the_whole_way_from_the_command_line(tmp_path, monkeypatch, capsys) -> None:
    import blind_test

    monkeypatch.setattr(ask, "_post", None)
    real = ask.ask_all
    monkeypatch.setattr(ask, "ask_all", lambda *a, **kw: real(*a, **kw, environ=KEYS, post=lambda *_: _reply()))
    work = ["--work", str(tmp_path)]
    assert blind_test.main([*work, "ask", str(KIT / "questions.example.csv"), "--count", "10", "--max-usd", "1"]) == 0
    assert blind_test.main([*work, "page", "mona", "omar"]) == 0
    keys = json.loads((tmp_path / "key.json").read_text(encoding="utf-8"))
    for name in ("mona", "omar"):
        scores = json.dumps(_score(keys[name], lambda *_: ("today", [])))
        (tmp_path / f"scores-{name}.json").write_text(scores, encoding="utf-8")
    assert blind_test.main([*work, "result", *(str(tmp_path / f"scores-{n}.json") for n in ("mona", "omar"))]) == 0
    assert "Stop here" in capsys.readouterr().out
    assert blind_test.main([*work, "result", str(tmp_path / "missing.json")]) == 2


def test_the_questions_answers_and_scores_stay_out_of_the_repository() -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "questions.csv", "work/key.json", "scores-mona.json", "questions.example.csv"],
        cwd=KIT, capture_output=True, text=True)
    if ignored.returncode > 1:
        pytest.skip("not a git checkout")
    assert ignored.stdout.split() == ["questions.csv", "work/key.json", "scores-mona.json"]
