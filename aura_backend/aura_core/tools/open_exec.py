"""Tools that run generated or supplied tests inside an isolated ``SandboxRunner`` (ADR-036, group B).

``generate_and_run_tests`` and ``analyze_test_quality`` validate and prepare their Python source,
generated structural/behaviour tests, unified diffs and AST mutation candidates in memory on the
gateway (pure ``ast`` / regex work, no subprocesses and no temporary files), then hand the test run
to the configured :class:`~aura_core.ports.coding.SandboxRunner` -- a server-side Docker or cloud
sandbox, or the caller's paired desktop via ``aura_hostd``. **Project code never executes in the
gateway process.**

The remaining fences hold alongside the sandbox boundary:

* **Off by default** (``AURA_OPEN_EXEC_TOOLS_ENABLED``) and registered only when an operator turns
  it on.
* **``engineer_agent`` capability** and ``side_effecting`` at ``CONFIDENTIAL``, so ``ToolSpec``
  forces a confirmation on every call. Not ``workspace_local``: on a paired desktop the runner
  executes on the user's machine, so confirmation stays mandatory.
* **Tagged ``untrusted_content``**: pytest output echoes the code it ran, so a turn that called
  these is tainted.
* **Inline text only.** No parameter is a path; inside the sandbox, the driver stages files in a
  throwaway ``TemporaryDirectory``, scrubs the child environment so ``pytest``/``coverage`` see no
  ambient credentials, and removes the staged payload file immediately on start (with a gateway
  ``finally`` cleanup and ``destroy`` as backstop).
* **At most two concurrent sandbox runs** across the gateway, so a burst of calls cannot exhaust
  sandbox capacity.
"""

from __future__ import annotations

import asyncio
import json
import keyword
import re
import secrets
import threading
from typing import Any

from ..domain.delivery import PLACE_KEY
from ..domain.errors import ToolExecutionError
from ..domain.tools import ToolCategory, ToolSensitivity
from ..ports.runtime import Tool, ToolContext
from .base import param, tool
from .desktop_ops import _missing_executable
from .open.automated_test_generator_and_verifier import AutomatedTestGeneratorAndVerifier
from .open.quality_ext import (
    KINDS as _MUTATION_KINDS,
    changed_lines,
    plan_operator_mutants,
    summarize_changed_line_coverage,
    summarize_mutation_outcomes,
)
from .open.test_coverage_and_mutation_analyzer import TestCoverageAndMutationAnalyzer
from .open.testgen_ext import behaviour_test_code

__all__ = ["build_open_exec_tools", "OPEN_EXEC_TOOL_NAMES", "generate_and_run_tests", "analyze_test_quality"]

_ENGINEER_CAPABILITY = "engineer_agent"
_MAX_SOURCE = 100_000
_MODULE_PATH = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_OUTPUT_CAP = 3_000
_RESERVED_MODULE_NAMES = frozenset({"test_generated", "conftest"})
_MARKER_PREFIX = "AURA_OPEN_EXEC:"

#: Concurrent sandbox test runs across the gateway. A threading semaphore acquired via
#: ``asyncio.to_thread`` works across event loops in tests while never blocking the active loop.
_SLOTS = threading.BoundedSemaphore(2)
_SLOT_WAIT_S = 30.0

_COMMON = dict(
    category=ToolCategory.DEVELOPMENT,
    sensitivity=ToolSensitivity.CONFIDENTIAL,
    side_effecting=True,
    required_capability=_ENGINEER_CAPABILITY,
    max_result_chars=16_000,
    tags=("untrusted_content",),
)

#: Self-contained stdlib driver executed *inside* the SandboxRunner. Reads and immediately unlinks
#: the staged JSON spec file (``sys.argv[1]``), runs pytest / coverage / mutant checks inside a
#: fresh ``TemporaryDirectory`` under a scrubbed environment with per-run process-group timeouts,
#: and prints ``AURA_OPEN_EXEC:<nonce> <json>``.
_SANDBOX_DRIVER = """\
import json, os, re, signal, subprocess, sys, tempfile, time
from pathlib import Path

spec_path = Path(sys.argv[1])
spec = json.loads(spec_path.read_text(encoding="utf-8"))
try:
    spec_path.unlink()
except OSError:
    pass

KEEP = ("PATH", "HOME", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL", "SystemRoot")
ENV = {k: os.environ[k] for k in KEEP if k in os.environ}
ENV.update(
    PYTHONDONTWRITEBYTECODE="1",
    PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    PYTHONIOENCODING="utf-8",
)


def run_one(cmd, cwd, timeout_s):
    kw = dict(
        cwd=str(cwd), env=ENV, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
    )
    if os.name == "posix":
        kw["start_new_session"] = True
    t0 = time.monotonic()
    try:
        proc = subprocess.Popen(cmd, **kw)
    except FileNotFoundError as exc:
        return {"timed_out": False, "not_found": str(exc), "returncode": 127,
                "stdout": "", "stderr": str(exc), "duration_ms": 0.0}
    try:
        out, err = proc.communicate(timeout=timeout_s)
        return {
            "timed_out": False,
            "returncode": 0 if proc.returncode is None else proc.returncode,
            "stdout": out,
            "stderr": err,
            "duration_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
        else:
            proc.kill()
        try:
            proc.communicate(timeout=2)
        except Exception:
            pass
        return {
            "timed_out": True,
            "returncode": 124,
            "stdout": "",
            "stderr": "",
            "duration_ms": round((time.monotonic() - t0) * 1000, 2),
        }


mode = spec["mode"]
timeout_s = float(spec["timeout_s"])
if mode == "pytest":
    with tempfile.TemporaryDirectory(prefix="aura-testgen-") as tmp:
        tmp_path = Path(tmp).resolve()
        target = (tmp_path / spec["source_filename"]).resolve()
        if tmp_path not in target.parents and target.parent != tmp_path:
            payload = {"invalid_path": True}
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            curr = target.parent
            while curr != tmp_path and tmp_path in curr.parents:
                init_file = curr / "__init__.py"
                if not init_file.exists():
                    init_file.write_text("", encoding="utf-8")
                curr = curr.parent
            target.write_text(spec["source_code"], encoding="utf-8")
            test_file = tmp_path / "test_generated.py"
            test_file.write_text(spec["test_code"], encoding="utf-8")
            cmd = [sys.executable, "-m", "pytest", str(test_file), "-q", "--tb=short", "-p", "no:cacheprovider"]
            payload = {"proc": run_one(cmd, tmp_path, timeout_s)}
elif mode == "quality":
    payload = {}
    with tempfile.TemporaryDirectory(prefix="aura-quality-") as tmp:
        root = Path(tmp).resolve()
        mod = spec["module_name"]
        src_file = root / f"{mod}.py"
        src_file.write_text(spec["source_code"], encoding="utf-8")
        (root / "test_generated.py").write_text(spec["test_code"], encoding="utf-8")
        if spec.get("run_coverage"):
            with tempfile.TemporaryDirectory(prefix="aura-cov-") as cov_tmp:
                cov_data = str(Path(cov_tmp) / ".coverage")
                cov_json = Path(cov_tmp) / "coverage.json"
                cmd = [
                    sys.executable, "-m", "coverage", "run",
                    f"--data-file={cov_data}", f"--source={mod}",
                    "-m", "pytest", "test_generated.py", "-q", "-p", "no:cacheprovider",
                ]
                proc = run_one(cmd, root, timeout_s)
                report = None
                if not proc["timed_out"] and "No module named coverage" not in (proc["stderr"] or ""):
                    run_one(
                        [sys.executable, "-m", "coverage", "json", f"--data-file={cov_data}", "-o", str(cov_json)],
                        root, timeout_s,
                    )
                    if cov_json.is_file():
                        try:
                            report = json.loads(cov_json.read_text(encoding="utf-8"))
                        except Exception:
                            report = None
                payload["coverage"] = {"proc": proc, "report": report}
        mutants = spec.get("mutants") or []
        if mutants:
            cmd = [sys.executable, "-m", "pytest", "test_generated.py", "-q", "-p", "no:cacheprovider"]
            base = run_one(cmd, root, timeout_s)
            if base["timed_out"] or base["returncode"] != 0:
                payload["mutation"] = {"baseline_failed": True, "stdout": base["stdout"].strip()[-1500:]}
            else:
                original = spec["source_code"]
                lines = re.split(r"\\r\\n|\\r|\\n", original)
                outcomes = []
                for m in mutants:
                    old = lines[m["line"] - 1].encode("utf-8")
                    mutated = (old[:m["col"]] + m["mutated"].encode("utf-8") + old[m["end_col"]:]).decode("utf-8")
                    src_file.write_text(
                        "\\n".join([*lines[:m["line"] - 1], mutated, *lines[m["line"]:]]) + "\\n",
                        encoding="utf-8",
                    )
                    try:
                        mp = run_one(cmd, root, timeout_s)
                        if mp["timed_out"] or mp["returncode"] in (1, 2):
                            outcomes.append("killed")
                        elif mp["returncode"] not in (0, 5):
                            outcomes.append("errored")
                        else:
                            outcomes.append("survived")
                    except OSError:
                        outcomes.append("errored")
                    finally:
                        src_file.write_text(original, encoding="utf-8")
                payload["mutation"] = {"baseline_failed": False, "outcomes": outcomes}
else:
    raise SystemExit(2)



def _cap(value, limit):
    # Keep the tail of every long string (a pytest summary is at the end), at any depth.
    if isinstance(value, str):
        return value if len(value) <= limit else "...[truncated] " + value[-limit:]
    if isinstance(value, dict):
        return {k: _cap(v, limit) for k, v in value.items()}
    if isinstance(value, list):
        return [_cap(v, limit) for v in value]
    return value


# The sandbox keeps only the last 200,000 bytes of output, and the marker line must arrive whole: a
# marker cut at its start is unreadable. So the line is bounded well under that, on a line of its own.
_MAX_LINE = 120000
line = ""
for limit in (20000, 4000, 800):
    line = json.dumps(_cap(payload, limit), ensure_ascii=True)
    if len(line) <= _MAX_LINE:
        break
else:
    line = json.dumps({"oversize": True})
print("\\n" + "AURA_OPEN_EXEC:" + spec["nonce"] + " " + line, flush=True)
"""


def _trim(value: Any) -> Any:
    """Cap every string in a result so the JSON stays valid instead of being cut mid-token."""
    if isinstance(value, str):
        return value if len(value) <= _OUTPUT_CAP else value[:_OUTPUT_CAP] + "…[truncated]"
    if isinstance(value, dict):
        return {k: _trim(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_trim(v) for v in value]
    return value


def _dumps(value: Any) -> str:
    return json.dumps(_trim(value), ensure_ascii=False, default=str)


def _module_path(name: str, value: str | None) -> str | None:
    if value is None:
        return None
    if not _MODULE_PATH.fullmatch(value):
        raise ToolExecutionError(
            f"module_import_path must be a dotted Python identifier, got {value!r}", tool=name
        )
    return value


async def _acquire_slot(tool_name: str) -> None:
    acquired = await asyncio.to_thread(_SLOTS.acquire, True, _SLOT_WAIT_S)
    if not acquired:
        raise ToolExecutionError(
            "the test runner is busy with other calls; try again shortly", tool=tool_name
        )


def _parse_driver_output(stdout: str, nonce: str) -> dict[str, Any] | None:
    prefix = f"{_MARKER_PREFIX}{nonce} "
    for line in reversed((stdout or "").splitlines()):
        if line.startswith(prefix):
            try:
                parsed = json.loads(line[len(prefix):])
            except ValueError:
                return None
            return parsed if isinstance(parsed, dict) else None
    return None


async def _run_in_sandbox(
    sandbox_runner: Any,
    tool_name: str,
    context: ToolContext,
    spec: dict[str, Any],
    *,
    outer_timeout_s: float,
) -> dict[str, Any]:
    """Execute ``spec`` inside ``sandbox_runner`` and return its decoded payload dict."""
    if sandbox_runner is None:
        raise ToolExecutionError(
            f"{tool_name} requires a configured sandbox runner; project code never runs in the gateway process",
            tool=tool_name,
        )
    nonce = secrets.token_hex(16)
    payload_file = f".aura-open-exec-{secrets.token_hex(12)}.json"
    body = json.dumps({**spec, "nonce": nonce}, ensure_ascii=False)

    meta = context.metadata if isinstance(getattr(context, "metadata", None), dict) else {}
    task_kwargs: dict[str, Any] = {"user_id": getattr(context, "user_id", None)}
    if meta.get("workspace_root"):
        task_kwargs["workspace_root"] = meta["workspace_root"]
    if meta.get("origin"):
        task_kwargs["origin"] = meta["origin"]
    if meta.get(PLACE_KEY):
        task_kwargs["place"] = meta[PLACE_KEY]

    handle = None
    try:
        handle = await sandbox_runner.create_task(**task_kwargs)
        await sandbox_runner.write_file(handle, payload_file, body)
        result = None
        for interp in ("python3", "python"):
            result = await sandbox_runner.run(
                handle, [interp, "-c", _SANDBOX_DRIVER, payload_file], timeout_s=outer_timeout_s
            )
            if not _missing_executable(result, interp):
                break
    except ToolExecutionError:
        raise
    except Exception as exc:
        raise ToolExecutionError(f"{tool_name} sandbox execution failed: {exc}", tool=tool_name) from exc
    finally:
        if handle is not None:
            deleter = getattr(sandbox_runner, "delete_file", None)
            if callable(deleter):
                try:
                    await deleter(handle, payload_file)
                except Exception:
                    pass
            try:
                await sandbox_runner.destroy(handle)
            except Exception:
                pass

    assert result is not None
    parsed = _parse_driver_output(result.stdout, nonce)
    if parsed is not None:
        if parsed.get("oversize"):
            raise ToolExecutionError(
                f"{tool_name} produced more output than the sandbox result can carry; reduce the test output",
                tool=tool_name,
            )
        return parsed
    detail = (result.stderr or result.stdout or f"exit_code={result.exit_code}").strip()[:600]
    raise ToolExecutionError(
        f"{tool_name} did not complete in the sandbox (exit_code={result.exit_code}): {detail}",
        tool=tool_name,
    )


def _format_pytest_proc(proc: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
    if proc.get("timed_out"):
        return {
            "passed": False,
            "exit_code": 124,
            "error": f"Test execution timed out after {timeout_seconds}s",
            "stdout": "",
            "stderr": "",
            "duration_ms": proc.get("duration_ms", 0.0),
        }
    if proc.get("not_found"):
        return {
            "passed": False,
            "exit_code": 127,
            "error": "pytest is not installed in the sandbox environment.",
            "stdout": "",
            "stderr": "",
            "duration_ms": 0,
        }
    parsed = AutomatedTestGeneratorAndVerifier.parse_pytest_output(
        proc.get("stdout", ""), proc.get("stderr", ""), int(proc.get("returncode", 1))
    )
    parsed["duration_ms"] = proc.get("duration_ms", 0.0)
    return parsed


def _format_coverage_entry(entry: dict[str, Any], threshold: float, timeout_seconds: int) -> dict[str, Any]:
    proc = entry["proc"]
    if proc.get("not_found"):
        return {
            "available": False,
            "passed": False,
            "error": "The Python interpreter could not be started.",
        }
    if proc.get("timed_out"):
        return {
            "available": True,
            "passed": False,
            "error": f"Coverage test run timed out after {float(timeout_seconds):g}s.",
        }
    if "No module named coverage" in (proc.get("stderr") or ""):
        return {
            "available": False,
            "passed": False,
            "error": "coverage is not installed for this interpreter.",
        }
    report = entry.get("report")
    parsed = (
        TestCoverageAndMutationAnalyzer.parse_coverage_data(report)
        if report is not None
        else {"loaded": False, "error": "Coverage report was not produced."}
    )
    loaded = bool(parsed.get("loaded"))
    pct = parsed.get("percent_covered", 0.0) if loaded else 0.0
    tests_passed = int(proc.get("returncode", 1)) == 0
    met = loaded and pct >= threshold
    return {
        "available": True,
        "tests_passed": tests_passed,
        "coverage_percentage": pct,
        "threshold": threshold,
        "passed_threshold": met,
        "passed": tests_passed and met,
        "report": parsed,
        "exit_code": int(proc.get("returncode", 1)),
        "stdout": (proc.get("stdout") or "").strip(),
        "stderr": (proc.get("stderr") or "").strip(),
    }


def build_open_exec_tools(sandbox_runner: Any = None) -> list[Tool]:
    """Build ``generate_and_run_tests`` and ``analyze_test_quality`` backed by ``sandbox_runner``.

    Only registered when the operator enables ``AURA_OPEN_EXEC_TOOLS_ENABLED``. When
    ``sandbox_runner`` is ``None`` the specs still build (for catalogue/grant inspection), and any
    execution call fails closed rather than running code in the gateway process.
    """

    @tool(
        "generate_and_run_tests",
        "Generate structural pytest checks for Python source (it imports; each public function, class "
        "and method exists with the declared parameters) -- or run your own `custom_test_code` -- and "
        "execute them against the source in a throwaway directory inside the sandbox. A pass means the "
        "module has its declared shape, not that it behaves correctly; custom tests mean what they assert.",
        param("source_code", "string", "The module under test.", max_length=_MAX_SOURCE),
        param("module_import_path", "string", "Dotted module name the tests import it as "
              "(default module_under_test).", required=False, max_length=200),
        param("custom_test_code", "string", "Your own pytest file instead of generated checks.",
              required=False, max_length=_MAX_SOURCE),
        param("include_call_smoke", "boolean", "Also CALL every no-argument function and instantiate "
              "no-argument classes (default false; only for code with no side effects).",
              required=False, default=False),
        param("include_behavior_tests", "boolean", "Also assert behaviour (default true): run each "
              "function's docstring examples, and for pure functions with simple type hints check the "
              "return type, determinism, no argument mutation and that only declared exceptions escape.",
              required=False, default=True),
        param("timeout_s", "number", "Hard limit in seconds for the test run (default 30).",
              required=False, default=30, minimum=5, maximum=60),
        timeout_s=95.0,
        **_COMMON,
    )
    async def _generate_and_run_tests(
        source_code: str,
        context: ToolContext,
        module_import_path: str | None = None,
        custom_test_code: str | None = None,
        include_call_smoke: bool = False,
        timeout_s: float = 30,
        include_behavior_tests: bool = True,
    ) -> str:
        name = "generate_and_run_tests"
        module = _module_path(name, module_import_path)
        await _acquire_slot(name)
        try:
            behaviour_meta: dict[str, Any] | None = None
            if custom_test_code is not None:
                test_code = custom_test_code
                generation_info: dict[str, Any] = {"generated": False, "source": "provided_by_agent"}
                verification_level = "custom"
            else:
                gen = AutomatedTestGeneratorAndVerifier.generate_pytest_code(
                    source_code=source_code,
                    module_import_path=module,
                    include_call_smoke=include_call_smoke,
                )
                if not gen["generated"]:
                    return _dumps({
                        "verified": False,
                        "stage": "generation",
                        "error": gen.get("error"),
                        "test_code": "",
                        "execution": None,
                    })
                test_code = gen["test_code"]
                generation_info = {
                    "generated": True,
                    "source": "auto_generated",
                    "targets_summary": gen.get("targets_summary"),
                    "checks": gen.get("checks"),
                }
                verification_level = gen["verification_level"]
                if include_behavior_tests:
                    extra = behaviour_test_code(source_code)
                    test_code = test_code + extra["code"]
                    derived = bool(extra["code"])
                    verification_level = (
                        ("structural+call_smoke" if include_call_smoke else "structural")
                        + ("+behaviour" if derived else "")
                    )
                    generation_info["checks"] = {
                        **(gen.get("checks") or {}),
                        "behaviour": sum(extra["assertions"].values()),
                    }
                    behaviour_meta = {"assertions": extra["assertions"], "skipped": extra["skipped"]}

            syntax_check = AutomatedTestGeneratorAndVerifier.validate_test_syntax(test_code)
            if not syntax_check["valid"]:
                exec_result: dict[str, Any] = {
                    "passed": False,
                    "exit_code": -1,
                    "error": syntax_check.get("error") or syntax_check.get("warning"),
                    "stdout": "",
                    "stderr": "",
                    "duration_ms": 0,
                }
            else:
                rel_source_filename = (
                    str(AutomatedTestGeneratorAndVerifier._module_path_to_rel_file(module))
                    if module
                    else "module_under_test.py"
                )
                timeout_seconds = max(5, min(int(timeout_s), 60))
                sandbox_out = await _run_in_sandbox(
                    sandbox_runner,
                    name,
                    context,
                    {
                        "mode": "pytest",
                        "source_filename": rel_source_filename,
                        "source_code": source_code,
                        "test_code": test_code,
                        "timeout_s": timeout_seconds,
                    },
                    outer_timeout_s=float(timeout_seconds + 25),
                )
                if sandbox_out.get("invalid_path"):
                    exec_result = {
                        "passed": False,
                        "exit_code": -1,
                        "error": f"Invalid source_filename outside temp directory: {rel_source_filename}",
                        "stdout": "",
                        "stderr": "",
                        "duration_ms": 0,
                    }
                else:
                    exec_result = _format_pytest_proc(sandbox_out["proc"], timeout_seconds)

            out: dict[str, Any] = {
                "verified": exec_result.get("passed", False),
                "verification_level": verification_level,
                "stage": "verification",
                "generation": generation_info,
                "test_code": test_code,
                "execution": exec_result,
            }
            if behaviour_meta is not None:
                out["behaviour"] = behaviour_meta
            return _dumps(out)
        finally:
            _SLOTS.release()

    @tool(
        "analyze_test_quality",
        "Measure how well a pytest file tests a Python module inside the sandbox: line coverage under "
        "coverage.py and/or a mutation score (True/False, comparison, arithmetic and and/or operators "
        "flipped in turn, up to 10 mutants, counting the ones the tests catch; give diff_text to scope "
        "both to the added lines). RUNS CODE in the sandbox, once for coverage and up to 21 more times "
        "for mutation; the tests must already pass on the unmodified source.",
        param("source_code", "string", "The module under test.", max_length=_MAX_SOURCE),
        param("test_code", "string", "The pytest file. Import the module by `module_name`.",
              max_length=_MAX_SOURCE),
        param("module_name", "string", "Importable name for the source (default module_under_test).",
              required=False, default="module_under_test", max_length=80),
        param("operations", "string", "What to measure (default both).", required=False,
              enum=("coverage", "mutation", "both"), default="both"),
        param("coverage_threshold", "number", "Coverage percentage that counts as passing "
              "(default 80).", required=False, default=80.0, minimum=0, maximum=100),
        param("diff_text", "string", "A unified diff of the module: coverage and mutants are then "
              "also scoped to its added lines.", required=False, max_length=_MAX_SOURCE),
        param("mutation_kinds", "array", "Mutant kinds: boolean, comparison, arithmetic, logical "
              "(default all).", required=False, item_type="string"),
        param("max_mutants", "integer", "Mutants to run (default 10, at most 20).", required=False,
              default=10, minimum=1, maximum=20),
        param("timeout_s", "number", "Hard limit in seconds for EACH pytest run (default 15).",
              required=False, default=15, minimum=5, maximum=20),
        timeout_s=270.0,
        **_COMMON,
    )
    async def _analyze_test_quality(
        source_code: str,
        test_code: str,
        context: ToolContext,
        module_name: str = "module_under_test",
        operations: str = "both",
        coverage_threshold: float = 80.0,
        timeout_s: float = 15,
        diff_text: str | None = None,
        mutation_kinds: list | None = None,
        max_mutants: int = 10,
    ) -> str:
        name = "analyze_test_quality"
        kinds = tuple(str(k) for k in (mutation_kinds or _MUTATION_KINDS))
        unknown = [k for k in kinds if k not in _MUTATION_KINDS]
        if unknown:
            raise ToolExecutionError(f"unknown mutation kind(s) {unknown}; use {list(_MUTATION_KINDS)}", tool=name)
        if "." in module_name or _module_path(name, module_name) is None:
            raise ToolExecutionError("module_name must be a single Python identifier", tool=name)
        if module_name in _RESERVED_MODULE_NAMES or keyword.iskeyword(module_name):
            # `test_generated` is the file the tests are written to, so naming the module that would
            # overwrite the source with the tests and then measure the tests against themselves.
            raise ToolExecutionError(
                f"module_name {module_name!r} is reserved (it collides with the test file, pytest's "
                "conftest or a Python keyword); choose another name",
                tool=name,
            )

        await _acquire_slot(name)
        try:
            result: dict[str, Any] = {"module": module_name}
            changed: set[int] | None = None
            if diff_text is not None:
                per_file = changed_lines(diff_text)
                if not per_file:
                    return _dumps({**result, "error": "diff_text has no changed lines (is it a unified diff?)"})
                picked = per_file.get(f"{module_name}.py") or next(
                    (v for k, v in per_file.items() if k.rsplit("/", 1)[-1] == f"{module_name}.py"),
                    None,
                )
                if picked is None and len(per_file) == 1:
                    picked = next(iter(per_file.values()))
                if picked is None:
                    return _dumps({
                        **result,
                        "error": f"diff_text names {sorted(per_file)}; none is {module_name}.py "
                                 "(name the module to match, or pass a one-file diff)",
                    })
                changed = picked
                result["changed_lines"] = sorted(changed)

            run_cov = operations in ("coverage", "both")
            run_mut = operations in ("mutation", "both")
            mutant_plan = (
                plan_operator_mutants(source_code, kinds, changed, int(max_mutants))
                if run_mut
                else None
            )
            selected_mutants = (
                mutant_plan["selected"]
                if mutant_plan is not None and not mutant_plan["empty"]
                else []
            )

            timeout_seconds = max(5, min(int(timeout_s), 20))
            if run_cov or selected_mutants:
                runs = (2 if run_cov else 0) + (1 + len(selected_mutants) if selected_mutants else 0)
                outer = min(255.0, float(max(30, runs * timeout_seconds + 25)))
                sandbox_out = await _run_in_sandbox(
                    sandbox_runner,
                    name,
                    context,
                    {
                        "mode": "quality",
                        "module_name": module_name,
                        "source_code": source_code,
                        "test_code": test_code,
                        "run_coverage": run_cov,
                        "mutants": selected_mutants,
                        "timeout_s": timeout_seconds,
                    },
                    outer_timeout_s=outer,
                )
            else:
                sandbox_out = {}

            if run_cov:
                cov_entry = sandbox_out["coverage"]
                result["coverage"] = _format_coverage_entry(cov_entry, coverage_threshold, timeout_seconds)
                if changed is not None:
                    cov_proc = cov_entry["proc"]
                    if cov_proc.get("timed_out"):
                        scoped: dict[str, Any] = {
                            "available": True,
                            "error": f"coverage run timed out after {timeout_seconds}s",
                        }
                    elif "No module named coverage" in (cov_proc.get("stderr") or ""):
                        scoped = {
                            "available": False,
                            "error": "coverage is not installed for this interpreter.",
                        }
                    else:
                        scoped = summarize_changed_line_coverage(
                            cov_entry.get("report"),
                            module_name,
                            changed,
                            int(cov_proc.get("returncode", 1)) == 0,
                        )
                    pct = scoped.get("percent_covered")
                    scoped["threshold"] = coverage_threshold
                    scoped["passed_threshold"] = pct is not None and pct >= coverage_threshold
                    result["changed_line_coverage"] = scoped

            if run_mut and mutant_plan is not None:
                if mutant_plan["empty"]:
                    result["mutation"] = mutant_plan["result"]
                else:
                    mut_out = sandbox_out["mutation"]
                    if mut_out.get("baseline_failed"):
                        result["mutation"] = {
                            "evaluated": False,
                            "error": "The test suite does not pass on unmodified code (or timed out); "
                                     "mutation testing requires a green suite.",
                            "stdout": mut_out.get("stdout", ""),
                        }
                    else:
                        result["mutation"] = summarize_mutation_outcomes(
                            mutant_plan, mut_out["outcomes"], kinds, changed
                        )

            return _dumps(result)
        finally:
            _SLOTS.release()

    return [_generate_and_run_tests, _analyze_test_quality]


generate_and_run_tests, analyze_test_quality = build_open_exec_tools(None)

OPEN_EXEC_TOOL_NAMES: frozenset[str] = frozenset(
    {generate_and_run_tests.spec.name, analyze_test_quality.spec.name}
)
