"""A cloud session's changed files, as they stood when its last message ended.

The workspace sleeps seconds after each message and the list was read only from an awake one, so it was
empty whenever the person looked (Dec 29 and 31). It is now kept with the session, in the part that is
sealed at rest, for as long as the workspace itself is kept.

A saved row is what the live list shows for the file plus its ``diff``; a file of passwords or keys has a
row and no diff. Standard library only.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

__all__ = ["MAX_FILE_DIFF_CHARS", "MAX_SAVED_CHARS", "SavedChanges"]

#: One file's saved diff, and all of them together: a session is read whole, also by the list of sessions.
MAX_FILE_DIFF_CHARS = 32 * 1024
MAX_SAVED_CHARS = 160_000


@dataclass(frozen=True, slots=True)
class SavedChanges:
    at: datetime
    kept_until: datetime
    files: tuple[Mapping[str, Any], ...] = ()
    truncated: bool = False
    omitted: int = 0
    pushed: bool = False
    checkout: str | None = None

    @classmethod
    def of(
        cls, rows: Sequence[Mapping[str, Any]], *, at: datetime, keep: timedelta, truncated: bool = False,
        omitted: int = 0, pushed: bool = False, checkout: str | None = None,
    ) -> "SavedChanges":
        """``rows`` with their diffs cut to fit. The smallest diffs are kept first, so one generated file
        does not push the others out; a row whose diff has no room says ``too_large``."""
        out = [dict(r) for r in rows]
        left = MAX_SAVED_CHARS
        for row in sorted(out, key=lambda r: len(r.get("diff") or "")):
            diff = row.get("diff")
            if not diff:
                continue
            if len(diff) > MAX_FILE_DIFF_CHARS or len(diff) > left:
                row["diff"], row["withheld"] = None, "too_large"
                continue
            left -= len(diff)
        return cls(at=at, kept_until=at + keep, files=tuple(out), truncated=truncated, omitted=omitted,
                   pushed=pushed, checkout=checkout)

    def is_kept(self, now: datetime) -> bool:
        return now < self.kept_until

    def find(self, path: str) -> Mapping[str, Any] | None:
        return next((f for f in self.files if f.get("path") == path), None)

    def rows(self) -> list[dict[str, Any]]:
        """The list, without the diffs."""
        return [{k: v for k, v in f.items() if k not in ("diff", "withheld")} for f in self.files]

    def as_mapping(self) -> dict[str, Any]:
        return {
            "at": self.at.isoformat(), "kept_until": self.kept_until.isoformat(),
            "files": [dict(f) for f in self.files], "truncated": self.truncated, "omitted": self.omitted,
            "pushed": self.pushed, "checkout": self.checkout,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any] | None) -> "SavedChanges | None":
        """``None`` for a session that has none, or one stored in a shape this code does not know."""
        if not value:
            return None
        try:
            return cls(
                at=datetime.fromisoformat(str(value["at"])), kept_until=datetime.fromisoformat(str(value["kept_until"])),
                files=tuple(dict(f) for f in value.get("files") or () if isinstance(f, Mapping) and f.get("path")),
                truncated=bool(value.get("truncated")), omitted=int(value.get("omitted") or 0),
                pushed=bool(value.get("pushed")), checkout=value.get("checkout") or None,
            )
        except (KeyError, TypeError, ValueError):
            return None
