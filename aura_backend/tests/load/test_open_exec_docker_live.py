"""ADR-036 group B against a real Docker sandbox: project code cannot read the gateway's secrets.

``generate_and_run_tests`` runs caller-supplied test code. The test below plants a secret in *this*
process's environment (standing in for the gateway) and has the test code try to read it through
``/proc/1/environ`` and its own environment. In a container, PID 1 is the container's own process, so
neither shows the secret.

Opt-in, needs a reachable Docker daemon and the sandbox image (skips cleanly otherwise):

    pytest tests/load/test_open_exec_docker_live.py -m load -s
"""

from __future__ import annotations

import json
import os

import pytest

from aura_core.adapters.docker_sandbox import DockerSandboxRunner, docker_available
from aura_core.ports.runtime import ToolContext
from aura_core.tools.open_exec import build_open_exec_tools

pytestmark = pytest.mark.load

_IMAGE = os.environ.get("AURA_SANDBOX_TEST_IMAGE", "python:3.12-slim")
_SECRET = "gateway-secret-do-not-leak-7f3a"

_PROBE = (
    "import os\n"
    "from module_under_test import is_on\n\n\n"
    "def test_cannot_see_the_gateway_environment():\n"
    "    assert is_on() is True\n"
    "    own = ' '.join(f'{k}={v}' for k, v in os.environ.items())\n"
    f"    assert {_SECRET!r} not in own\n"
    "    try:\n"
    "        with open('/proc/1/environ', 'rb') as fh:\n"
    "            init_env = fh.read().decode(errors='ignore')\n"
    "    except OSError:\n"
    "        init_env = ''\n"
    f"    assert {_SECRET!r} not in init_env\n"
)


@pytest.fixture
def runner(monkeypatch) -> DockerSandboxRunner:
    if not docker_available():
        pytest.skip("not runnable: no reachable Docker daemon")
    import docker

    client = docker.from_env()
    try:
        client.images.get(_IMAGE)
    except Exception:
        try:
            client.images.pull(_IMAGE)
        except Exception as exc:
            pytest.skip(f"image {_IMAGE!r} not cached and could not be pulled: {exc}")
    finally:
        client.close()
    monkeypatch.setenv("AURA_TEST_GATEWAY_SECRET", _SECRET)
    return DockerSandboxRunner(image=_IMAGE, network="", memory_limit="256m", cpu_limit=0.5)


async def test_test_code_cannot_read_the_gateway_secret_in_a_real_sandbox(runner, user) -> None:
    tools = {t.spec.name: t for t in build_open_exec_tools(runner)}
    ctx = ToolContext(user_id=user, correlation_id="live-1", deadline_s=120.0)
    out = json.loads(
        await tools["generate_and_run_tests"].execute(
            {
                "source_code": "def is_on():\n    return True\n",
                "module_import_path": "module_under_test",
                "custom_test_code": _PROBE,
                "timeout_s": 60,
            },
            ctx,
        )
    )
    assert out["execution"]["counts"]["passed"] >= 1, out
    assert out["execution"]["counts"].get("failed", 0) == 0, out
