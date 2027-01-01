"""Every process logs JSON lines with their real level, on stdout (system care plan, 2027-01-01).

Railway labels whatever a process writes to stderr "error". Uvicorn's own lines, Celery's and nginx's
notices all went there, so a week held 58,856 "errors" and no failure among them.
"""

from __future__ import annotations

import io
import json
import logging
import logging.config
from pathlib import Path

import pytest

from aura_core.observability.logging import ContentRedactingFilter, JsonFormatter

BACKEND = Path(__file__).resolve().parents[2]
CONFIG = BACKEND / "uvicorn-logging.json"


@pytest.fixture
def clean_logging():
    """Put the root logger and uvicorn's loggers back as the session had them."""
    names = ("", "uvicorn", "uvicorn.error", "uvicorn.access")
    saved = {n: (logging.getLogger(n).handlers[:], logging.getLogger(n).level, logging.getLogger(n).propagate)
             for n in names}
    yield
    for name, (handlers, level, propagate) in saved.items():
        logger = logging.getLogger(name)
        logger.handlers[:], logger.propagate = handlers, propagate
        logger.setLevel(level)


def _line(record: logging.LogRecord) -> dict:
    ContentRedactingFilter().filter(record)
    return json.loads(JsonFormatter().format(record))


def _record(name: str, level: int, message: str, **extra) -> logging.LogRecord:
    return logging.getLogger(name).makeRecord(name, level, "f.py", 1, message, (), None, extra=extra)


def test_the_image_starts_uvicorn_with_the_file() -> None:
    command = next(x for x in (BACKEND / "Dockerfile").read_text().splitlines() if x.startswith("CMD"))
    assert "--log-config uvicorn-logging.json" in command
    assert CONFIG.exists()


def test_uvicorn_writes_its_lines_as_json_with_their_level(clean_logging, monkeypatch) -> None:
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    logging.config.dictConfig(json.loads(CONFIG.read_text()))
    logging.getLogger("uvicorn.error").info("Application startup complete.", extra={"color_message": "x"})
    logging.getLogger("uvicorn.error").error("Exception in ASGI application")
    lines = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [(x["level"], x["message"]) for x in lines] == [
        ("INFO", "Application startup complete."), ("ERROR", "Exception in ASGI application"),
    ]
    assert "color_message" not in lines[0]


def test_nothing_in_the_file_writes_to_stderr() -> None:
    handlers = json.loads(CONFIG.read_text())["handlers"]
    assert {h["stream"] for h in handlers.values()} == {"ext://sys.stdout"}


def test_celery_uses_the_gateways_format(clean_logging, monkeypatch) -> None:
    import celery_app
    from celery.signals import setup_logging

    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    monkeypatch.setattr(logging, "captureWarnings", lambda on: None)
    monkeypatch.delenv("AURA_LOG_LEVEL", raising=False)
    monkeypatch.delenv("AURA_LOG_FORMAT", raising=False)
    # A receiver is what tells Celery not to set up its own stderr handler.
    assert [r for r, _ in setup_logging.send(sender=None, loglevel=logging.INFO)] == [
        celery_app._log_with_real_levels
    ]
    logging.getLogger("celery.worker.strategy").info("Task x received")
    (line,) = [json.loads(x) for x in out.getvalue().splitlines()]
    assert (line["level"], line["message"]) == ("INFO", "Task x received")


def test_a_celery_record_never_carries_the_tasks_arguments() -> None:
    data = {"id": "1", "name": "tasks.ingest", "runtime": 0.2, "args": "('a private document',)",
            "kwargs": "{}", "return_value": "private too"}
    line = _line(_record("celery.app.trace", logging.INFO, "done", data=data))
    assert line["data"] == {"id": "1", "name": "tasks.ingest", "runtime": 0.2}
    assert "private" not in json.dumps(line)


def test_another_loggers_data_is_kept_as_it_was() -> None:
    assert _line(_record("aura.kernel", logging.INFO, "x", data={"rows": 3}))["data"] == {"rows": 3}


def test_nginx_writes_only_warnings_and_worse() -> None:
    dockerfile = (BACKEND.parent / "aura_web" / "Dockerfile").read_text()
    assert "error_log /var/log/nginx/error.log warn;" in dockerfile
