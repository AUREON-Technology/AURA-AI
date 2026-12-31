"""Result types shared by the orchestrator.

One rule shapes them: "did not run" is its own state and is never folded into success.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Status(str, Enum):
    PASSED = "passed"
    FAILED = "failed"  # a check ran and said no
    ERROR = "error"  # the suite itself broke (crash, timeout, unreadable result)
    FLAKY = "flaky"  # failed, then passed on retry -- never silently a pass
    SKIPPED = "skipped"  # every test skipped itself
    INCOMPLETE = "incomplete"  # ran, but skipped tests in a suite that allows none
    NOT_RUN = "not_run"  # a prerequisite was missing, or nothing was collected

    def __str__(self) -> str:  # so f-strings and JSON read "passed", not "Status.PASSED"
        return self.value


#: Finding kinds. A model's opinion never becomes a confirmed defect.
CONFIRMED = "confirmed"  # a deterministic check failed
SUSPECTED = "suspected"  # flaky, or judged by a model
ENVIRONMENT = "environment"  # the harness or a dependency failed, not the product

SEVERITIES = ("critical", "high", "medium", "low")


@dataclass
class Failure:
    test: str
    message: str
    detail: str = ""
    severity: str = "high"
    kind: str = CONFIRMED
    subsystem: str = ""
    #: A heuristic guess at the cause. Always presented as a hypothesis.
    hypothesis: str = ""


@dataclass
class Counts:
    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    flaky: int = 0


@dataclass
class SuiteResult:
    id: str
    title: str
    category: str
    subsystem: str
    severity: str
    required: bool
    status: Status = Status.NOT_RUN
    reason: str = ""
    #: Prerequisites this host lacks, when that is why the suite did not run. A suite that ran and
    #: collected nothing is also ``not_run`` but has none, so the gate can tell the two apart.
    missing: list[str] = field(default_factory=list)
    counts: Counts = field(default_factory=Counts)
    duration_s: float = 0.0
    started_at: str = ""
    reproduce: str = ""
    command: str = ""
    exit_code: int | None = None
    failures: list[Failure] = field(default_factory=list)
    skipped_tests: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    output_tail: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data


def suite_from_dict(data: dict[str, Any]) -> SuiteResult:
    payload = dict(data)
    payload["status"] = Status(payload["status"])
    payload["counts"] = Counts(**payload.get("counts", {}))
    payload["failures"] = [Failure(**f) for f in payload.get("failures", [])]
    return SuiteResult(**payload)
