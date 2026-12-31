"""Ask every model every question, and never spend more than the person allowed.

Nothing is sent until the caller passes a limit in dollars that covers the worst case. The keys are
the owner's own, read from the environment, never printed and never written down.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

from .questions import Question

ATTEMPTS = 4
_RETRY = {408, 409, 429, 500, 502, 503, 504, 529}


class AskError(Exception):
    """Said to the person as it stands."""


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    model: str
    base_url: str
    key_env: str
    input_usd: float
    output_usd: float
    extra: Mapping[str, Any] = field(default_factory=dict)
    today: bool = False
    trainable: bool = False
    openrouter: bool = False


@dataclass(frozen=True)
class Setup:
    models: tuple[Model, ...]
    max_tokens: int
    temperature: float
    system: str


def load_setup(folder: Path) -> Setup:
    raw = json.loads((folder / "models.json").read_text(encoding="utf-8"))
    models = []
    for row in raw["models"]:
        provider = raw["providers"][row["provider"]]
        url = urlsplit(provider["base_url"])
        if url.scheme != "https" and url.hostname not in ("127.0.0.1", "localhost"):
            raise AskError(f"{row['provider']}: the address must start with https, or the key could be read on the way")
        models.append(Model(
            id=row["id"], name=row["name"], model=row["model"], base_url=provider["base_url"].rstrip("/"),
            key_env=provider["key_env"], input_usd=float(row["usd_per_million"]["input"]),
            output_usd=float(row["usd_per_million"]["output"]), extra=row.get("extra", {}),
            today=bool(row.get("today")), trainable=bool(row.get("trained_version_can_be_served")),
            openrouter=row["provider"] == "openrouter",
        ))
    if [m.today for m in models].count(True) != 1 or len({m.id for m in models}) != len(models) or len(models) < 2:
        raise AskError("models.json needs one model marked today, at least one other, and no id twice")
    return Setup(tuple(models), int(raw["max_tokens"]), float(raw["temperature"]),
                 (folder / "system_prompt.txt").read_text(encoding="utf-8").strip())


def worst_cost(setup: Setup, model: Model, question: Question) -> float:
    """The most one attempt can cost: a token per character in, and a reply of the full length out."""
    sent = len(setup.system) + len(question.text) + 50
    return (sent * model.input_usd + setup.max_tokens * model.output_usd) / 1e6


def worst_total(setup: Setup, questions: list[Question]) -> dict[str, float]:
    return {m.id: sum(worst_cost(setup, m, q) for q in questions) for m in setup.models}


def request_body(setup: Setup, model: Model, question: Question) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model.model,
        "messages": [{"role": "system", "content": setup.system}, {"role": "user", "content": question.text}],
        "max_tokens": setup.max_tokens,
        "temperature": setup.temperature,
        **model.extra,
    }
    if model.openrouter:
        # Only companies that say they do not keep the text, and never above the price in models.json.
        body["provider"] = {
            "data_collection": "deny",
            "max_price": {"prompt": model.input_usd, "completion": model.output_usd},
        }
    return body


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # the key goes to one address only
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _post(model: Model, key: str, body: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"{model.base_url}/chat/completions", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "blind-test/1"},
    )
    with _OPENER.open(request, timeout=120) as response:
        return json.loads(response.read())


class _Budget:
    """Reserves the worst case before each attempt, then replaces it with what the attempt cost."""

    def __init__(self, limit: float, spent: float) -> None:
        self._limit, self.spent, self._held, self._lock = limit, spent, 0.0, threading.Lock()

    def reserve(self, amount: float) -> bool:
        with self._lock:
            if self.spent + self._held + amount > self._limit:
                return False
            self._held += amount
            return True

    def settle(self, reserved: float, cost: float) -> None:
        with self._lock:
            self._held -= reserved
            self.spent += cost


def read_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def ask_all(
    setup: Setup, questions: list[Question], out: Path, *, max_usd: float,
    environ: Mapping[str, str] = os.environ, post: Callable[..., dict[str, Any]] = _post,
    sleep: Callable[[float], None] = time.sleep, say: Callable[[str], None] = print,
) -> list[dict[str, Any]]:
    """Fill ``out`` (one JSON line per answer). Safe to stop and run again: what is there is not asked again."""
    missing = sorted({m.key_env for m in setup.models if not environ.get(m.key_env)})
    if missing:
        raise AskError(f"set the key(s) first: {', '.join(missing)}")
    rows = read_rows(out)
    texts = {q.id: q.text for q in questions}
    if any(texts.get(r["question"], r["text"]) != r["text"] for r in rows):
        raise AskError(f"a question was changed after {out.name} was started; use a new folder")
    done = {(r["model"], r["question"]) for r in rows if r.get("answer")}
    todo = [(m, q) for m in setup.models for q in questions if (m.id, q.id) not in done]
    # A failed attempt may still have been charged, so its worst case stays counted across runs.
    spent = sum(r["usd"] for r in rows)
    worst = sum(worst_cost(setup, m, q) for m, q in todo)
    if spent + worst > max_usd:
        raise AskError(f"this can cost up to ${spent + worst:.2f}, and your limit is ${max_usd:.2f}. Nothing was sent.")
    budget, lock = _Budget(max_usd, spent), threading.Lock()
    out.parent.mkdir(parents=True, exist_ok=True)

    def record(row: dict[str, Any]) -> None:
        with lock:
            rows.append(row)
            with out.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def one(model: Model, question: Question) -> None:
        reserve = worst_cost(setup, model, question)
        lost, reason = 0.0, "no answer"
        for attempt in range(ATTEMPTS):
            if not budget.reserve(reserve):
                reason = "your limit was reached"
                break
            started, wait = time.monotonic(), 2.0 * 2 ** attempt
            try:
                reply = post(model, environ[model.key_env], request_body(setup, model, question))
                choice = reply["choices"][0]
                answer = (choice["message"].get("content") or "").strip()
                usage = reply.get("usage") or {}
            except urllib.error.HTTPError as exc:
                budget.settle(reserve, 0.0)  # refused before it answered: not charged
                detail = exc.read(300).decode("utf-8", "replace") if exc.fp else ""
                reason = f"HTTP {exc.code} {detail}".replace(environ[model.key_env], "[key]").strip()
                if exc.code not in _RETRY:
                    break
                try:
                    wait = max(wait, min(120.0, float((exc.headers or {}).get("Retry-After") or 0)))
                except ValueError:
                    pass
            except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                budget.settle(reserve, reserve)  # it may have answered, so count it as charged
                lost, reason = lost + reserve, type(exc).__name__
            else:
                usd = (usage["prompt_tokens"] * model.input_usd + usage["completion_tokens"] * model.output_usd) / 1e6 \
                    if {"prompt_tokens", "completion_tokens"} <= usage.keys() else reserve
                budget.settle(reserve, usd)
                if answer:
                    record({"model": model.id, "question": question.id, "text": question.text, "answer": answer,
                            "cut": choice.get("finish_reason") == "length", "usd": usd + lost,
                            "seconds": round(time.monotonic() - started, 2)})
                    return
                lost, reason = lost + usd, "an empty answer"
            if attempt < ATTEMPTS - 1:
                sleep(wait)
        record({"model": model.id, "question": question.id, "text": question.text, "answer": "", "error": reason,
                "usd": lost, "seconds": 0.0})

    def one_model(model: Model) -> None:
        mine = [q for m, q in todo if m is model]
        for index, question in enumerate(mine, 1):
            one(model, question)
            if index % 25 == 0 or index == len(mine):
                say(f"{model.name}: {index} of {len(mine)}, ${budget.spent:.2f} spent in all")

    with ThreadPoolExecutor(max_workers=len(setup.models)) as pool:
        for finished in [pool.submit(one_model, m) for m in setup.models]:
            finished.result()
    return rows
