"""Reading each tool's results into one shape, and writing the aggregate as JUnit XML."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .model import CONFIRMED, Counts, Failure, SuiteResult, Status

_MAX_DETAIL = 6000
_XML_BAD = re.compile("[^\t\n\r -퟿-�\U00010000-\U0010ffff]")


class Parsed:
    def __init__(self) -> None:
        self.counts = Counts()
        self.failures: list[Failure] = []
        self.skipped: list[str] = []
        self.passed: list[str] = []
        self.metrics: dict = {}

    def add(self, name: str, outcome: str, message: str = "", detail: str = "",
            severity: str = "", kind: str = CONFIRMED) -> None:
        self.counts.total += 1
        if outcome == "passed":
            self.counts.passed += 1
            self.passed.append(name)
        elif outcome == "skipped":
            self.counts.skipped += 1
            self.skipped.append(f"{name}: {message}" if message else name)
        else:
            if outcome == "error":
                self.counts.errors += 1
            else:
                self.counts.failed += 1
            self.failures.append(Failure(name, message[:600], detail[-_MAX_DETAIL:], severity, kind))


def parse_junit(files: list[Path]) -> Parsed:
    parsed = Parsed()
    for file in files:
        try:
            raw = file.read_bytes()
            # Standard library only, so no defusedxml: no JUnit writer emits a DTD, and refusing
            # one closes both entity expansion and external entities.
            if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                continue
            root = ET.fromstring(raw)
        except (ET.ParseError, OSError):
            continue  # not a JUnit file (or half-written); zero tests is reported by the caller
        if root.tag not in ("testsuite", "testsuites"):
            continue
        for case in root.iter("testcase"):
            name = "::".join(p for p in (case.get("classname"), case.get("name")) if p)
            for tag, outcome in (("failure", "failed"), ("error", "error"), ("skipped", "skipped")):
                node = case.find(tag)
                if node is not None:
                    parsed.add(name, outcome, node.get("message") or "", node.text or "")
                    break
            else:
                parsed.add(name, "passed")
    return parsed


_RAN = re.compile(r"^Ran (\d+) tests? in", re.M)
_VERDICT = re.compile(r"^(OK|FAILED)(?: \((.*)\))?\s*$", re.M)
_BLOCK = re.compile(
    # `[^\n]` for the header lines: under DOTALL a bare `.+` crosses lines and backtracks forever.
    r"^={10,}\n(FAIL|ERROR): ([^\n]+)\n(?:[^\n]+\n)??-{10,}\n(.*?)(?=^={10,}$|^-{10,}\nRan )", re.M | re.S
)


def parse_unittest(output: str) -> Parsed:
    parsed = Parsed()
    ran = _RAN.search(output)
    if not ran:
        return parsed
    total = int(ran.group(1))
    extras: dict[str, int] = {}
    verdict = _VERDICT.search(output, ran.end())
    if verdict and verdict.group(2):
        for part in verdict.group(2).split(", "):
            key, _, value = part.partition("=")
            if value.isdigit():
                extras[key.strip()] = int(value)
    for kind, name, detail in _BLOCK.findall(output):
        lines = detail.strip().splitlines()
        parsed.failures.append(Failure(name.strip(), lines[-1] if lines else kind, detail[-_MAX_DETAIL:], ""))
    parsed.counts = Counts(
        total=total,
        failed=extras.get("failures", 0),
        errors=extras.get("errors", 0),
        skipped=extras.get("skipped", 0),
    )
    parsed.counts.passed = max(
        0, total - parsed.counts.failed - parsed.counts.errors - parsed.counts.skipped
    )
    return parsed


def parse_dart_json(files: list[Path]) -> Parsed:
    """The line-delimited events of ``dart test`` / ``flutter test`` ``--file-reporter json``."""
    parsed = Parsed()
    for file in files:
        names: dict[int, str] = {}
        errors: dict[int, list[str]] = {}
        stacks: dict[int, str] = {}
        for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "testStart":
                names[event["test"]["id"]] = event["test"]["name"]
            elif kind == "error":
                errors.setdefault(event["testID"], []).append(event.get("error", ""))
                stacks[event["testID"]] = event.get("stackTrace", "")
            elif kind == "testDone":
                test_id = event["testID"]
                name = names.get(test_id, str(test_id))
                result = event.get("result")
                if event.get("hidden") and result == "success":
                    continue  # the synthetic "loading <file>" entries
                if event.get("skipped"):
                    parsed.add(name, "skipped")
                elif result == "success":
                    parsed.add(name, "passed")
                else:
                    message = "\n".join(errors.get(test_id, [])) or str(result)
                    parsed.add(name, "failed" if result == "failure" else "error",
                               message, stacks.get(test_id, ""))
    return parsed


def parse_assurance(files: list[Path]) -> Parsed:
    """``result.json`` written by this platform's own suites (k6, ZAP, AI, red team, probes)."""
    parsed = Parsed()
    for file in files:
        data = json.loads(file.read_text(encoding="utf-8"))
        for test in data.get("tests", []):
            parsed.add(
                test["name"], test.get("status", "failed"), test.get("message", ""),
                test.get("detail", ""), test.get("severity", ""), test.get("kind", CONFIRMED),
            )
        parsed.metrics.update(data.get("metrics", {}))
    return parsed


def write_junit(results: list[SuiteResult], path: Path) -> None:
    def clean(text: str) -> str:
        return _XML_BAD.sub("?", text)

    root = ET.Element("testsuites")
    for result in results:
        suite = ET.SubElement(
            root, "testsuite", name=result.id, time=f"{result.duration_s:.1f}",
            tests=str(max(result.counts.total, 1)),
        )
        failures = 0
        for failure in result.failures:
            case = ET.SubElement(suite, "testcase", classname=result.id, name=clean(failure.test))
            node = ET.SubElement(case, "failure", message=clean(failure.message))
            node.text = clean(failure.detail)
            failures += 1
        if result.status not in (Status.PASSED, Status.FAILED) or (
            result.status is Status.FAILED and not failures
        ):
            # A suite that produced no evidence must show in CI, never disappear from it.
            case = ET.SubElement(suite, "testcase", classname=result.id, name="suite-status")
            tag = "skipped" if result.status in (Status.SKIPPED, Status.NOT_RUN) else "failure"
            ET.SubElement(case, tag, message=clean(f"{result.status}: {result.reason}"))
        elif result.status is Status.PASSED:
            ET.SubElement(suite, "testcase", classname=result.id, name="suite-status")
        suite.set("failures", str(len(suite.findall("testcase/failure"))))
        suite.set("skipped", str(len(suite.findall("testcase/skipped"))))
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
