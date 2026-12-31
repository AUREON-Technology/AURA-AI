"""The scoring page: one file, opened in a browser, that never says which model wrote what.

Every rival is compared with today's model on every question. ``key.json`` holds which side is which;
the page holds only numbers, and the person who scores should never be given the key.
"""

from __future__ import annotations

import json
import random
import re
import secrets
from pathlib import Path
from typing import Any

from .ask import AskError, Setup

_NAMES_A_MAKER = re.compile(
    r"gpt|openai|gemma|google deepmind|qwen|alibaba|muse glimmer|\bmeta ai\b|جوجل ديب|أوبن ?إيه|اوبن ?اي|علي ?بابا", re.I)


def pair_up(setup: Setup, rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Every (question, rival) both sides answered, and the ids of the questions left out."""
    answers = {(r["model"], r["question"]): r for r in rows if r.get("answer")}
    texts = {r["question"]: r["text"] for r in rows}
    today = next(m for m in setup.models if m.today)
    rivals = [m for m in setup.models if not m.today]
    # A question one model could not answer is left out for all, so every rival sits the same test.
    whole = [q for q in texts if all((m.id, q) in answers for m in setup.models)]
    pairs = [{"question": q, "text": texts[q], "rival": m.id, "today": answers[today.id, q]["answer"],
              "other": answers[m.id, q]["answer"]} for q in whole for m in rivals]
    return pairs, [q for q in texts if q not in set(whole)]


def names_a_maker(rows: list[dict[str, Any]]) -> list[str]:
    """Answers that may give their model away. The person decides whether to reword the question."""
    return [f"{r['question']} ({r['model']})" for r in rows
            if r.get("answer") and _NAMES_A_MAKER.search(r["answer"]) and not _NAMES_A_MAKER.search(r["text"])]


def build(setup: Setup, rows: list[dict[str, Any]], scorer: str, template: str, seed: str | None = None,
          ) -> tuple[str, dict[str, Any]]:
    """The page for one scorer, and the key that goes with it."""
    if not re.fullmatch(r"[a-z0-9]{1,20}", scorer):
        raise AskError("a scorer's name is 1 to 20 small English letters or digits, like mona")
    pairs, _ = pair_up(setup, rows)
    if not pairs:
        raise AskError("no question has an answer from every model yet")
    seed = seed or secrets.token_hex(8)
    dice = random.Random(seed)
    rivals = sorted({p["rival"] for p in pairs})
    # Rounds: each round holds every question once, so the same question is far from its other showings
    # and a scorer who stops early has still seen every model equally often.
    by_question: dict[str, list[dict[str, Any]]] = {}
    for p in pairs:
        by_question.setdefault(p["question"], []).append(p)
    for group in by_question.values():
        dice.shuffle(group)
    items, key = [], {}
    for turn in range(len(rivals)):
        for question in dice.sample(sorted(by_question), len(by_question)):
            p = by_question[question][turn]
            number, today_first = str(len(items) + 1), dice.random() < 0.5
            sides = [p["today"], p["other"]] if today_first else [p["other"], p["today"]]
            items.append({"n": number, "q": p["text"], "a": sides[0], "b": sides[1]})
            key[number] = {"question": question, "rival": p["rival"], "today": "a" if today_first else "b"}
    page_id = f"{scorer}-{seed[:12]}"
    data = json.dumps({"page": page_id, "scorer": scorer, "items": items}, ensure_ascii=False)
    # "<" is escaped so that no answer can close the script tag it sits in.
    html = template.replace("/*DATA*/null", data.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    return html, {"page": page_id, "scorer": scorer, "seed": seed, "items": key}


def write(folder: Path, setup: Setup, rows: list[dict[str, Any]], scorers: list[str], template: str) -> list[Path]:
    key_path = folder / "key.json"
    keys = json.loads(key_path.read_text(encoding="utf-8")) if key_path.exists() else {}
    made = []
    for scorer in scorers:
        if scorer in keys:
            raise AskError(f"{scorer} already has a page; a new one would not match the scores already given")
        html, keys[scorer] = build(setup, rows, scorer, template)
        path = folder / f"scoring-{scorer}.html"
        path.write_text(html, encoding="utf-8")
        made.append(path)
    key_path.write_text(json.dumps(keys, ensure_ascii=False, indent=1), encoding="utf-8")
    return made
