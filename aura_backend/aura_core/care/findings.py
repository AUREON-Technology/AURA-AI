"""From what the sources saw to a ranked list of faults (ADR-093). No model: fixed rules, the same every time.

Each rule counts inside the window one look covers, usually the time since the last one.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from ..domain.care import FaultKind, Observation, SeenFault, Severity
from .cleaner import LEVELS, clean_path, clean_text, exception_of, real_level
from .parts import part_of_route, part_of_file
from .words import Vocabulary

__all__ = ["find_faults", "FAILING_OFTEN", "REFUSED_OFTEN", "WARNED_OFTEN"]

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


def _log_group(o: Observation, vocabulary: Vocabulary) -> tuple[str, _Group, str] | None:
    level = LEVELS.get(o.level.lower()) or real_level(o.text, o.label)
    if level in ("debug", "info"):
        return None
    message = clean_text(o.text.splitlines()[0] if o.text else "", vocabulary)
    logger = clean_text(o.logger, vocabulary)[:80] if o.logger else ""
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
    return (_fingerprint(o.kind, o.service, o.text),
            _Group(o.kind, o.service, o.text[:200], None, o.at, o.at, level=o.level), o.text[:200])


def find_faults(observations: Iterable[Observation], vocabulary: Vocabulary) -> list[SeenFault]:
    """Cleaned, grouped and ranked: most serious first, then the most frequent."""
    groups: dict[str, _Group] = {}
    for o in observations:
        if o.kind == FaultKind.LOG:
            made = _log_group(o, vocabulary)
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
    return found
