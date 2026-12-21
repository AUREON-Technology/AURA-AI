"""Three boundaries the other fitness tests did not cover (architecture evaluation 2026-12-10, §4.5, R3).

``test_dependency_rules.py`` keeps the layers apart: domain and ports import only the stdlib,
engines import no adapter, vendor SDKs load lazily. It cannot see three ways the design erodes
from the inside:

1. **Package cycles.** Engines may import each other, and nothing stopped two of them importing
   each other at module load, which works only by import-order luck.
2. **Model calls around the kernel.** "``AIKernel`` is the only execution path" (CLAUDE.md), yet any
   module holding the router can generate. Each one that does outside ``kernel/`` is listed here
   with its reason, so a new one is a decision someone reads, not an accident.
3. **Network I/O in engines.** The vendor rule bans only *module-level* vendor imports, so an engine
   could ``import httpx`` inside a function and talk to the network without a port, and without the
   SSRF pinning in ``security/pinned_http.py``.

Each test is a **ratchet**. Today's cases are listed with a reason, a new case fails, and an
entry that no longer matches anything fails too, so each list can only shrink. Paths are
``aura_core``-relative and POSIX-style on every OS.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from functools import cache
from pathlib import Path

AURA_CORE = Path(__file__).resolve().parents[2] / "aura_core"

#: Packages where infrastructure belongs (test_dependency_rules.OUTER_PACKAGES).
OUTER_PACKAGES = frozenset({"adapters", "api"})


@cache
def _modules() -> tuple[tuple[str, ast.Module], ...]:
    return tuple(
        (path.relative_to(AURA_CORE).as_posix(), ast.parse(path.read_text(encoding="utf-8")))
        for path in sorted(AURA_CORE.rglob("*.py"))
    )


def _packages() -> frozenset[str]:
    return frozenset(p.name for p in AURA_CORE.iterdir() if p.is_dir() and (p / "__init__.py").exists())


def _lines_inside(tree: ast.Module, predicate) -> set[int]:
    lines: set[int] = set()
    for node in ast.walk(tree):
        if predicate(node):
            for inner in ast.walk(node):
                if hasattr(inner, "lineno"):
                    lines.add(inner.lineno)
    return lines


def _line(node: ast.AST) -> int:
    return getattr(node, "lineno", -1)


def _package_imports(rel: str, tree: ast.Module) -> list[tuple[str, bool]]:
    """``(target package, runs at module load?)`` for every import of another ``aura_core`` package.

    An import inside a function, or under ``if TYPE_CHECKING:``, does not run at module load.
    """
    parts = rel.split("/")
    in_function = _lines_inside(tree, lambda n: isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    type_only = _lines_inside(tree, lambda n: isinstance(n, ast.If) and "TYPE_CHECKING" in ast.unparse(n.test))
    found: list[tuple[str, bool]] = []
    for node in ast.walk(tree):
        targets: list[str] = []
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = parts[:-1]
                base = base[: len(base) - (node.level - 1)] if node.level > 1 else base
                resolved = base + (node.module.split(".") if node.module else [])
                if resolved:
                    targets.append(resolved[0])
            elif (node.module or "").startswith("aura_core."):
                targets.append(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            targets.extend(a.name.split(".")[1] for a in node.names if a.name.startswith("aura_core."))
        at_load = _line(node) not in in_function and _line(node) not in type_only
        found.extend((target, at_load) for target in targets)
    return found


def _graph(*, load_time_only: bool) -> dict[str, set[str]]:
    packages = _packages()
    edges: dict[str, set[str]] = defaultdict(set)
    for rel, tree in _modules():
        source = rel.split("/")[0]
        if source not in packages:
            continue
        for target, at_load in _package_imports(rel, tree):
            if target != source and target in packages and (at_load or not load_time_only):
                edges[source].add(target)
    return edges


def _cycles(edges: dict[str, set[str]]) -> set[frozenset[str]]:
    """Strongly connected components with more than one package (Tarjan)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: set[frozenset[str]] = set()
    counter = [0]

    def visit(node: str) -> None:
        index[node] = low[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in sorted(edges.get(node, ())):
            if nxt not in index:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            component = set()
            while True:
                item = stack.pop()
                on_stack.discard(item)
                component.add(item)
                if item == node:
                    break
            if len(component) > 1:
                found.add(frozenset(component))

    for node in sorted(set(edges) | {t for targets in edges.values() for t in targets}):
        if node not in index:
            visit(node)
    return found


# -- 1. package cycles --------------------------------------------------------------------------

#: Cycles that run at module load. Each works only because the packages happen to be imported in
#: an order that resolves, so the list must only shrink.
KNOWN_LOAD_TIME_CYCLES: dict[frozenset[str], str] = {
    frozenset({"evaluation", "tools"}): (
        "evaluation/agent_runs.py builds its eval tools from tools.base, and tools/eval_tools.py imports "
        "the ranking metrics (_mrr, _ndcg, ...) from evaluation.harness. Fix: move those metrics to a "
        "module both can import, or move eval_tools into evaluation/."
    ),
}

#: The packages already joined into one cycle when function-scope and TYPE_CHECKING imports count
#: too. tools -> kernel (tools/delegation.py, a sub-agent runs a kernel turn) and evaluation -> kernel
#: (the harness drives turns) close it through planning. Not a load-time hazard, but a coupling knot
#: no further package may join.
KNOWN_DEPENDENCY_KNOT = frozenset({"evaluation", "kernel", "planning", "tools"})


def test_no_new_cycle_at_module_load() -> None:
    cycles = _cycles(_graph(load_time_only=True))
    new = cycles - set(KNOWN_LOAD_TIME_CYCLES)
    assert not new, (
        f"new import cycle(s) at module load between aura_core packages: {[sorted(c) for c in new]}. "
        "Break it (move the shared piece to a module both can import, or to domain/ports); a cycle only "
        "works while the import order happens to resolve."
    )
    gone = set(KNOWN_LOAD_TIME_CYCLES) - cycles
    assert not gone, f"cycle(s) {[sorted(c) for c in gone]} no longer exist: remove them from KNOWN_LOAD_TIME_CYCLES"


def test_no_package_joins_the_dependency_knot() -> None:
    cycles = _cycles(_graph(load_time_only=False))
    members = set().union(*cycles) if cycles else set()
    joined = members - KNOWN_DEPENDENCY_KNOT
    assert not joined, (
        f"{sorted(joined)} now sit(s) in a dependency cycle with {sorted(KNOWN_DEPENDENCY_KNOT)}, even "
        "counting imports made inside functions. Depend on a port instead of the other engine."
    )
    assert len(cycles) <= 1, f"more than one dependency cycle: {[sorted(c) for c in cycles]}"
    left = KNOWN_DEPENDENCY_KNOT - members
    assert not left, f"{sorted(left)} left the cycle: shrink KNOWN_DEPENDENCY_KNOT"


# -- 2. model calls outside the kernel ----------------------------------------------------------

#: Every module outside ``kernel/`` that calls ``ProviderRouter.complete``/``stream``, and why.
#: Engines here are driven by the kernel or by a background job; their calls are still routed, so the
#: router's sensitivity ceiling and provider policy apply. What they skip is the turn itself:
#: retrieval, memory, the guard pipeline's output pass. Adding a module here is that decision.
ROUTER_CALLERS: dict[str, str] = {
    "adaptation/labeling.py": "ADR-026: labels a twin's elements; the model only proposes, offline",
    "agents/routing.py": "ADR-079: picks the lead and helpers of an auto turn the kernel is running, from agent names and hints",
    "api/v3.py": (
        "POST /complete, D6 inline code completion: a documented kernel bypass, require_local=True, "
        "one-shot with no history, retrieval or tools, under a tight latency budget"
    ),
    "evaluation/harness.py": "the evaluation harness's direct-generation baseline",
    "execution/authoring.py": "ADR-062: writes a file's content for a planned step inside a kernel run",
    "execution/critic.py": "ADR-039: the agent loop's critic judges a step inside a kernel run",
    "knowledge/extraction.py": "entity/relation extraction while a document is ingested",
    "learning/model_lessons.py": "ADR-047: optional lesson drafting after an Engineer turn, SENSITIVE",
    "memory/checkpoint.py": "summarises a long session into a checkpoint",
    "memory/session.py": "compresses session history to fit the budget",
    "planning/engine.py": "the planner the kernel calls (CLAUDE.md's worked example of token sizing)",
    "planning/evidence.py": "the pre-answer evidence assessment the kernel calls once per turn: one structured, "
                            "bounded call that answers three booleans and never answers the question",
    "rag/expansion.py": "query expansion before retrieval",
    "reasoning/engine.py": "the reasoning strategies (CoT, ToT, reflect, verify) the kernel selects",
    "skills/matcher.py": "ADR-076: picks a skill for the turn the kernel is running, one number from names and descriptions",
    "vision/engine.py": "ADR-031: describes an attached image in the vision pool",
    "voice/task_extractor.py": "ADR-043: turns a voice note into a task, asking instead of guessing",
}

_ROUTER_METHODS = frozenset({"complete", "stream"})


def _router_callers() -> dict[str, list[int]]:
    """Calls of ``<something named *router*>.complete(...)`` / ``.stream(...)``.

    A naming heuristic, deliberately: the router reaches engines as ``router``/``self._router``/
    ``deps.router``/``container.router`` everywhere. Renaming it to slip past this is the kind of
    change review exists for.
    """
    found: dict[str, list[int]] = defaultdict(list)
    for rel, tree in _modules():
        if rel.startswith("kernel/") or rel.startswith("llm/"):
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _ROUTER_METHODS
                and "router" in ast.unparse(node.func.value).lower()
            ):
                found[rel].append(node.lineno)
    return found


def test_model_calls_outside_the_kernel_are_listed_with_a_reason() -> None:
    callers = _router_callers()
    new = {rel: lines for rel, lines in callers.items() if rel not in ROUTER_CALLERS}
    assert not new, (
        f"new direct model call(s) outside kernel/: {new}. A model call outside the kernel skips the "
        "turn's retrieval, memory and output guards. Route it through the kernel, or add the module to "
        "ROUTER_CALLERS with the reason it must not be a turn."
    )
    stale = sorted(set(ROUTER_CALLERS) - set(callers))
    assert not stale, f"{stale} no longer call the router: remove them from ROUTER_CALLERS"


def test_every_router_caller_reason_is_written() -> None:
    assert all(reason.strip() for reason in ROUTER_CALLERS.values())


# -- 3. network I/O in engines ------------------------------------------------------------------

#: Modules that open network connections, at any scope. ``security/pinned_http.py`` is *the* place
#: engines should do HTTP (resolve, refuse private addresses, pin the connection); the rest predate
#: this test and are listed with what they do. ``llm/providers/`` is excluded: provider clients are
#: the sanctioned inference adapters (test_no_external_inference.py governs them).
NETWORK_MODULES: dict[str, str] = {
    "agents/tasks.py": "socket.gethostname() for the worker id only; opens no connection",
    "learning/sources.py": "ADR-008 HTTP knowledge sources: resolves and checks the host, then httpx",
    "learning/europepmc.py": "Europe PMC REST API source (2026-12-14): the same host checks as learning/sources.py, then httpx over security/pinned_http.py",
    "learning/web_fetch.py": "default source readers (2026-12-14): GuardedHttp, the same host checks as learning/sources.py, an allowed-host list and robots.txt, then httpx over security/pinned_http.py",
    "security/pinned_http.py": "the SSRF-pinned HTTP client every engine fetch should use",
    "tools/builtin.py": "fetch_url and friends, through pinned_http's checks",
    "tools/open/_ops_common.py": "shared HTTP helper of the open ops tools (check_url, public-address pin)",
    "tools/open/browser_subagent.py": "ADR-036 open tool: page fetch for the browser sub-agent",
    "tools/open/deployment_release_manager.py": "ADR-046 open tool: release health probes",
    "tools/open/dev_server_manager.py": "local dev-server port probes on the workspace host",
    "tools/open/push_notification_dispatcher.py": "ADR-036 open tool: webhook dispatch",
    "tools/open/release_ext.py": "ADR-046 open tool: verify_release_health HTTP checks",
    "tools/ops.py": "ops tools' webhook/health HTTP calls",
    "tools/websearch.py": "ADR-042 web_search against the operator-run SearXNG only",
}

#: Standard-library and vendor modules that open connections.
_NETWORK_IMPORTS = frozenset({
    "socket", "ssl", "http.client", "urllib.request", "smtplib", "ftplib",
    "httpx", "httpcore", "requests", "urllib3", "aiohttp", "websockets", "grpc",
})


def _imports_network(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            names = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
        for name in names:
            if any(name == mod or name.startswith(mod + ".") for mod in _NETWORK_IMPORTS):
                return True
    return False


def _network_modules() -> set[str]:
    return {
        rel for rel, tree in _modules()
        if rel.split("/")[0] not in OUTER_PACKAGES
        and "/" in rel
        and not rel.startswith("llm/providers/")
        and _imports_network(tree)
    }


def test_engines_open_no_new_network_paths() -> None:
    found = _network_modules()
    new = sorted(found - set(NETWORK_MODULES))
    assert not new, (
        f"engine module(s) {new} import a network library (at any scope, so a function-level import "
        "counts). Network I/O belongs behind a port in adapters/, or, for a fetch an engine must make, "
        "through security/pinned_http.py, which refuses private addresses and pins the checked one."
    )
    stale = sorted(set(NETWORK_MODULES) - found)
    assert not stale, f"{stale} no longer import a network library: remove them from NETWORK_MODULES"


def test_the_scans_see_the_tree() -> None:
    # A moved aura_core would make every check above pass on nothing.
    assert len(_modules()) > 300
    assert {"kernel", "tools", "planning", "llm"} <= _packages()
