"""Unit tests for the pure helpers in scripts/probe_server.py (no server needed).

Run: python3 -m unittest discover -s tests
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("probe_server", ROOT / "scripts/probe_server.py")
ps = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ps)


class SandboxTest(unittest.TestCase):
    def test_flag_or_env_required(self):
        self.assertFalse(ps.sandbox_confirmed([], {}))
        self.assertFalse(ps.sandbox_confirmed([], {"RP_PROBE_SANDBOX": "yes"}))
        self.assertTrue(ps.sandbox_confirmed(["--sandbox"], {}))
        self.assertTrue(ps.sandbox_confirmed([], {"RP_PROBE_SANDBOX": "1"}))


class PathTest(unittest.TestCase):
    def test_project_is_quoted(self):
        self.assertEqual(ps.project_path("v1", "org.my project/x", "launch"), "/api/v1/org.my%20project%2Fx/launch")
        self.assertEqual(ps.project_path("v2", "org.proj", "item/1"), "/api/v2/org.proj/item/1")


class LaunchSelectionTest(unittest.TestCase):
    def test_name_has_prefix_and_run_id(self):
        self.assertEqual(ps.launch_name("ab12", "rerun-v1"), "skills-probe-ab12-rerun-v1")

    def test_only_prefixed_names_are_kept(self):
        content = [{"id": 1, "name": "skills-probe-x"}, {"id": 2, "name": "my skills-probe-x"},
                   {"id": 3, "name": "Skills-probe-x"}, {"id": 4, "name": None}, {"id": 5}]
        self.assertEqual([launch["id"] for launch in ps.own_launches(content)], [1])

    def test_paging(self):
        self.assertTrue(ps.has_next_page({"number": 1, "totalPages": 2}))
        self.assertFalse(ps.has_next_page({"number": 2, "totalPages": 2}))
        self.assertFalse(ps.has_next_page({"number": 1, "totalPages": 0}))
        self.assertFalse(ps.has_next_page(None))

    def test_chunks(self):
        self.assertEqual(ps.chunks([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])
        self.assertEqual(ps.chunks([], 50), [])


class PollTest(unittest.TestCase):
    def setUp(self):
        self.t = 0.0

    def clock(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds

    def test_returns_when_condition_met(self):
        values = iter([0, 1, 2, 3])
        value, met, waited = ps.poll(lambda: next(values), lambda v: v >= 2, timeout=10, interval=1,
                                     sleep=self.sleep, clock=self.clock)
        self.assertEqual((value, met, waited), (2, True, 2.0))

    def test_times_out_with_last_value(self):
        value, met, waited = ps.poll(lambda: "x", lambda v: False, timeout=3, interval=1,
                                     sleep=self.sleep, clock=self.clock)
        self.assertEqual((value, met, waited), ("x", False, 3.0))

    def test_zero_timeout_fetches_once(self):
        calls = []
        ps.poll(lambda: calls.append(1), lambda v: False, timeout=0, sleep=self.sleep, clock=self.clock)
        self.assertEqual(len(calls), 1)


class ProbeRegistryTest(unittest.TestCase):
    def test_every_probe_has_a_docstring(self):
        for name, fn in ps.PROBES.items():
            self.assertTrue((fn.__doc__ or "").strip(), name)

    def test_retry_variants(self):
        self.assertEqual(set(ps.RETRY_VARIANTS), {"start_only", "finish_repeats_retry",
                                                  "finish_repeats_stale_retryOf", "finish_only_retry"})


if __name__ == "__main__":
    unittest.main()
