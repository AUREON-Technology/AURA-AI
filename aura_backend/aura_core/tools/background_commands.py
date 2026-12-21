"""Background commands for the Engineer (ADR-085, owner pick 9): start, read, list and stop.

``run_command`` waits for its command to end (at most 10 minutes), so a dev server or a test watcher could not
be run at all: a trailing ``&`` left an untracked process nobody could read or stop. These four tools run such
a command in the background, in the same workspace ``run_command`` uses (the cloud workspace or the paired
computer), through the same ``SandboxRunner`` -- so every check that applies to ``run_command`` (policy,
permission rules, the daemon's own command policy and approvals) applies to starting one.

How a job runs, in plain POSIX ``sh`` so it works on both runners:

* its output goes to ``.aura/jobs/<id>.log`` in the workspace (the whole log is kept there; a read returns a
  slice of at most 16,000 characters from an offset, so nothing is cut that cannot be read later);
* a small watcher, started with it, stops it when ``.aura/jobs/<id>.stop`` appears (``stop_background_command``)
  or when nobody has read it for 30 minutes (``.aura/jobs/<id>.hb`` is touched by every read): owner pick 9;
* its exit code goes to ``.aura/jobs/<id>.exit`` when it ends, however it ends.

At most three jobs run per workspace at once (pick 9). Job ids are generated here, never taken from the model
verbatim: a read or a stop names one, and it must match ``j`` and 10 hex characters.
"""

from __future__ import annotations

import json
import re
import secrets
import shlex
from typing import Any

from ..domain.errors import ToolExecutionError, ToolUpstreamError
from ..domain.tools import ToolCategory, ToolSensitivity
from ..ports.runtime import Tool, ToolContext
from .base import param, tool

__all__ = ["build_background_job_tools", "BACKGROUND_JOB_TOOL_NAMES", "MAX_JOBS", "IDLE_MINUTES", "start_script",
           "JOB_ID_PATTERN", "MAX_OUTPUT_OFFSET"]

_ENGINEER_CAPABILITY = "engineer_agent"
MAX_JOBS = 3
IDLE_MINUTES = 30
_READ_CHARS = 16_000
_MAX_COMMAND = 2_000
_JOB_ID = re.compile(r"^j[0-9a-f]{10}$")
#: The shape of a job id, for the Jobs panel's routes to refuse any other before a workspace is reached.
JOB_ID_PATTERN = _JOB_ID
#: The largest output offset read_background_output takes.
MAX_OUTPUT_OFFSET = 1_000_000_000
_DIR = ".aura/jobs"
BACKGROUND_JOB_TOOL_NAMES = (
    "start_background_command", "read_background_output", "list_background_commands", "stop_background_command",
)


def start_script(job_id: str, command: str) -> str:
    """The ``sh`` script that starts one job and its watcher, and returns at once. ``command`` is passed as a
    positional argument, never spliced into the script's text."""
    j = f"{_DIR}/{job_id}"
    watcher = (
        'set -m; sh -c "$1" > "$2.log" 2>&1 & P=$!; echo $P > "$2.pid"; '
        'while kill -0 $P 2>/dev/null; do sleep 5; '
        '[ -f "$2.stop" ] && break; '
        f'[ -n "$(find "$2.hb" -mmin +{IDLE_MINUTES} 2>/dev/null)" ] && echo "[aura] stopped after {IDLE_MINUTES} '
        'minutes without a read" >> "$2.log" && break; done; '
        'if kill -0 $P 2>/dev/null; then kill -TERM -$P 2>/dev/null || kill -TERM $P 2>/dev/null; sleep 2; '
        'kill -KILL -$P 2>/dev/null; kill -KILL $P 2>/dev/null; fi; '
        'wait $P 2>/dev/null; echo $? > "$2.exit"'
    )
    return (
        f"mkdir -p {_DIR} && : > {j}.log && touch {j}.hb && "
        f"nohup sh -c {shlex.quote(watcher)} aura-job {shlex.quote(command)} {j} > /dev/null 2>&1 & "
        f"sleep 1; cat {j}.pid 2>/dev/null"
    )


_LIST = (
    f'for p in {_DIR}/*.pid; do [ -e "$p" ] || continue; j="${{p%.pid}}"; id="${{j##*/}}"; '
    'e=""; [ -f "$j.exit" ] && e=$(cat "$j.exit"); s=$(wc -c < "$j.log" 2>/dev/null || echo 0); '
    'c=""; [ -f "$j.cmd" ] && c=$(head -c 300 "$j.cmd" | tr "\\n\\t" "  "); '
    'printf "%s\\t%s\\t%s\\t%s\\n" "$id" "$e" "$s" "$c"; done; true'
)


def build_background_job_tools(sandbox_runner: Any, sessions: Any) -> list[Tool]:
    common = dict(
        category=ToolCategory.DEVELOPMENT,
        sensitivity=ToolSensitivity.SYSTEM,
        required_capability=_ENGINEER_CAPABILITY,
        tags=("untrusted_content",),
        workspace_local=True,
    )

    async def run(context: ToolContext, script: str, timeout_s: float = 20.0) -> Any:
        handle = await sessions.handle(context)
        return await sandbox_runner.run(handle, ["sh", "-c", script], timeout_s=timeout_s)

    async def jobs(context: ToolContext) -> list[dict[str, Any]]:
        result = await run(context, _LIST)
        out = []
        for line in (result.stdout or "").splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and _JOB_ID.match(parts[0]):
                exit_code = parts[1].strip()
                out.append({"id": parts[0], "running": exit_code == "",
                            "exit_code": int(exit_code) if exit_code.lstrip("-").isdigit() else None,
                            "output_chars": int(parts[2].strip() or 0) if parts[2].strip().isdigit() else 0,
                            "command": parts[3] if len(parts) > 3 else ""})
        return out

    def job_id_of(name: str, value: Any) -> str:
        if not isinstance(value, str) or not _JOB_ID.match(value):
            raise ToolExecutionError("job_id is the id start_background_command returned, like j0123456789",
                                     tool=name)
        return value

    @tool(
        "start_background_command",
        "Start one shell command in the background in the workspace and return at once: a dev server, a "
        "test watcher, a long build. Takes `command`. Returns JSON with `job_id` and the log path. Read its output with "
        "read_background_output, see all with list_background_commands, end it with stop_background_command. "
        f"At most {MAX_JOBS} run at once; one nobody reads for {IDLE_MINUTES} minutes is stopped. Not for a "
        "command you want the result of now (use run_command).",
        param("command", "string", "The shell command to start, e.g. 'npm run dev'.", max_length=_MAX_COMMAND),
        side_effecting=True,
        audit_target=("command",),
        timeout_s=60.0,
        max_result_chars=2_000,
        **common,
    )
    async def start_background_command(command: str, context: ToolContext) -> str:
        if not command or not command.strip() or "\x00" in command or len(command) > _MAX_COMMAND:
            raise ToolExecutionError(f"command must be 1 to {_MAX_COMMAND} characters of text",
                                     tool="start_background_command")
        running = [j for j in await jobs(context) if j["running"]]
        if len(running) >= MAX_JOBS:
            raise ToolExecutionError(
                f"{MAX_JOBS} background commands are already running ({', '.join(j['id'] for j in running)}); "
                "stop one with stop_background_command first", tool="start_background_command")
        job_id = "j" + secrets.token_hex(5)
        script = start_script(job_id, command) + f"; printf %s {shlex.quote(command)} > {_DIR}/{job_id}.cmd"
        result = await run(context, script, timeout_s=30.0)
        pid = (result.stdout or "").strip().splitlines()[-1:] or [""]
        if result.exit_code != 0 or not pid[0].strip().isdigit():
            raise ToolExecutionError(
                f"the command could not be started in the background (exit {result.exit_code}): "
                f"{(result.stderr or '').strip()[:300]}", tool="start_background_command")
        return json.dumps({"job_id": job_id, "running": True, "log": f"{_DIR}/{job_id}.log",
                           "next": "read_background_output with this job_id"})

    @tool(
        "read_background_output",
        "Read a background command's output from `offset` (characters already read; default 0). Takes "
        "`job_id`. Returns JSON with the output slice, the next offset, whether it is still running and its "
        "exit code once it ended. Reading keeps the command alive. Not for a command run with run_command, "
        "whose output comes back in its own result.",
        param("job_id", "string", "The id start_background_command returned.", max_length=20),
        param("offset", "integer", "Where to start reading (default 0).", required=False, default=0, minimum=0,
              maximum=MAX_OUTPUT_OFFSET),
        side_effecting=False,
        timeout_s=30.0,
        max_result_chars=_READ_CHARS + 1_000,
        **common,
    )
    async def read_background_output(job_id: str, context: ToolContext, offset: int = 0) -> str:
        jid = job_id_of("read_background_output", job_id)
        j = f"{_DIR}/{jid}"
        script = (f'[ -f {j}.log ] || {{ echo "no such job" >&2; exit 3; }}; touch {j}.hb; '
                  f'e=""; [ -f {j}.exit ] && e=$(cat {j}.exit); s=$(wc -c < {j}.log); '
                  f'printf "%s\\t%s\\n" "$e" "$s"; tail -c +{int(offset) + 1} {j}.log | head -c {_READ_CHARS}')
        result = await run(context, script)
        if result.exit_code == 3:
            raise ToolUpstreamError(f"there is no background command {jid} in this workspace",
                                    tool="read_background_output", kind="not_found")
        head, _, body = (result.stdout or "").partition("\n")
        exit_s, _, size_s = head.partition("\t")
        size = int(size_s) if size_s.strip().isdigit() else 0
        return json.dumps({
            "job_id": jid, "running": exit_s.strip() == "",
            "exit_code": int(exit_s) if exit_s.strip().lstrip("-").isdigit() else None,
            "offset": int(offset), "next_offset": min(size, int(offset) + len(body.encode("utf-8"))),
            "total_chars": size, "output": body,
        })

    @tool(
        "list_background_commands",
        "List this workspace's background commands. Takes nothing. Returns JSON with `jobs`: id, command, "
        "whether each is running, its exit code and how much output it has. Not for reading output (use "
        "read_background_output).",
        side_effecting=False,
        timeout_s=30.0,
        max_result_chars=8_000,
        **common,
    )
    async def list_background_commands(context: ToolContext) -> str:
        return json.dumps({"jobs": await jobs(context), "limit": MAX_JOBS})

    @tool(
        "stop_background_command",
        "Stop a background command and everything it started. Takes `job_id`. Returns JSON with `stopped` and "
        "the exit code. Its output stays readable. Not for a command run with run_command (it ends by itself).",
        param("job_id", "string", "The id start_background_command returned.", max_length=20),
        side_effecting=True,
        audit_target=("job_id",),
        timeout_s=30.0,
        max_result_chars=1_000,
        **common,
    )
    async def stop_background_command(job_id: str, context: ToolContext) -> str:
        jid = job_id_of("stop_background_command", job_id)
        j = f"{_DIR}/{jid}"
        script = (f'[ -f {j}.pid ] || {{ echo "no such job" >&2; exit 3; }}; touch {j}.stop; '
                  f'P=$(cat {j}.pid); kill -TERM -$P 2>/dev/null || kill -TERM $P 2>/dev/null; '
                  f'for i in 1 2 3 4 5 6; do [ -f {j}.exit ] && break; sleep 1; done; '
                  f'kill -KILL -$P 2>/dev/null; cat {j}.exit 2>/dev/null; true')
        result = await run(context, script)
        if result.exit_code == 3:
            raise ToolUpstreamError(f"there is no background command {jid} in this workspace",
                                    tool="stop_background_command", kind="not_found")
        code = (result.stdout or "").strip()
        return json.dumps({"job_id": jid, "stopped": True,
                           "exit_code": int(code) if code.lstrip("-").isdigit() else None})

    return [start_background_command, read_background_output, list_background_commands, stop_background_command]
