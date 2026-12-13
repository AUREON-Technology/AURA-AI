"""The ``docker run`` lines the harness builds, pinned. Standard library only.

Nightly assurance found two of them wrong: k6 ran as root, leaving a result file the runner could
not rewrite (every k6 suite "exit 1 with no failing test reported" with its thresholds passing),
and Schemathesis had no memory cap, so ``--checks all`` grew to ~10.9 GiB on a 16 GiB runner.
"""

from __future__ import annotations

import importlib.util
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from aura_assurance import config, container_diag, runner as runner_module
from aura_assurance.config import ConfigError, Registry, Suite, load_registry
from aura_assurance.runner import Runner

QA = Path(__file__).resolve().parents[1]


def _load_run_k6():
    spec = importlib.util.spec_from_file_location("run_k6", QA / "performance" / "run_k6.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


run_k6 = _load_run_k6()


def _value_after(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1]


class K6Command(unittest.TestCase):
    def test_posix_runs_k6_as_the_invoking_user(self) -> None:
        fake = types.SimpleNamespace(name="posix", getuid=lambda: 1001, getgid=lambda: 121)
        with mock.patch.object(run_k6, "os", fake):
            argv = run_k6.k6_command(Path("/tmp/out"))
        self.assertEqual("1001:121", _value_after(argv, "--user"))
        self.assertEqual(1, argv.count("--user"))

    def test_windows_keeps_root(self) -> None:
        fake = types.SimpleNamespace(name="nt")  # no getuid there; it must not be called
        with mock.patch.object(run_k6, "os", fake):
            argv = run_k6.k6_command(Path("/tmp/out"))
        self.assertEqual("0", _value_after(argv, "--user"))

    def test_mounts_and_values_stay_as_they_were(self) -> None:
        argv = run_k6.k6_command(Path("/tmp/out"))
        self.assertEqual(["docker", "run", "--rm"], argv[:3])
        self.assertIn(f"{QA / 'performance'}:/scripts:ro", argv)
        self.assertIn("/tmp/out:/out", argv)
        self.assertEqual([run_k6.K6, "run", "/scripts/scenarios.js"], argv[-3:])
        # Secrets travel by name in the environment, never as NAME=value on the command line.
        names = [argv[i + 1] for i, a in enumerate(argv) if a == "-e"]
        self.assertIn("AURA_QA_JWT_SECRET", names)
        self.assertTrue(all("=" not in name for name in names))

    def test_result_is_replaced_even_when_the_old_file_is_read_only(self) -> None:
        folder = Path(tempfile.mkdtemp())
        result = folder / "result.json"
        result.write_text('{"metrics": {}}', encoding="utf-8")
        result.chmod(0o444)  # what a root-owned 0644 file is to a non-root runner
        run_k6.replace_text(result, '{"metrics": {"limits": {}}}')
        self.assertEqual('{"metrics": {"limits": {}}}', result.read_text(encoding="utf-8"))
        self.assertEqual(["result.json"], sorted(p.name for p in folder.iterdir()))


class MemoryCap(unittest.TestCase):
    def _argv(self, suite: Suite) -> list[str]:
        run_dir = Path(tempfile.mkdtemp())
        runner = Runner(Registry(profiles={}, suites={suite.id: suite}, images={}), run_dir, "r1", {},
                        say=lambda _: None)
        out = run_dir / "suites" / suite.id
        out.mkdir(parents=True)
        seen: list[list[str]] = []

        class Process:
            pid = 1

            def __init__(self, cmd, **_kwargs) -> None:
                seen.append(cmd)

            def wait(self, timeout=None) -> int:
                return 0

        with mock.patch.object(Runner, "ensure_image", lambda self, name: (name, "")), \
                mock.patch.object(Runner, "source_mount", lambda self, image: "/src"), \
                mock.patch.object(Runner, "_record_container_facts", lambda *a: None), \
                mock.patch.object(runner_module.subprocess, "Popen", Process), \
                mock.patch.object(runner_module, "_run", lambda *a, **k: None), \
                mock.patch.object(container_diag, "Watcher", mock.MagicMock()), \
                mock.patch.object(container_diag, "remove", lambda name: None):
            runner._invoke(suite, out)
        self.assertEqual(1, len(seen))
        return seen[0]

    def test_a_capped_suite_gets_memory_and_swap_at_the_same_figure(self) -> None:
        suite = Suite(id="c", title="c", category="api", subsystem="backend", command=("x",),
                      runner="container", image="img:1", memory="6g")
        argv = self._argv(suite)
        self.assertEqual("6g", _value_after(argv, "--memory"))
        self.assertEqual("6g", _value_after(argv, "--memory-swap"))
        self.assertLess(argv.index("--memory"), argv.index("img:1"))  # a docker option, not the command's

    def test_no_cap_unless_asked(self) -> None:
        suite = Suite(id="c", title="c", category="api", subsystem="backend", command=("x",),
                      runner="container", image="img:1")
        self.assertNotIn("--memory", self._argv(suite))

    def test_api_conformance_is_capped(self) -> None:
        suite = load_registry().suites["api-conformance"]
        self.assertTrue(config.MEMORY.fullmatch(suite.memory))

    def test_a_bad_cap_is_refused_when_the_registry_loads(self) -> None:
        for runner, memory in (("container", "6 GiB"), ("container", "0g"), ("host", "6g")):
            text = (f'[[suite]]\nid = "c"\ntitle = "c"\ncategory = "api"\nsubsystem = "backend"\n'
                    f'command = ["x"]\nrunner = "{runner}"\nimage = "img:1"\nmemory = "{memory}"\n')
            path = Path(tempfile.mkdtemp()) / "suites.toml"
            path.write_text(text, encoding="utf-8")
            with self.subTest(runner=runner, memory=memory), self.assertRaises(ConfigError):
                load_registry(path)


if __name__ == "__main__":
    unittest.main()
