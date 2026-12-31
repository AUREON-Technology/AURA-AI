"""Release gate policy. Fails closed: missing evidence blocks exactly like a failure."""

from __future__ import annotations

import datetime as dt
import fnmatch
from dataclasses import asdict, dataclass, field
from typing import Any

from .model import Status, SuiteResult

PASS = "PASS"
PASS_WITH_WAIVERS = "PASS_WITH_WAIVERS"
BLOCK = "BLOCK"

#: Profiles whose report can authorise a release. No suite is ever excused from these.
RELEASE_PROFILES = frozenset({"release", "full"})

_WAIVER_FIELDS = ("id", "suite", "reviewer", "justification", "expires")


@dataclass
class Issue:
    suite: str
    test: str
    severity: str
    reason: str
    waiver: str = ""


@dataclass
class Decision:
    outcome: str
    blockers: list[Issue] = field(default_factory=list)
    waived: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _waiver_problem(waiver: dict[str, Any], policy: dict[str, Any], today: dt.date) -> str:
    missing = [name for name in _WAIVER_FIELDS if not str(waiver.get(name, "")).strip()]
    if missing:
        return f"missing {', '.join(missing)}"
    reviewers = policy.get("waivers", {}).get("authorized_reviewers", [])
    if waiver["reviewer"] not in reviewers:
        return f"reviewer {waiver['reviewer']!r} is not authorized"
    try:
        expires = dt.date.fromisoformat(str(waiver["expires"]))
    except ValueError:
        return "expiry is not an ISO date"
    if expires < today:
        return f"expired {expires.isoformat()}"
    longest = policy.get("waivers", {}).get("max_days", 30)
    if (expires - today).days > longest:
        return f"expiry is more than {longest} days away"
    return ""


def evaluate(results: list[SuiteResult], policy: dict[str, Any], waivers: list[dict[str, Any]],
             today: dt.date | None = None, *, profile: str = "") -> Decision:
    today = today or dt.date.today()
    not_set_up = (set() if profile in RELEASE_PROFILES
                  else set(policy.get("not_set_up", {}).get(profile, [])))
    blocking = set(policy.get("block", {}).get("severities", ["critical", "high"]))
    never = set(policy.get("waivers", {}).get("not_waivable_suites", []))
    blockers: list[Issue] = []
    warnings: list[Issue] = []

    for result in results:
        if result.status is Status.PASSED:
            continue
        severe = result.severity in blocking
        if result.status is Status.FAILED and result.failures:
            for failure in result.failures:
                issue = Issue(result.id, failure.test, failure.severity or result.severity,
                              f"failed ({failure.kind}): {failure.message}"[:300])
                (blockers if issue.severity in blocking else warnings).append(issue)
            continue
        issue = Issue(result.id, "", result.severity,
                      f"{result.status}: {result.reason}".rstrip(": ")[:300])
        if result.status is Status.FLAKY:
            (blockers if result.severity == "critical" else warnings).append(issue)
        elif result.status in (Status.SKIPPED, Status.NOT_RUN, Status.INCOMPLETE):
            if result.status is Status.NOT_RUN and result.missing and result.id in not_set_up:
                issue.reason = "not set up yet, " + issue.reason
                warnings.append(issue)
            elif result.required and severe:
                issue.reason = "no evidence, " + issue.reason
                blockers.append(issue)
            else:
                warnings.append(issue)
        else:  # FAILED without details, or ERROR
            (blockers if severe else warnings).append(issue)

    if not results:
        blockers.append(Issue("-", "", "critical", "no suites were run"))

    remaining: list[Issue] = []
    waived: list[Issue] = []
    valid: list[dict[str, Any]] = []
    for waiver in waivers:
        problem = _waiver_problem(waiver, policy, today)
        if problem:
            remaining.append(Issue(str(waiver.get("suite", "-")), "", "high",
                                   f"invalid waiver {waiver.get('id', '?')}: {problem}"))
        else:
            valid.append(waiver)
    for issue in blockers:
        match = next(
            (w for w in valid
             if w["suite"] == issue.suite and issue.suite not in never
             and fnmatch.fnmatchcase(issue.test, w.get("test", "*"))), None)
        if match:
            issue.waiver = f"{match['id']} by {match['reviewer']} until {match['expires']}"
            waived.append(issue)
        else:
            remaining.append(issue)

    outcome = BLOCK if remaining else PASS_WITH_WAIVERS if waived else PASS
    return Decision(outcome, remaining, waived, warnings)
