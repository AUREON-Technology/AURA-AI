"""Open the key, add up the choices, and apply the rules agreed before the test.

docs/plans/own-egyptian-model_plan.md, stage 1:

* **switch** when people prefer a rival in at least 57 of 100 clear choices;
* **stop** when no rival does and fewer than 1 in 5 of today's answers sound unnatural or wrong;
* **go on** to writing examples otherwise.

One question is one vote per rival, however many people scored it: the scorers' choices on the same
question are not independent, and counting them apart would make a lucky result look certain.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from math import comb
from pathlib import Path
from typing import Any

from .ask import AskError, Setup

WIN_SHARE = 0.57
FAULT_SHARE = 0.20
#: How often two equal models would give a share this high. 57 of 100 passes from about 200 clear choices.
LUCK = 0.025
PICKS = ("a", "b", "same", "bad")
FLAGS = ("wrong", "unnatural")
_ARABIC, _LATIN = re.compile(r"[\u0621-\u064a]"), re.compile(r"[A-Za-z]")


def by_luck(wins: int, clear: int) -> float:
    """The chance that a tie between two models gives at least ``wins`` of ``clear`` choices."""
    return sum(comb(clear, k) for k in range(wins, clear + 1)) / 2 ** clear if clear else 1.0


def read_scores(paths: list[Path], keys: dict[str, Any]) -> dict[str, dict[str, Any]]:
    scores: dict[str, dict[str, Any]] = {}
    for path in paths:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            scorer, page, choices = raw["scorer"], raw["page"], raw["choices"]
        except (ValueError, KeyError, TypeError) as exc:
            raise AskError(f"{path.name} is not a scores file from the scoring page") from exc
        if scorer not in keys or keys[scorer]["page"] != page:
            raise AskError(f"{path.name} belongs to another test's page")
        if scorer in scores:
            raise AskError(f"two files from {scorer}; keep only the newest")
        for number, choice in choices.items():
            if number not in keys[scorer]["items"] or choice.get("pick") not in PICKS \
                    or any(flag not in FLAGS for side in "ab" for flag in choice.get(side, [])):
                raise AskError(f"{path.name}: item {number} is not a choice the page can make")
        scores[scorer] = choices
    return scores


def _vote(picks: list[str]) -> str:
    """The scorers' common choice, or ``none`` when no choice has more than half of them."""
    (pick, times), = Counter(picks).most_common(1)
    return pick if times * 2 > len(picks) else "none"


def work_out(setup: Setup, keys: dict[str, Any], scores: dict[str, dict[str, Any]], rows: list[dict[str, Any]],
             ) -> dict[str, Any]:
    today = next(m for m in setup.models if m.today)
    rivals = [m for m in setup.models if not m.today]
    picks: dict[tuple[str, str], list[str]] = {}
    shown: Counter[str] = Counter()
    faults: Counter[str] = Counter()
    kinds: dict[str, Counter[str]] = {m.id: Counter() for m in setup.models}
    left = {name: len(key["items"]) - len(scores.get(name, {})) for name, key in keys.items()}
    for scorer, choices in scores.items():
        for number, choice in choices.items():
            item = keys[scorer]["items"][number]
            sides = {item["today"]: today.id, "b" if item["today"] == "a" else "a": item["rival"]}
            pick = choice["pick"]
            picks.setdefault((item["question"], item["rival"]), []).append(sides.get(pick, pick))
            for side, model in sides.items():
                flags = choice.get(side, [])
                shown[model] += 1
                faults[model] += bool(flags) or pick == "bad"
                kinds[model].update(flags)
    models = []
    for m in rivals:
        votes = Counter(_vote(p) for (_, rival), p in picks.items() if rival == m.id)
        wins, clear = votes[m.id], votes[m.id] + votes[today.id]
        share = wins / clear if clear else 0.0
        models.append({
            "id": m.id, "name": m.name, "better": wins, "today_better": votes[today.id], "clear": clear,
            "same": votes["same"], "both_bad": votes["bad"], "split": votes["none"], "share": share,
            "by_luck": by_luck(wins, clear), "wins": share >= WIN_SHARE and by_luck(wins, clear) <= LUCK,
            "trained_version_can_be_served": m.trainable,
        })
    together = [p for p in picks.values() if len(p) > 1]
    agree = sum(len(set(p)) == 1 for p in together) / len(together) if together else None
    fault_share = {m.id: faults[m.id] / shown[m.id] if shown[m.id] else None for m in setup.models}
    result: dict[str, Any] = {
        "models": models, "fault_share": fault_share, "flags": {k: dict(v) for k, v in kinds.items()},
        "scorers": len(scores), "still_to_score": {k: v for k, v in left.items() if v}, "agreement": agree,
        "answers": _answers(setup, rows), "usd": sum(r["usd"] for r in rows),
    }
    result["verdict"], result["model"] = _verdict(result, today.id)
    return result


def _verdict(result: dict[str, Any], today: str) -> tuple[str, str | None]:
    if result["scorers"] < 2 or result["still_to_score"]:
        return "unfinished", None
    ranked = sorted(result["models"], key=lambda m: m["share"], reverse=True)
    winner = next((m for m in ranked if m["wins"]), None)
    if winner:
        return "switch", winner["id"]
    if result["fault_share"][today] < FAULT_SHARE:
        return "stop", None
    base = next((m for m in ranked if m["trained_version_can_be_served"]), None)
    return "go_on", base["id"] if base else None


def _answers(setup: Setup, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """What can be counted without a person: answers in Arabic, answers cut short, time and cost."""
    out = {}
    for m in setup.models:
        mine = [r for r in rows if r["model"] == m.id and r.get("answer")]
        times = sorted(r["seconds"] for r in mine)
        out[m.id] = {
            "answered": len(mine), "cut": sum(bool(r["cut"]) for r in mine),
            "in_arabic": sum(len(_ARABIC.findall(r["answer"])) > len(_LATIN.findall(r["answer"])) for r in mine),
            "usual_seconds": times[len(times) // 2] if times else None,
            "usd": sum(r["usd"] for r in rows if r["model"] == m.id),
        }
    return out


def _of_100(share: float | None) -> str:
    return "not scored" if share is None else f"{share * 100:.0f} of 100"


def report(setup: Setup, result: dict[str, Any], left_out: list[str]) -> str:
    names = {m.id: m.name for m in setup.models}
    today = next(m for m in setup.models if m.today)
    verdict, chosen = result["verdict"], result["model"]
    head = {
        "unfinished": "Not finished yet: at least two people have to score every item before this says anything.",
        "switch": f"Switch: people prefer {names.get(chosen or '', '')}. AURA can use it with settings, and training may not be needed.",
        "stop": "Stop here: today's model is good enough, and no other model beats it.",
        "go_on": f"Go on to the examples, with {names.get(chosen or '', 'a model whose trained version can be served')} as the base.",
    }[verdict]
    lines = ["# Result of the blind test", "", head, "",
             "| Model | Preferred over today's | Clear choices | About the same | Both bad | Scorers split |",
             "|---|---|---|---|---|---|"]
    for m in sorted(result["models"], key=lambda m: m["share"], reverse=True):
        lines.append(f"| {m['name']} | {_of_100(m['share'] if m['clear'] else None)} | {m['clear']} | {m['same']} "
                     f"| {m['both_bad']} | {m['split']} |")
    lines += ["", "| Model | Answers marked wrong or unnatural | In Arabic | Cut short | Usual time | Cost |",
              "|---|---|---|---|---|---|"]
    for m in setup.models:
        a = result["answers"][m.id]
        seconds = "none" if a["usual_seconds"] is None else f"{a['usual_seconds']:.1f} s"
        lines.append(f"| {m.name} | {_of_100(result['fault_share'][m.id])} | {a['in_arabic']} of {a['answered']} "
                     f"| {a['cut']} | {seconds} | ${a['usd']:.2f} |")
    lines += ["", "## The rules, set before the test", "",
              f"- A model wins with at least {WIN_SHARE * 100:.0f} of 100 clear choices, when two equal models would do "
              f"that by luck in at most {LUCK * 1000:.0f} of 1,000 tests.",
              f"- Today's model is good enough below {FAULT_SHARE * 100:.0f} of 100 answers marked wrong or unnatural. "
              f"It has {_of_100(result['fault_share'][today.id])}.",
              "- One question is one vote. When the scorers have no common choice, it is not a clear choice."]
    notes = []
    if result["still_to_score"]:
        notes.append("Still to score: " + ", ".join(f"{k} {v} items" for k, v in result["still_to_score"].items()) + ".")
    if result["agreement"] is not None:
        notes.append(f"The scorers made the same choice on {_of_100(result['agreement'])} items"
                     + (". That is low, so read the result with care." if result["agreement"] < 0.4 else "."))
    if left_out:
        notes.append(f"{len(left_out)} question(s) were left out for every model, because one of them gave no answer: "
                     + ", ".join(left_out[:20]) + ("..." if len(left_out) > 20 else "") + ".")
    if verdict != "unfinished" and any(m["clear"] < 200 for m in result["models"]):
        notes.append("Some model had fewer than 200 clear choices, so it needed more than 57 of 100 to win.")
    if verdict == "switch" and not next(m for m in result["models"] if m["id"] == chosen)["trained_version_can_be_served"]:
        notes.append("A trained version of this model has no pay-per-use home that the plan found.")
    return "\n".join(lines + (["", "## Read this too", "", *(f"- {n}" for n in notes)] if notes else [])) + "\n"
