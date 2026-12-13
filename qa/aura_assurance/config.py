"""Suite registry (``qa/config/suites.toml``) and gate policy (``qa/config/gate.toml``)."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .model import SEVERITIES

QA_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = QA_ROOT.parent

RUNNERS = ("host", "container")
PARSERS = ("exit", "junit", "unittest", "dart-json", "assurance")
#: ``docker run --memory`` sizes: a whole number and a unit (b, k, m or g).
MEMORY = re.compile(r"[1-9][0-9]*[bkmg]")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Suite:
    id: str
    title: str
    category: str
    subsystem: str
    command: tuple[str, ...]
    runner: str = "host"
    parser: str = "exit"
    severity: str = "high"
    required: bool = True
    cwd: str = "."
    image: str = ""
    network: str = ""
    requires: tuple[str, ...] = ()
    stack: tuple[str, ...] = ()
    timeout_s: int = 1800
    retries: int = 0
    allow_skips: bool = True
    min_tests: int = 1
    parallel_safe: bool = False
    env: dict[str, str] = field(default_factory=dict)
    targets: tuple[str, ...] = ()
    #: Commands run first, same place; a failing one makes the suite an error, not a test failure.
    setup: tuple[tuple[str, ...], ...] = ()
    #: Container runner only: a hard memory cap (``docker run --memory``, swap included), so a
    #: suite that blows up is OOMKilled on its own and reported as such, instead of starving the
    #: stack under test and the host. Empty: no cap.
    memory: str = ""


@dataclass(frozen=True)
class Image:
    name: str
    tag: str
    dockerfile: str
    context: str


@dataclass(frozen=True)
class Registry:
    profiles: dict[str, tuple[str, ...]]
    suites: dict[str, Suite]
    images: dict[str, Image]

    def select(self, profile: str, only: tuple[str, ...] = (), components: tuple[str, ...] = ()) -> list[Suite]:
        if profile not in self.profiles:
            raise ConfigError(f"unknown profile {profile!r}; known: {', '.join(sorted(self.profiles))}")
        categories = self.profiles[profile]
        chosen = [s for s in self.suites.values() if s.category in categories or s.id in categories]
        if only:
            unknown = set(only) - set(self.suites)
            if unknown:
                raise ConfigError(f"unknown suite(s): {', '.join(sorted(unknown))}")
            chosen = [s for s in chosen if s.id in only]
        if components:
            chosen = [s for s in chosen if s.subsystem.split(":")[0] in components]
        return chosen


def _load(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def load_registry(path: Path = QA_ROOT / "config" / "suites.toml") -> Registry:
    data = _load(path)
    images = {
        name: Image(name=name, tag=spec["tag"], dockerfile=spec["dockerfile"], context=spec["context"])
        for name, spec in data.get("images", {}).items()
    }
    suites: dict[str, Suite] = {}
    for raw in data.get("suite", []):
        spec = dict(raw)
        for key in ("command", "requires", "stack", "targets"):
            if key in spec:
                spec[key] = tuple(spec[key])
        if "setup" in spec:
            spec["setup"] = tuple(tuple(step) for step in spec["setup"])
        try:
            suite = Suite(**spec)
        except TypeError as exc:
            raise ConfigError(f"suite {raw.get('id', '?')}: {exc}") from exc
        if suite.id in suites:
            raise ConfigError(f"duplicate suite id {suite.id}")
        if suite.runner not in RUNNERS:
            raise ConfigError(f"{suite.id}: unknown runner {suite.runner}")
        if suite.parser not in PARSERS:
            raise ConfigError(f"{suite.id}: unknown parser {suite.parser}")
        if suite.severity not in SEVERITIES:
            raise ConfigError(f"{suite.id}: unknown severity {suite.severity}")
        if suite.runner == "container" and suite.image not in images and ":" not in suite.image:
            raise ConfigError(f"{suite.id}: unknown image {suite.image!r}")
        if suite.memory and (suite.runner != "container" or not MEMORY.fullmatch(suite.memory)):
            raise ConfigError(f"{suite.id}: memory {suite.memory!r} needs the container runner and a size like 6g")
        suites[suite.id] = suite
    profiles = {name: tuple(cats) for name, cats in data.get("profiles", {}).items()}
    known = {s.category for s in suites.values()} | set(suites)
    for name, cats in profiles.items():
        missing = [c for c in cats if c not in known]
        if missing:
            raise ConfigError(f"profile {name}: no suite provides {', '.join(missing)}")
    return Registry(profiles=profiles, suites=suites, images=images)


def load_gate_policy(path: Path = QA_ROOT / "config" / "gate.toml") -> dict[str, Any]:
    return _load(path)


def load_waivers(path: Path = QA_ROOT / "config" / "waivers.toml") -> list[dict[str, Any]]:
    return _load(path).get("waiver", []) if path.exists() else []
