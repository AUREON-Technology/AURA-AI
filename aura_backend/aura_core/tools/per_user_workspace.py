"""One directory per user under the files root (``AURA_TOOLS_FILES_PER_USER``).

Without this, ``AURA_TOOLS_FILES_ROOT`` is one directory every user's turn can list and read. With
it, the same tools run against ``<root>/<user-directory>/``, so what one person keeps there is not
visible to another.

The tools that read the workspace are built once per user by the same factory that built them for
the shared root, so nothing about their behaviour changes: only which directory they were given. A
call goes to the instance of its own user, chosen from ``ToolContext.user_id``; a call with no user
is refused rather than falling back to the shared root. The directory name is derived from the id
(a readable slug plus a hash), never taken from it, so no id can name a path outside the root.
"""

from __future__ import annotations

import hashlib
import re
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from ..domain.errors import ToolExecutionError
from ..domain.tools import ToolSpec
from ..ports.runtime import Tool, ToolContext

__all__ = ["PerUserWorkspace", "user_directory_name", "workspace_tool_names"]


def user_directory_name(user_id: str) -> str:
    """A directory name for ``user_id``: readable slug, then a hash so two ids never share one."""
    raw = str(user_id)
    slug = re.sub(r"[^A-Za-z0-9_-]", "_", raw)[:32].strip("_-") or "user"
    return f"{slug}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


def workspace_tool_names(build: Callable[[Path | None], Sequence[Tool]], root: Path) -> frozenset[str]:
    """Names of the tools whose behaviour depends on the workspace.

    Found by building the tool set with and without a workspace: a tool that only exists with one,
    or whose spec differs (the analysis tools that gain workspace parameters), depends on it.
    """
    with_root = {t.spec.name: t.spec for t in build(root)}
    without = {t.spec.name: t.spec for t in build(None)}
    return frozenset(name for name, spec in with_root.items() if without.get(name) != spec)


class _PerUserTool:
    """The shared tool's spec, run by the instance that belongs to the caller."""

    def __init__(self, spec: ToolSpec, owner: "PerUserWorkspace") -> None:
        self._spec = spec
        self._owner = owner

    @property
    def spec(self) -> ToolSpec:
        return self._spec

    async def execute(self, arguments: Mapping[str, Any], context: ToolContext) -> str:
        user = str(context.user_id or "").strip()
        name = self._spec.name
        if not user:
            raise ToolExecutionError(
                f"{name} needs a signed-in user: files are kept per user", tool=name, retryable=False
            )
        tool = self._owner.tools_for(user).get(name)
        if tool is None:  # the factory stopped building it; do not fall back to the shared root
            raise ToolExecutionError(f"{name} is not available", tool=name, retryable=False)
        return await tool.execute(arguments, context)


class PerUserWorkspace:
    """Builds, and keeps a bounded number of, per-user instances of the workspace tools."""

    def __init__(
        self,
        root: Path,
        build: Callable[[Path | None], Sequence[Tool]],
        names: frozenset[str],
        *,
        max_users: int = 256,
    ) -> None:
        self._root = Path(root)
        self._build = build
        self._names = names
        self._max_users = max(1, max_users)
        self._by_user: OrderedDict[str, dict[str, Tool]] = OrderedDict()

    @property
    def names(self) -> frozenset[str]:
        return self._names

    def directory_for(self, user_id: str) -> Path:
        return self._root / user_directory_name(user_id)

    def tools_for(self, user_id: str) -> dict[str, Tool]:
        cached = self._by_user.get(user_id)
        if cached is not None:
            self._by_user.move_to_end(user_id)
            return cached
        built = {t.spec.name: t for t in self._build(self.directory_for(user_id)) if t.spec.name in self._names}
        self._by_user[user_id] = built
        while len(self._by_user) > self._max_users:
            self._by_user.popitem(last=False)
        return built

    def partition(self, tools: Sequence[Tool]) -> list[Tool]:
        """``tools`` with each workspace-dependent one replaced by its per-user form."""
        return [_PerUserTool(t.spec, self) if t.spec.name in self._names else t for t in tools]
