"""Run configuration: one YAML per language, loaded and checked before anything heavy starts."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

__all__ = ["RunConfig", "load_config"]

_REQUIRED = ("language", "tag", "base_model", "system_prompt")


@dataclass(frozen=True)
class RunConfig:
    language: str
    tag: str
    base_model: str
    base_model_revision: str
    system_prompt: str
    train: dict[str, Any]
    evaluation: dict[str, Any]
    gates: dict[str, float]
    path: Path = field(default=Path("."))

    def spec_kwargs(self) -> dict[str, Any]:
        """Keyword arguments for ``FineTuneJobSpec`` (hyperparameters only)."""
        t = dict(self.train)
        t["lora_target_modules"] = tuple(t.get("lora_target_modules") or ())
        return t


def load_config(path: str | Path) -> RunConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    missing = [k for k in _REQUIRED if not str(raw.get(k, "")).strip()]
    if missing:
        raise ValueError(f"{path}: missing {', '.join(missing)}")
    if raw["language"] not in {"ar", "en"}:
        raise ValueError(f"{path}: language must be 'ar' or 'en'")
    revision = str(raw.get("base_model_revision", "")).strip()
    if not revision:
        raise ValueError(
            f"{path}: base_model_revision is required: pin the Hub commit SHA of "
            f"{raw['base_model']} so the run is reproducible and the merge uses the same weights")
    return RunConfig(
        language=raw["language"], tag=str(raw["tag"]), base_model=str(raw["base_model"]),
        base_model_revision=revision, system_prompt=str(raw["system_prompt"]).strip(),
        train=dict(raw.get("train") or {}), evaluation=dict(raw.get("evaluation") or {}),
        gates={k: float(v) for k, v in (raw.get("gates") or {}).items()}, path=Path(path),
    )
