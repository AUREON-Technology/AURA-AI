"""How a suite container ended is kept, not forgotten with ``docker run --rm`` (api-conformance
exited 137 in release run 81059cf and nothing said why)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aura_assurance import container_diag
from aura_assurance.config import Registry, Suite
from aura_assurance.model import Status
from aura_assurance.runner import Runner


class Parsing(unittest.TestCase):
    def test_sizes_in_the_forms_docker_prints(self) -> None:
        self.assertEqual(512 * 1024**2, container_diag.parse_size("512MiB"))
        self.assertEqual(int(1.5 * 1024**3), container_diag.parse_size("1.5GiB"))
        self.assertEqual(2 * 10**6, container_diag.parse_size("2MB"))
        self.assertIsNone(container_diag.parse_size("--"))
        self.assertIsNone(container_diag.parse_size(""))

    def test_mem_usage_is_used_over_limit(self) -> None:
        self.assertEqual((300 * 1024**2, int(7.6 * 1024**3)), container_diag.parse_mem_usage("300MiB / 7.6GiB"))
        self.assertEqual((None, None), container_diag.parse_mem_usage("garbage"))

    def test_host_available_memory_from_meminfo(self) -> None:
        text = "MemTotal:  8000000 kB\nMemAvailable:   123456 kB\n"
        self.assertEqual(123456 * 1024, container_diag.host_available_bytes(text))
        self.assertIsNone(container_diag.host_available_bytes("MemTotal: 1 kB\n"))


class Watching(unittest.TestCase):
    def test_peak_and_lowest_are_kept_as_samples_arrive(self) -> None:
        watcher = container_diag.Watcher("c")
        for usage, free in (("100MiB / 4GiB", 900), ("900MiB / 4GiB", 300), ("400MiB / 4GiB", 700)):
            watcher.observe(usage, free * 1024**2)
        watcher.observe("not a size", None)  # a bad sample changes nothing
        self.assertEqual(900 * 1024**2, watcher.peak_used)
        self.assertEqual(4 * 1024**3, watcher.limit)
        self.assertEqual(300 * 1024**2, watcher.host_min_available)

    def test_summary_names_only_what_the_daemon_recorded(self) -> None:
        watcher = container_diag.Watcher("c")
        watcher.observe("2GiB / 7GiB", 100 * 1024**2)
        text = container_diag.summary(container_diag.describe(137, True, watcher))
        self.assertIn("OOMKilled=true", text)
        self.assertIn("2048 MiB of 7168 MiB", text)
        unknown = container_diag.summary(container_diag.describe(137, None, container_diag.Watcher("c")))
        self.assertIn("could not be read", unknown)
        self.assertIn("unknown", unknown)


class InTheRunnersReason(unittest.TestCase):
    def test_an_exit_137_carries_the_container_facts_and_writes_them_down(self) -> None:
        suite = Suite(id="c", title="c", category="api", subsystem="backend", command=("x",), runner="container",
                      image="img:1", parser="junit")  # junit with no xml: the api-conformance shape
        run_dir = Path(tempfile.mkdtemp())
        runner = Runner(Registry(profiles={}, suites={"c": suite}, images={}), run_dir, "r1", {}, say=lambda _: None)
        out = run_dir / "suites" / "c"
        out.mkdir(parents=True)
        watcher = container_diag.Watcher("c")
        watcher.observe("3GiB / 7GiB", 50 * 1024**2)
        with mock.patch.object(container_diag, "oom_killed", lambda name: True):
            runner._record_container_facts(suite, out, "c", 137, watcher)
        self.assertTrue((out / "container-diagnostics.json").exists())
        from aura_assurance.model import SuiteResult
        result = SuiteResult(id="c", title="c", category="api", subsystem="backend", severity="medium",
                             required=False)
        runner._collect(suite, result, out, 137, "")
        self.assertEqual(Status.ERROR, result.status)
        self.assertIn("exit 137", result.reason)
        self.assertIn("OOMKilled=true", result.reason)


if __name__ == "__main__":
    unittest.main()
