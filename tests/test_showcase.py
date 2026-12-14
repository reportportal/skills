"""Tests for the showcase: scenarios, rendering and skills/rp-reporter-build/scripts/check_showcase.py."""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "check_showcase", ROOT / "skills/rp-reporter-build/scripts/check_showcase.py")
cs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cs)

SCENARIOS = json.loads((ROOT / "skills/rp-reporter-build/assets/showcase/scenarios.json").read_text())
BY_ID = {s["id"]: s for s in SCENARIOS["scenarios"]}
POLICY = SCENARIOS["policy"]
GOLDEN = json.loads((ROOT / "showcase/golden/6.0.0.json").read_text())["scenarios"]


def launch(status="FAILED", executions=None, defects=None):
    return {"id": 1, "name": "skills-showcase-r1-x", "status": status,
            "statistics": {"executions": executions or {"total": 1, "failed": 1},
                           "defects": defects if defects is not None else {"to_investigate": {"total": 1, "ti001": 1}}}}


def item(iid, name, status, *, type_="STEP", retries=(), issue="ti001", start="2026-12-14T10:00:00.000Z"):
    return {"id": iid, "name": name, "type": type_, "status": status, "hasStats": True, "startTime": start,
            "issue": {"issueType": issue} if issue else None,
            "retries": [{"id": 100 + n, "status": s, "startTime": f"2026-12-14T09:00:0{n}.000Z"}
                        for n, s in enumerate(retries)]}


class HelpersTest(unittest.TestCase):
    def test_slug_ignores_style(self) -> None:
        for name in ("TestRetryThenPass", "test_retry_then_pass", "retry then pass", "Retry-Then-Pass"):
            self.assertEqual(cs.slug(name), "retrythenpass", name)
        self.assertEqual(cs.slug("test"), "test")

    def test_issue_group_and_defects(self) -> None:
        self.assertEqual(cs.issue_group({"issueType": "ti001"}), "ti")
        self.assertIsNone(cs.issue_group(None))
        self.assertEqual(cs.defects({"defects": {"to_investigate": {"total": 2}, "product_bug": {"total": 0}}}),
                         {"to_investigate": 2})

    def test_wrappers_are_not_compared(self) -> None:
        keys = [i["key"] for i in cs.keyed(BY_ID["retry-then-pass"]["reference"]["items"])]
        self.assertEqual(keys, ["test"])


class ObserveAndCompareTest(unittest.TestCase):
    def failed_tree(self, **kw):
        items = [item(1, "failed suite", "FAILED", type_="SUITE", issue=None),
                 item(2, kw.pop("name", "TestFailed"), kw.pop("status", "FAILED"), **kw)]
        logs = {2: [{"id": 1, "time": "t1", "level": "info", "message": "showcase: before failure"},
                    {"id": 2, "time": "t2", "level": "error", "message": "main_test.go:12: showcase: expected 1, got 2"}]}
        return cs.observe_tree(BY_ID["failed"], launch(), items, logs)

    def test_conformant_reporter_matches_the_golden(self) -> None:
        self.assertEqual(cs.compare(GOLDEN["failed"], self.failed_tree(), POLICY), [])

    def test_extra_wrapper_levels_do_not_matter(self) -> None:
        tree = self.failed_tree()
        items = [item(1, "package", "FAILED", type_="SUITE", issue=None),
                 item(3, "file", "FAILED", type_="TEST", issue=None), item(2, "failed", "FAILED")]
        tree2 = cs.observe_tree(BY_ID["failed"], launch(), items, {2: []})
        self.assertEqual(tree["items"]["test"]["status"], tree2["items"]["test"]["status"])

    def test_wrong_status_is_a_must_difference(self) -> None:
        diffs = cs.compare(GOLDEN["failed"], self.failed_tree(status="PASSED", issue=None), POLICY)
        paths = {d["path"]: d for d in diffs}
        self.assertEqual(paths["items.test.status"]["requirement"], "RPI-STATUS-002")
        self.assertEqual(paths["items.test.status"]["level"], "MUST")
        self.assertIn("items.test.issue", paths)

    def test_wrong_type_is_a_should_difference(self) -> None:
        diffs = cs.compare(GOLDEN["failed"], self.failed_tree(type_="TEST"), POLICY)
        self.assertEqual([(d["path"], d["level"]) for d in diffs], [("items.test.type", "SHOULD")])
        results = {"failed": {"result": "differ", "differences": diffs}}
        self.assertEqual(cs.exit_code(results, strict=False), 0)
        self.assertEqual(cs.exit_code(results, strict=True), 1)

    def test_missing_error_log_is_reported(self) -> None:
        items = [item(2, "failed", "FAILED")]
        tree = cs.observe_tree(BY_ID["failed"], launch(), items, {2: []})
        diffs = cs.compare(GOLDEN["failed"], tree, POLICY)
        self.assertEqual({d["requirement"] for d in diffs}, {"RPI-LOG-006"})

    def test_missing_item(self) -> None:
        tree = cs.observe_tree(BY_ID["failed"], launch(), [item(1, "something else", "FAILED")], {})
        diffs = cs.compare(GOLDEN["failed"], tree, POLICY)
        self.assertEqual(diffs[0]["path"], "items.test")

    def test_retries_folded_or_not(self) -> None:
        ok = [item(2, "retry_then_pass", "PASSED", retries=("FAILED", "FAILED"), issue=None)]
        stats = {"executions": {"total": 1, "passed": 1}, "defects": {}}
        lch = {"id": 1, "status": "PASSED", "statistics": stats}
        logs = {2: [{"id": 1, "time": "t", "level": "info", "message": "showcase: attempt passed"}]}
        tree = cs.observe_tree(BY_ID["retry-then-pass"], lch, ok, logs)
        self.assertEqual(cs.compare(GOLDEN["retry-then-pass"], tree, POLICY), [])
        # a reporter that does not link the attempts: three visible items, three executions
        broken = [item(n, "retry then pass", s, start=f"2026-12-14T10:00:0{n}.000Z", issue=None)
                  for n, s in ((2, "FAILED"), (3, "FAILED"), (4, "PASSED"))]
        lch2 = {"id": 1, "status": "FAILED",
                "statistics": {"executions": {"total": 3, "passed": 1, "failed": 2}, "defects": {}}}
        diffs = cs.compare(GOLDEN["retry-then-pass"], cs.observe_tree(BY_ID["retry-then-pass"], lch2, broken, logs),
                           POLICY)
        self.assertIn("items.test.visible", {d["path"] for d in diffs})
        self.assertIn("RPI-RETRY-001", {d["requirement"] for d in diffs})


class ManifestAndSummaryTest(unittest.TestCase):
    def test_applicable(self) -> None:
        retry = BY_ID["retry-then-pass"]
        self.assertEqual(cs.applicable(retry, None), (True, None))
        self.assertFalse(cs.applicable(retry, {"provides": []})[0])
        self.assertTrue(cs.applicable(retry, {"provides": ["retries"]})[0])
        self.assertEqual(cs.applicable(BY_ID["passed"], {"provides": [], "skip": {"passed": "why"}}), (False, "why"))

    def test_summary_fails_cited_and_missing(self) -> None:
        results = {"failed": {"result": "differ", "differences": [
                       {"path": "items.test.type", "requirement": "RPI-ITEM-003", "level": "SHOULD"}]},
                   "passed": {"result": "missing"},
                   "retry-then-pass": {"result": "not_applicable", "reason": "x"}}
        summary = cs.summarise(results, BY_ID)
        self.assertEqual(summary["RPI-ITEM-003"]["result"], "fail")
        self.assertEqual(summary["RPI-LAUNCH-002"]["result"], "fail")  # passed is missing
        self.assertNotIn("RPI-RETRY-001", summary)
        self.assertEqual(cs.exit_code(results, strict=False), 1)


class RenderTest(unittest.TestCase):
    def test_rendered_files_are_current(self) -> None:
        run = subprocess.run([sys.executable, str(ROOT / "scripts/render_showcase.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_every_golden_covers_every_scenario(self) -> None:
        for path in (ROOT / "showcase/golden").glob("*.json"):
            golden = json.loads(path.read_text())
            self.assertEqual(set(golden["scenarios"]), set(BY_ID), path.name)

    def test_golden_is_not_mutated_by_compare(self) -> None:
        before = copy.deepcopy(GOLDEN)
        cs.compare(GOLDEN["failed"], GOLDEN["passed"], POLICY)
        self.assertEqual(before, GOLDEN)


if __name__ == "__main__":
    unittest.main()
