#!/usr/bin/env python3
"""The blind test, one step at a time. README.md says who does what.

    python blind_test.py check  questions.csv
    python blind_test.py ask    questions.csv            # says what it can cost; sends nothing
    python blind_test.py ask    questions.csv --max-usd 5
    python blind_test.py page   mona omar
    python blind_test.py result scores-mona.json scores-omar.json

Python 3.10 or newer and nothing else. Everything it makes goes to the folder work/ (--work changes it).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from blindtest import ask, page, questions, result  # noqa: E402


def _questions(args: argparse.Namespace) -> list[questions.Question] | None:
    loaded = questions.load(args.questions)
    found = questions.problems(loaded, count=args.count)
    if found:
        print(f"{len(found)} thing(s) to fix in {args.questions.name}:")
        print("\n".join(f"- {line}" for line in found))
        return None
    print(f"{len(loaded)} questions by {len({q.author for q in loaded})} people. Nothing to fix.")
    return loaded


def _check(args: argparse.Namespace) -> int:
    return 1 if _questions(args) is None else 0


def _ask(args: argparse.Namespace) -> int:
    loaded = _questions(args)
    if loaded is None:
        return 1
    setup, out = ask.load_setup(args.setup), args.work / "answers.jsonl"
    worst = ask.worst_total(setup, loaded)
    print("The most this can cost, if every answer were as long as allowed:")
    for m in setup.models:
        print(f"- {m.name}: ${worst[m.id]:.2f}")
    print(f"- All together: ${sum(worst.values()):.2f}. Real answers are shorter, so expect less.")
    if args.max_usd is None:
        print("Nothing was sent. To send the questions, add --max-usd and the most you allow, in dollars.")
        return 0
    rows = ask.ask_all(setup, loaded, out, max_usd=args.max_usd)
    answered = {(r["model"], r["question"]) for r in rows if r.get("answer")}
    failed = {(r["model"], r["question"]): r["error"] for r in rows if not r.get("answer")}
    unanswered = {k: v for k, v in failed.items() if k not in answered}
    print(f"{len(answered)} answers in {out}. Counted cost: ${sum(r['usd'] for r in rows):.2f}.")
    for (model, question), error in list(unanswered.items())[:10]:
        print(f"- no answer from {model} to question {question}: {error}")
    if unanswered:
        print(f"{len(unanswered)} answers are missing. Run the same command again to ask only for those.")
    given_away = page.names_a_maker(rows)
    if given_away:
        print("These answers may name their model. Read them before you make the page: " + ", ".join(given_away))
    return 1 if unanswered else 0


def _page(args: argparse.Namespace) -> int:
    setup, rows = ask.load_setup(args.setup), ask.read_rows(args.work / "answers.jsonl")
    made = page.write(args.work, setup, rows, args.scorers, (HERE / "scoring_page.html").read_text(encoding="utf-8"))
    pairs, left_out = page.pair_up(setup, rows)
    print(f"{len(pairs)} comparisons for each person" + (f"; {len(left_out)} question(s) left out." if left_out else "."))
    for path in made:
        print(f"- send {path} to its scorer")
    print(f"Keep {args.work / 'key.json'} and answers.jsonl to yourself: they say which model wrote what.")
    return 0


def _result(args: argparse.Namespace) -> int:
    setup, rows = ask.load_setup(args.setup), ask.read_rows(args.work / "answers.jsonl")
    key_path = args.work / "key.json"
    if not key_path.exists():
        raise ask.AskError(f"{key_path} is missing; it is made with the scoring pages")
    keys = json.loads(key_path.read_text(encoding="utf-8"))
    worked = result.work_out(setup, keys, result.read_scores(args.scores, keys), rows)
    text = result.report(setup, worked, page.pair_up(setup, rows)[1])
    (args.work / "result.md").write_text(text, encoding="utf-8")
    (args.work / "result.json").write_text(json.dumps(worked, ensure_ascii=False, indent=1), encoding="utf-8")
    print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path, default=HERE / "work", help="where answers, pages and the result go")
    parser.add_argument("--setup", type=Path, default=HERE, help="the folder with models.json and system_prompt.txt")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("check", _check), ("ask", _ask)):
        command = commands.add_parser(name)
        command.add_argument("questions", type=Path)
        command.add_argument("--count", type=int, default=300, help="how many questions there should be")
        command.set_defaults(run=run)
        if name == "ask":
            command.add_argument("--max-usd", type=float, help="the most to spend; without it nothing is sent")
    command = commands.add_parser("page")
    command.add_argument("scorers", nargs="+", help="one short name for each person who scores")
    command.set_defaults(run=_page)
    command = commands.add_parser("result")
    command.add_argument("scores", nargs="+", type=Path)
    command.set_defaults(run=_result)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (ask.AskError, questions.QuestionsError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"Stopped: there is no file {exc.filename}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
