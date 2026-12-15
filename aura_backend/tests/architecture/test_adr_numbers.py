"""ADR numbers are unique from here on (architecture evaluation 2026-12-10, R10).

Three numbers already name two ADRs each (061, 073, 074). Both files of each pair keep their
number, because citations across the repository already mean one or the other, and
``docs/architecture/00-overview.md`` says which is which. This test stops a fourth pair. It also
fails if a listed pair is resolved without the list being updated.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

ADR_DIR = Path(__file__).resolve().parents[3] / "docs" / "architecture"

#: The pairs that exist; each is disambiguated in 00-overview.md. Do not add to this.
KNOWN_DUPLICATES = {
    "061": {"061-per-user-tool-concurrency.md", "061-project-tasks-analyst-handoff.md"},
    "073": {
        "073-field-encryption-for-shared-conversations-and-feedback.md",
        "073-remote-control-pairing.md",
    },
    "074": {"074-background-execution-plane-on-railway.md", "074-generated-documents-library.md"},
}


def _by_number() -> dict[str, set[str]]:
    numbers: dict[str, set[str]] = defaultdict(set)
    for path in ADR_DIR.glob("*.md"):
        match = re.match(r"(\d{3})-", path.name)
        if match and match.group(1) != "000":
            numbers[match.group(1)].add(path.name)
    return numbers


def test_no_new_adr_number_is_used_twice() -> None:
    duplicates = {n: names for n, names in _by_number().items() if len(names) > 1}
    new = {n: sorted(names) for n, names in duplicates.items() if KNOWN_DUPLICATES.get(n) != names}
    assert not new, (
        f"ADR number(s) used by more than one file: {new}. Give the newer ADR the next free number "
        f"(currently {max(int(n) for n in _by_number()) + 1:03d})."
    )
    resolved = sorted(set(KNOWN_DUPLICATES) - set(duplicates))
    assert not resolved, f"{resolved} are no longer duplicated: remove them from KNOWN_DUPLICATES"


def test_the_overview_names_both_files_of_every_known_pair() -> None:
    overview = (ADR_DIR / "00-overview.md").read_text(encoding="utf-8")
    for names in KNOWN_DUPLICATES.values():
        for name in names:
            assert f"({name})" in overview, f"00-overview.md does not disambiguate {name}"


def test_the_overview_table_labels_each_adr_with_its_own_number() -> None:
    overview = (ADR_DIR / "00-overview.md").read_text(encoding="utf-8")
    wrong = [
        (label, target)
        for label, target in re.findall(r"\| \[(\d{3})\]\((\d{3})-", overview)
        if label != target
    ]
    assert not wrong, f"overview rows labelled with another ADR's number: {wrong}"
