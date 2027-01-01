"""From what the sources saw to a ranked list of faults (ADR-093). No model: fixed rules, the same every time.

Each rule counts inside the window one look covers, usually the time since the last one. A line that AURA already
understands (``known.py``) gets its own name and seriousness, or is only counted; every other line is judged here.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Mapping

from ..domain.care import FaultKind, Observation, SeenFault, Severity
from .cleaner import LEVELS, clean_path, clean_text, exception_of, real_level, without_prefix
from .known import KnownLine, fingerprint_of, known_line
from .parts import part_of_route, part_of_file
from .words import Vocabulary

__all__ = ["Findings", "RAN", "RULES", "find", "find_faults", "FAILING_OFTEN", "REFUSED_OFTEN", "WARNED_OFTEN"]

#: Goes up when a change here or in ``known.py`` gives lines already on the list another row. The next look then
#: reads the last day again and clears the old rows (``runner.py``).
RULES = 2

#: So many failures of one kind in a window is high: people are losing work.
FAILING_OFTEN = 20
#: So many refused requests (400 to 499) to one address is worth a line. Below it, they are strangers' scans.
REFUSED_OFTEN = 500
#: So many equal warnings are worth a line.
WARNED_OFTEN = 50
#: So many failures here is critical: nobody can sign in, or pay.
DOOR_FAILING = 20
_DOORS = ("/api/v3/auth", "/api/v2/auth", "/api/v3/billing")
_SAMPLES = 3
#: How a check's own last run is kept: as its sample line, because nothing else is kept of a check.
RAN = "ran "


@dataclass(slots=True)
class _Group:
    kind: str
    service: str
    title: str
    part: str | None
    first_at: datetime
    last_at: datetime
    count: int = 0
    level: str = ""
    status: int = 0
    path: str = ""
    traced: bool = False
    #: Fixed by an entry in ``known.py``.
    fixed: str | None = None
    samples: list[str] = field(default_factory=list)

    def add(self, at: datetime, sample: str) -> None:
        self.count += 1
        self.first_at, self.last_at = min(self.first_at, at), max(self.last_at, at)
        if sample and sample not in self.samples and len(self.samples) < _SAMPLES:
            self.samples.append(sample)


def _fingerprint(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:32]


def _severity(g: _Group) -> str | None:
    """``None``: not worth a line."""
    if g.fixed is not None:
        return g.fixed
    if g.kind == FaultKind.HEALTH:
        return Severity.CRITICAL if g.level == "critical" else Severity.HIGH
    if g.kind == FaultKind.CHECK:
        return Severity.MEDIUM
    if g.kind == FaultKind.REQUEST:
        if g.status >= 500:
            if g.count >= DOOR_FAILING and g.path.startswith(_DOORS):
                return Severity.CRITICAL
            return Severity.HIGH if g.count >= FAILING_OFTEN else Severity.MEDIUM
        return Severity.LOW if g.count >= REFUSED_OFTEN else None
    if g.level == "critical":
        return Severity.HIGH
    if g.level == "error":
        return Severity.HIGH if g.traced and g.count >= FAILING_OFTEN else (
            Severity.MEDIUM if g.traced or g.count >= FAILING_OFTEN else Severity.LOW)
    return Severity.LOW if g.level == "warning" and g.count >= WARNED_OFTEN else None


#: The database writes one failure as several lines with the same moment and process: ``ERROR``, ``DETAIL``, ``CONTEXT``.
_MOMENT = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+ [A-Z]{3,5} \[\d+\]")


def _moment(o: Observation) -> tuple[str, str] | None:
    found = _MOMENT.match(o.text)
    return (o.service, found.group(0)) if found else None


def _known(o: Observation, level: str, beside: str) -> KnownLine | None:
    message, _ = without_prefix(o.text.rstrip()[:4000])
    return known_line(o.service, message, beside=f"{o.exception}\n{beside}",
                      whole=level != "critical" and not o.exception and "Traceback (most" not in o.text)


def _known_group(o: Observation, entry: KnownLine, vocabulary: Vocabulary) -> tuple[str, _Group, str]:
    message, logger = without_prefix(o.text.splitlines()[0])
    sample = " | ".join(x for x in (clean_text(o.logger or logger, vocabulary)[:80], clean_text(message, vocabulary)) if x)
    group = _Group(FaultKind.LOG, o.service, entry.name["en"], entry.part, o.at, o.at, fixed=entry.severity)
    return fingerprint_of(entry, o.service), group, sample


def _log_group(o: Observation, level: str, vocabulary: Vocabulary) -> tuple[str, _Group, str] | None:
    message, logger = without_prefix(o.text.splitlines()[0] if o.text else "")
    message, logger = clean_text(message, vocabulary), clean_text(o.logger or logger, vocabulary)[:80]
    found = exception_of(o.exception or o.text, vocabulary)
    kind, place = found or ("", "")
    title = " ".join(x for x in (kind and f"{kind}:", message) if x) or "a line with nothing safe to show"
    if kind and message.startswith(kind):
        title = message
    sample = " | ".join(x for x in (logger, title, place) if x)
    part = part_of_file("aura_backend/" + place.split(" in ")[0]) if place else None
    # The place tells two faults with the same words apart; without one, the logger does.
    key = _fingerprint(FaultKind.LOG, o.service, kind, place or logger, message)
    group = _Group(FaultKind.LOG, o.service, title[:200], part, o.at, o.at, level=level, traced=bool(place))
    return key, group, sample


def _request_group(o: Observation, vocabulary: Vocabulary) -> tuple[str, _Group, str] | None:
    if o.status < 400:
        return None
    path = clean_path(o.path, vocabulary)
    method = o.method if o.method in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS") else "?"
    title = f"{method} {path} answers {o.status}"
    key = _fingerprint(FaultKind.REQUEST, o.service, method, path, str(o.status))
    group = _Group(FaultKind.REQUEST, o.service, title[:200], part_of_route(path), o.at, o.at,
                   status=o.status, path=path)
    return key, group, title


def _plain_group(o: Observation) -> tuple[str, _Group, str]:
    """A check's or a health probe's own fixed words (``adapters/care_sources.py`` writes them)."""
    sample = f"{RAN}{o.ran_at.isoformat(timespec='seconds')}" if o.ran_at else o.text[:200]
    return (_fingerprint(o.kind, o.service, o.text),
            _Group(o.kind, o.service, o.text[:200], None, o.at, o.at, level=o.level), sample)


@dataclass(frozen=True, slots=True)
class Findings:
    #: Most serious first, then the most frequent.
    faults: list[SeenFault]
    #: Harmless lines: how often each (key in ``known.py``, service) came.
    notes: Mapping[tuple[str, str], int]


def find_faults(observations: Iterable[Observation], vocabulary: Vocabulary) -> list[SeenFault]:
    return find(observations, vocabulary).faults


def find(observations: Iterable[Observation], vocabulary: Vocabulary) -> Findings:
    """Known lines named or counted, the rest cleaned; then grouped and ranked."""
    seen = list(observations)
    together: dict[tuple[str, str], str] = {}
    for o in seen:
        moment = _moment(o) if o.kind == FaultKind.LOG else None
        if moment is not None:
            together[moment] = (together.get(moment, "") + "\n" + o.text[:400])[:4000]
    groups: dict[str, _Group] = {}
    notes: Counter[tuple[str, str]] = Counter()
    for o in seen:
        if o.kind == FaultKind.LOG:
            level = LEVELS.get(o.level.lower()) or real_level(o.text, o.label)
            if level in ("debug", "info"):
                continue
            moment = _moment(o)
            entry = _known(o, level, together.get(moment, "") if moment else "")
            if entry is not None and entry.severity is None:
                notes[(entry.key, o.service)] += 1
                continue
            made = _known_group(o, entry, vocabulary) if entry else _log_group(o, level, vocabulary)
        elif o.kind == FaultKind.REQUEST:
            made = _request_group(o, vocabulary)
        else:
            made = _plain_group(o)
        if made is None:
            continue
        key, fresh, sample = made
        group = groups.setdefault(key, fresh)
        if group.level != "critical":
            group.level = fresh.level if fresh.level == "critical" else group.level
        group.add(o.at, sample)
    found = []
    for key, g in groups.items():
        severity = _severity(g)
        if severity is not None:
            found.append(SeenFault(
                fingerprint=key, kind=g.kind, service=g.service[:80], title=g.title, severity=severity, count=g.count,
                first_at=g.first_at, last_at=g.last_at, samples=tuple(g.samples), part=g.part))
    found.sort(key=lambda f: (Severity.ALL.index(f.severity), -f.count, f.fingerprint))
    return Findings(found, dict(notes))
