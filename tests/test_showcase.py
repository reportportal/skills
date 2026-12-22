"""Tests for the showcase: scenarios, rendering and skills/rp-reporter-build/scripts/check_showcase.py."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import json
import os
import tempfile
import unicodedata
import subprocess
import sys
import unittest
from datetime import datetime, timezone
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
# What the server stored for the reference driver's launches (capture_showcase.py --record), cut to the
# fields observe_tree reads: the tests below replay real read-backs instead of hand-made ones.
READBACK = json.loads((ROOT / "tests/fixtures/showcase-readback-6.0.0.json").read_text(encoding="utf-8"))["scenarios"]


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replay(sid: str, mutate=None):
    """The recorded read-back of a scenario, optionally changed, reduced to its tree."""
    rb = copy.deepcopy(READBACK[sid])
    logs = {int(k): v for k, v in rb["logs"].items()}
    if mutate:
        mutate(rb["launch"], rb["items"], logs)
    return cs.observe_tree(BY_ID[sid], rb["launch"], rb["items"], logs)


def named(items: list[dict], name: str) -> dict:
    return next(i for i in items if i["name"] == name)


def diffs_of(sid: str, mutate=None) -> dict[str, dict]:
    found = cs.compare(GOLDEN[sid], replay(sid, mutate), cs.policy_for(POLICY, BY_ID[sid]))
    return {d["path"]: d for d in found}


def launch(status="FAILED", executions=None, defects=None):
    return {"id": 1, "name": "skills-showcase-r1-x", "status": status,
            "statistics": {"executions": executions or {"total": 1, "failed": 1},
                           "defects": defects if defects is not None else {"to_investigate": {"total": 1, "ti001": 1}}}}


def item(iid, name, status, *, type_="STEP", retries=(), issue="ti001", start="2026-12-14T10:00:00.000Z",
         path=None):
    return {"id": iid, "name": name, "type": type_, "status": status, "hasStats": True, "startTime": start,
            "path": path or str(iid),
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
    LOGS = {2: [{"id": 1, "time": "2026-12-14T10:00:01Z", "level": "info", "message": "showcase: before failure"},
                {"id": 2, "time": "2026-12-14T10:00:01.5Z", "level": "error",
                 "message": "main_test.go:12: showcase: expected 1, got 2"}]}

    def failed_tree(self, **kw):
        items = [item(1, "failed suite", "FAILED", type_="SUITE", issue=None),
                 item(2, kw.pop("name", "TestFailed"), kw.pop("status", "FAILED"), **kw)]
        logs = {2: [{"id": 1, "time": "t1", "level": "info", "message": "showcase: before failure"},
                    {"id": 2, "time": "t2", "level": "error", "message": "main_test.go:12: showcase: expected 1, got 2"}]}
        return cs.observe_tree(BY_ID["failed"], launch(), items, logs)

    def test_conformant_reporter_matches_the_golden(self) -> None:
        self.assertEqual(cs.compare(GOLDEN["failed"], self.failed_tree(), POLICY), [])

    def test_extra_wrapper_levels_do_not_matter(self) -> None:
        items = [item(1, "package", "FAILED", type_="SUITE", issue=None, path="1"),
                 item(3, "file", "FAILED", type_="TEST", issue=None, path="1.3"),
                 item(2, "failed", "FAILED", path="1.3.2")]
        tree = cs.observe_tree(BY_ID["failed"], launch(), items, self.LOGS)
        self.assertEqual(cs.compare(GOLDEN["failed"], tree, POLICY), [])

    def test_container_with_the_test_name_is_not_the_test(self) -> None:
        # class TestFailed around test_failed; describe('failed') around it('failed')
        items = [item(1, "TestFailed", "FAILED", type_="SUITE", issue=None, path="1"),
                 item(2, "test_failed", "FAILED", path="1.2", start="2026-12-14T10:00:00.5Z")]
        tree = cs.observe_tree(BY_ID["failed"], launch(), items, self.LOGS)
        self.assertEqual(cs.compare(GOLDEN["failed"], tree, POLICY), [])

    def test_error_log_on_a_nested_step_counts(self) -> None:
        items = [item(2, "failed", "FAILED", path="2"),
                 {**item(5, "step one", "FAILED", path="2.5", issue=None), "hasStats": False}]
        tree = cs.observe_tree(BY_ID["failed"], launch(), items, {2: self.LOGS[2][:1], 5: self.LOGS[2][1:]})
        self.assertEqual(cs.compare(GOLDEN["failed"], tree, POLICY), [])

    def test_two_launches_with_one_name(self) -> None:
        tree = cs.observe_tree(BY_ID["failed"], launch(), [item(2, "failed", "FAILED")], self.LOGS, launches=2)
        diffs = cs.compare(GOLDEN["failed"], tree, POLICY)
        self.assertEqual([(d["path"], d["requirement"]) for d in diffs], [("launch.count", "RPI-PAR-001")])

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
        self.assertEqual({(d["requirement"], d["level"]) for d in diffs}, {("RPI-LOG-006", "SHOULD"), (None, "INFO")})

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


class OrderingAndVersionTest(unittest.TestCase):
    def test_times_sort_as_times(self) -> None:
        a = {"id": 9, "startTime": "2026-12-14T10:00:00Z"}
        b = {"id": 1, "startTime": "2026-12-14T10:00:00.500Z"}
        c = {"id": 5, "startTime": 1797242400100}  # epoch milliseconds
        self.assertEqual([i["id"] for i in cs.by_start([b, a])], [9, 1])
        self.assertLess(cs.instant("2026-12-14T10:00:00.123Z"), cs.instant("2026-12-14T10:00:00.123456Z"))
        self.assertGreater(cs.instant(c["startTime"]), 0)

    def test_golden_falls_back_within_the_line(self) -> None:
        self.assertEqual(cs.pick_golden("6.0.0", ["6.0.0", "5.15.7"]), ("6.0.0", None))
        version, warning = cs.pick_golden("5.15.8", ["6.0.0", "5.15.7"])
        self.assertEqual(version, "5.15.7")
        self.assertIn("5.15.8", warning)
        self.assertEqual(cs.pick_golden("5.13.0", ["6.0.0", "5.15.7"]), (None, None))
        self.assertEqual(cs.pick_golden(None, ["6.0.0"]), (None, None))

    def test_slug_keeps_other_scripts(self) -> None:
        self.assertEqual(cs.slug("Тест_провален"), "тестпровален")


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
        summary = cs.summarise(results, BY_ID, POLICY)
        self.assertEqual(summary["RPI-ITEM-003"]["result"], "fail")
        self.assertEqual(summary["RPI-LAUNCH-002"]["result"], "fail")  # passed is missing
        self.assertNotIn("RPI-RETRY-001", summary)
        self.assertEqual(cs.exit_code(results, strict=False), 1)

    def test_no_expected_tree_is_not_a_pass(self) -> None:
        results = {"passed": {"result": "no_expected"}, "failed": {"result": "match", "differences": []}}
        self.assertEqual(cs.exit_code(results, strict=False), 2)
        self.assertNotIn("passed", {s for e in cs.summarise(results, BY_ID, POLICY).values() for s in e["scenarios"]})

    def test_info_differences_never_fail(self) -> None:
        results = {"skipped": {"result": "differ", "differences": [{"level": "INFO", "requirement": None}]}}
        self.assertEqual(cs.exit_code(results, strict=True), 0)

    def test_requirements_without_a_compared_field_are_not_passed(self) -> None:
        for s in BY_ID.values():
            checked = {r["requirement"] for r in cs.policy_for(POLICY, s).values()}
            self.assertLessEqual(set(s["covers"]), checked, s["id"])

    def test_summary_uses_the_scenario_rules(self) -> None:
        results = {"nested-steps": {"result": "differ", "differences": [
            {"path": "launch.executions", "requirement": "RPI-ITEM-004", "level": "SHOULD"}]}}
        summary = cs.summarise(results, BY_ID, POLICY)
        self.assertEqual(summary["RPI-ITEM-004"]["result"], "fail")
        self.assertEqual(summary["RPI-STATUS-002"]["result"], "pass")


class RenderTest(unittest.TestCase):
    def test_rendered_files_are_current(self) -> None:
        run = subprocess.run([sys.executable, str(ROOT / "scripts/render_showcase.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_manifest_text_counts_the_reporters_own_api(self) -> None:
        text = (ROOT / "skills/rp-reporter-build/references/showcase.md").read_text(encoding="utf-8")
        self.assertIn("counting an API the reporter itself offers to the tests", text)
        self.assertIn("`reported`", text)  # the informational values are in the check report

    def test_goldens_cover_known_scenarios(self) -> None:
        # A golden of a version that cannot be captured locally may lack the newest scenarios: the checker
        # reports those no_expected (exit 2) and capture_showcase.py warns until CI has captured them.
        # The newest golden, captured with every change, covers them all.
        for path in (ROOT / "showcase/golden").glob("*.json"):
            golden = json.loads(path.read_text())
            self.assertLessEqual(set(golden["scenarios"]), set(BY_ID), path.name)
        self.assertEqual(set(GOLDEN), set(BY_ID), "6.0.0.json")
        self.assertEqual(set(READBACK), set(BY_ID), "the recorded read-backs")

    def test_scenario_rules_need_a_tree_requirement(self) -> None:
        render = load_script("render_showcase")
        reqs = render.catalog()
        errors: list[str] = []
        rules = render.scenario_compare("x", {"items.test.status": "RPI-STATUS-005", "items.test.nameLength": None},
                                        {"test"}, reqs, errors)
        self.assertEqual(errors, [])
        self.assertEqual(rules["items.test.status"], {"requirement": "RPI-STATUS-005", "level": "SHOULD"})
        self.assertEqual(rules["items.test.nameLength"]["level"], "INFO")
        rules = render.scenario_compare("x", {"items.test.status": {"requirement": "RPI-STATUS-005",
                                                                    "except": ["PASSED"]}},
                                        {"test"}, reqs, errors, POLICY)
        self.assertEqual(rules["items.test.status"]["except"],
                         {"values": ["PASSED"], "requirement": "RPI-STATUS-002", "level": "MUST"})
        render.scenario_compare("x", {"items.test.nameLength": "RPI-LOG-004", "items.other.status": None,
                                      "item.colour": None}, {"test"}, reqs, errors)
        self.assertEqual(len(errors), 3, errors)
        self.assertTrue(any("not verified by tree" in e for e in errors), errors)

    def test_golden_is_not_mutated_by_compare(self) -> None:
        before = copy.deepcopy(GOLDEN)
        cs.compare(GOLDEN["failed"], GOLDEN["passed"], POLICY)
        self.assertEqual(before, GOLDEN)


class RecordedReadbackTest(unittest.TestCase):
    """The recorded read-backs reproduce the golden; a changed read-back fails on the right requirement."""

    def test_readbacks_reproduce_the_golden(self) -> None:
        for sid in READBACK:
            with self.subTest(sid):
                self.assertEqual(replay(sid), GOLDEN[sid])
                self.assertEqual(diffs_of(sid), {})

    def test_parameters_found_by_value_whatever_the_name(self) -> None:
        def rename(launch, items, logs):
            for i in items:
                if i["parameters"]:
                    i["name"] = f"[{i['parameters'][0]['value']}] word"  # JUnit display name
        self.assertEqual(diffs_of("parametrized", rename), {})

    def test_parameters_missing_or_renamed(self) -> None:
        def in_name_only(launch, items, logs):
            for i in items:
                if i["parameters"]:
                    i["name"] = f"test_parametrized[{i['parameters'][0]['value']}]"
                    i["parameters"] = []
        found = diffs_of("parametrized", in_name_only)
        self.assertEqual(found["items.alpha.parameters"]["requirement"], "RPI-ID-004")
        self.assertEqual(set(found), {"items.alpha.parameters", "items.beta.parameters"})

        def dropped(launch, items, logs):
            for i in items:
                i["parameters"] = []
        found = diffs_of("parametrized", dropped)  # found by their order among items with the test's name
        self.assertEqual({d["requirement"] for d in found.values()}, {"RPI-ID-004"})
        self.assertEqual(set(found), {"items.alpha.parameters", "items.beta.parameters"})

        def collapsed(launch, items, logs):  # both runs reported as one item without parameters
            items[:] = [i for i in items if not (i["parameters"] and i["parameters"][0]["value"] == "beta")]
            for i in items:
                i["parameters"] = []
            launch["statistics"]["executions"] = {"total": 1, "passed": 1}
        found = diffs_of("parametrized", collapsed)
        self.assertEqual(found["launch.executions"]["requirement"], "RPI-ID-004")
        self.assertEqual(found["items.beta"]["requirement"], "RPI-ID-004")
        self.assertEqual({d["level"] for d in found.values()}, {"SHOULD"})

    def test_parameters_extra_and_quoted(self) -> None:
        def extra(launch, items, logs):
            for n, i in enumerate(i for i in items if i["parameters"]):
                i["parameters"] = [{"key": "word", "value": repr(i["parameters"][0]["value"])},
                                   {"key": "index", "value": str(n)}]
        self.assertEqual(diffs_of("parametrized", extra), {})

        def by_position(launch, items, logs):
            for i in items:
                for p in i["parameters"]:
                    p["key"] = "0"
        found = diffs_of("parametrized", by_position)
        self.assertEqual({(k, d["level"]) for k, d in found.items()},
                         {("items.alpha.parameters.keys", "INFO"), ("items.beta.parameters.keys", "INFO")})

        def blank_key(launch, items, logs):
            next(i for i in items if i["parameters"])["parameters"][0]["key"] = " "
        self.assertEqual(diffs_of("parametrized", blank_key)["items.alpha.parameters"]["level"], "SHOULD")

    def test_nested_steps_counted_as_tests(self) -> None:
        def counted(launch, items, logs):
            for name in ("step one", "step two"):
                named(items, name)["hasStats"] = True
            named(items, "step two")["issue"] = {"issueType": "ti001"}
            launch["statistics"]["executions"] = {"total": 3, "passed": 1, "failed": 2}
            launch["statistics"]["defects"] = {"to_investigate": {"total": 2, "ti001": 2}}
        found = diffs_of("nested-steps", counted)
        self.assertEqual({d["requirement"] for d in found.values() if d["level"] != "INFO"}, {"RPI-ITEM-004"})
        self.assertEqual(found["items.two.issue"]["level"], "INFO")
        self.assertIn("launch.executions", found)
        self.assertEqual(found["items.one.hasStats"]["level"], "SHOULD")

    def test_nested_steps_flattened_into_logs(self) -> None:
        def flat(launch, items, logs):
            for name in ("step one", "step two"):
                i = named(items, name)
                logs.setdefault(named(items, "nested steps")["id"], []).extend(logs.pop(i["id"], []))
                items.remove(i)
        found = diffs_of("nested-steps", flat)
        self.assertEqual(set(found), {"items.one", "items.two"})
        self.assertEqual({d["requirement"] for d in found.values()}, {"RPI-ITEM-004"})

    def test_nested_failure_logged_on_the_test(self) -> None:
        def on_test(launch, items, logs):
            test, step = named(items, "nested steps"), named(items, "step two")
            logs.setdefault(test["id"], []).extend(logs.pop(step["id"]))
        found = diffs_of("nested-steps", on_test)
        self.assertEqual({(k, d["level"]) for k, d in found.items()}, {("items.two.logs", "INFO")})

    def test_hook_reported_as_a_step(self) -> None:
        def as_step(launch, items, logs):
            named(items, "before each").update(type="STEP", name="before_each")
        found = diffs_of("hook-failure", as_step)
        self.assertEqual(found["items.hook.type"]["requirement"], "RPI-ITEM-005")

    def test_hook_found_by_type_and_family(self) -> None:
        def renamed(launch, items, logs):
            named(items, "before each").update(type="BEFORE_TEST", name="setUp")
        found = diffs_of("hook-failure", renamed)
        self.assertEqual({(k, d["level"]) for k, d in found.items()}, {("items.hook.type", "INFO")})

    def test_several_hooks(self) -> None:
        # one item per fixture: a passing BEFORE_SUITE, and the failing hook under another BEFORE_* type and name
        def fixtures(launch, items, logs):
            hook = named(items, "before each")
            hook.update(type="BEFORE_TEST", name="db_fixture")
            items.insert(0, {**hook, "id": 999, "name": "session", "type": "BEFORE_SUITE", "status": "PASSED",
                             "issue": None, "startTime": "2000-01-01T00:00:00.000Z", "path": "999"})
        found = diffs_of("hook-failure", fixtures)
        self.assertNotIn("items.hook.status", found)
        self.assertEqual({d["level"] for d in found.values()}, {"INFO"})
        results = {"hook-failure": {"result": "differ", "differences": list(found.values())}}
        self.assertEqual(cs.exit_code(results, strict=True), 0)

    def test_hook_failure_shown_on_the_test(self) -> None:
        # pytest without fixture items: no hook item, the guarded test fails with the setup error
        def on_test(launch, items, logs):
            hook = named(items, "before each")
            items.remove(hook)
            test = named(items, "guarded")
            test["status"] = "FAILED"
            logs[test["id"]] = logs.pop(hook["id"])
            launch["statistics"]["executions"] = {"total": 1, "failed": 1}
            launch["statistics"]["defects"] = {"to_investigate": {"total": 1, "ti001": 1}}
        found = diffs_of("hook-failure", on_test)
        self.assertTrue(found)
        self.assertEqual({d["level"] for d in found.values()}, {"INFO"})
        results = {"hook-failure": {"result": "differ", "differences": list(found.values())}}
        self.assertEqual(cs.exit_code(results, strict=True), 0)

    def test_hook_failure_that_shows_nowhere(self) -> None:
        def hidden(launch, items, logs):
            named(items, "before each")["status"] = "PASSED"
            named(items, "guarded")["status"] = "PASSED"
            launch["status"] = "PASSED"
        found = diffs_of("hook-failure", hidden)
        self.assertEqual((found["launch.status"]["requirement"], found["launch.status"]["level"]),
                         ("RPI-STATUS-002", "MUST"))  # PASSED: the rule's exception
        self.assertEqual(found["either.failed"]["requirement"], "RPI-ITEM-005")

    def test_hook_failure_shown_only_as_a_skip(self) -> None:
        def skip_only(launch, items, logs):
            hook = named(items, "before each")
            items.remove(hook)
            logs.pop(hook["id"], None)
            launch["statistics"]["defects"] = {"to_investigate": {"total": 1, "ti001": 1}}
        found = diffs_of("hook-failure", skip_only)
        self.assertEqual({k: (d["requirement"], d["level"]) for k, d in found.items() if d["level"] != "INFO"},
                         {"either.failed": ("RPI-ITEM-005", "SHOULD"), "either.logs": ("RPI-LOG-006", "SHOULD")})
        results = {"hook-failure": {"result": "differ", "differences": list(found.values())}}
        self.assertEqual(cs.exit_code(results, strict=True), 1)
        self.assertEqual(cs.summarise(results, BY_ID, POLICY)["RPI-LOG-006"]["result"], "fail")

    def test_passing_suite_hook_and_failure_on_the_test(self) -> None:
        def suite_hook(launch, items, logs):
            hook, test = named(items, "before each"), named(items, "guarded")
            hook.update(type="BEFORE_SUITE", name="session", status="PASSED", issue=None)
            test["status"] = "FAILED"
            logs[test["id"]] = logs.pop(hook["id"])
            launch["statistics"]["executions"] = {"total": 1, "failed": 1}
        found = diffs_of("hook-failure", suite_hook)
        self.assertNotIn("items.hook.status", found)
        self.assertEqual({d["level"] for d in found.values()}, {"INFO"})
        results = {"hook-failure": {"result": "differ", "differences": list(found.values())}}
        self.assertEqual(cs.exit_code(results, strict=True), 0)

    def test_timeout_reported_as_failed(self) -> None:
        def failed(launch, items, logs):
            named(items, "timeout").update(status="FAILED", issue={"issueType": "ti001"})
            launch["statistics"]["defects"] = {"to_investigate": {"total": 1, "ti001": 1}}
        found = diffs_of("timeout", failed)
        self.assertEqual({(d["requirement"], d["level"]) for d in found.values()}, {("RPI-STATUS-005", "SHOULD")})
        self.assertEqual(set(found), {"items.test.status", "items.test.issue", "launch.defects"})
        results = {"timeout": {"result": "differ", "differences": list(found.values())}}
        self.assertEqual((cs.exit_code(results, strict=False), cs.exit_code(results, strict=True)), (0, 1))

    def test_panic_without_its_error_or_as_skipped(self) -> None:
        def no_error(launch, items, logs):
            test = named(items, "panic")
            logs[test["id"]] = [g for g in logs[test["id"]] if g["level"] != "error"]
        self.assertEqual(diffs_of("panic", no_error)["items.test.logs"]["requirement"], "RPI-LOG-006")

        def skipped(launch, items, logs):
            named(items, "panic")["status"] = "SKIPPED"
        self.assertEqual(diffs_of("panic", skipped)["items.test.status"]["level"], "MUST")

    def test_matching_scenarios_report_their_informational_values(self) -> None:
        # showcase.md promises the stored name length, the stored file and the kept attributes "reported"
        for sid, key in (("long-names", "items.test.nameLength"), ("attachments", "items.test.logs.file"),
                         ("many-attributes", "launch.attributes")):
            rb = READBACK[sid]

            class Fake:
                def read(self, name, timeout, files=False, rb=rb):
                    return [rb["launch"]], True, rb["items"], {int(k): v for k, v in rb["logs"].items()}

            with self.subTest(sid):
                res = cs.check_one(Fake(), BY_ID[sid], GOLDEN[sid], "n", cs.policy_for(POLICY, BY_ID[sid]), 1.0)
                self.assertEqual(res["result"], "match")
                self.assertIn(key, res["reported"])
        res = cs.check_one(type("F", (), {"read": lambda self, n, t, files=False: (
            [READBACK["passed"]["launch"]], True, READBACK["passed"]["items"],
            {int(k): v for k, v in READBACK["passed"]["logs"].items()})})(),
            BY_ID["passed"], GOLDEN["passed"], "n", cs.policy_for(POLICY, BY_ID["passed"]), 1.0)
        self.assertNotIn("reported", res)  # nothing scenario-specific to report
        self.assertEqual(cs.exit_code({"passed": res}, False), 0)

    def test_interrupted_run_left_in_progress(self) -> None:
        rb = copy.deepcopy(READBACK["interrupted"])
        rb["launch"]["status"] = "IN_PROGRESS"
        named(rb["items"], "interrupted").update(status="IN_PROGRESS", issue=None)
        rb["items"].remove(named(rb["items"], "completed"))  # its requests were lost with the process

        class Fake:
            def read(self, name, timeout, files=False):
                return [rb["launch"]], False, rb["items"], {int(k): v for k, v in rb["logs"].items()}

        res = cs.check_one(Fake(), BY_ID["interrupted"], GOLDEN["interrupted"], "n",
                           cs.policy_for(POLICY, BY_ID["interrupted"]), 1.0)
        found = {d["path"]: d for d in res["differences"]}
        self.assertEqual(res["result"], "differ")
        self.assertLessEqual({"launch.finished", "launch.status", "items.interrupted.status"}, set(found))
        self.assertEqual({found[k]["requirement"] for k in ("launch.finished", "launch.status",
                                                             "items.interrupted.status")}, {"RPI-FIN-003"})
        # the result of the test that had completed is lost: that is not a matter of the interrupt
        self.assertEqual((found["items.completed"]["requirement"], found["items.completed"]["level"]),
                         ("RPI-STATUS-002", "MUST"))
        summary = cs.summarise({"interrupted": res}, BY_ID, POLICY)
        self.assertEqual(summary["RPI-FIN-003"]["result"], "fail")

    def test_long_name_cut_or_refused(self) -> None:
        def own_cut(launch, items, logs):
            test = next(i for i in items if i["type"] == "STEP")
            test["name"] = "test_long_name_" + "x" * 985  # cut at 1000, unmarked
        found = diffs_of("long-names", own_cut)
        self.assertEqual({(k, d["level"]) for k, d in found.items()}, {("items.test.nameLength", "INFO")})

        def refused(launch, items, logs):  # sent uncut: the server answered 400, the test is lost
            items[:] = [i for i in items if i["type"] != "STEP"]
            launch["statistics"]["executions"] = {}
        found = diffs_of("long-names", refused)
        self.assertEqual(found["items.test"]["level"], "MUST")

    def test_attributes_kept_are_reported(self) -> None:
        def more_system(launch, items, logs):
            kept = [a for a in launch["attributes"] if a["key"] != "showcase-254"]
            for a in kept:
                if a["key"] == "showcase-1":
                    a["value"] = "x" * 512  # not cut by the reporter: the server's cut
            launch["attributes"] = kept
        self.assertEqual(diffs_of("many-attributes", more_system), {})  # within the server's bounds

        def none_kept(launch, items, logs):
            launch["attributes"] = []
        found = diffs_of("many-attributes", none_kept)
        self.assertEqual({(k, d["level"]) for k, d in found.items()}, {("launch.attributes", "INFO")})

    def test_attachment_lost_or_changed(self) -> None:
        def changed(launch, items, logs):
            for entries in logs.values():
                for g in entries:
                    if "file" in g:
                        g["file"] = {**g["file"], "size": 21, "sha256": "0" * 64}
        found = diffs_of("attachments", changed)
        self.assertEqual({(k, d["requirement"], d["level"]) for k, d in found.items()},
                         {("items.test.logs.file", "RPI-LOG-009", "SHOULD")})

        def plain(launch, items, logs):
            for entries in logs.values():
                for g in entries:
                    g.pop("file", None)
        self.assertIn("items.test.logs.file", diffs_of("attachments", plain))

    def test_unicode_mangled(self) -> None:
        def message(launch, items, logs):
            for entries in logs.values():
                for g in entries:
                    g["message"] = g["message"].encode("ascii", "replace").decode()
        found = diffs_of("unicode", message)
        self.assertEqual(found["items.test.logs"]["requirement"], "RPI-ITEM-007")

        def name(launch, items, logs):
            test = next(i for i in items if i["type"] == "STEP")
            test["name"] = test["name"].encode("ascii", "replace").decode()
        self.assertEqual((diffs_of("unicode", name)["items.test"]["requirement"],
                          diffs_of("unicode", name)["items.test"]["level"]), ("RPI-ITEM-007", "SHOULD"))

    def test_markdown_message_changed(self) -> None:
        def changed(fn):
            def mutate(launch, items, logs):
                for entries in logs.values():
                    for g in entries:
                        g["message"] = fn(g["message"])
            return mutate
        for title, fn in (("marker stripped", lambda m: m.replace("!!!MARKDOWN_MODE!!!", "")),
                          ("html-escaped", lambda m: m.replace("<", "&lt;").replace(">", "&gt;")),
                          ("lines joined", lambda m: m.replace("\n", " ")),
                          ("code fence without language", lambda m: m.replace("```java", "```"))):
            with self.subTest(title):
                found = diffs_of("markdown-log", changed(fn))
                self.assertEqual({(k, d["requirement"], d["level"]) for k, d in found.items()},
                                 {("items.test.logs", "RPI-LOG-010", "SHOULD")})
        # text a reporter adds around the message is not judged
        self.assertEqual(diffs_of("markdown-log", changed(lambda m: "[main] " + m + "\n")), {})

    def test_long_name_cut_by_other_reporters(self) -> None:
        def renamed(fn):
            def mutate(launch, items, logs):
                test = next(i for i in items if i["type"] == "STEP")
                test["name"] = fn(test["name"])
            return mutate
        for title, fn in (("hash marker", lambda n: n[:1010] + "...[a1b2c3d4]"),
                          ("go style", lambda n: ("TestLong_name_" + "x" * 2000)[:1021] + "..."),
                          ("pytest node id", lambda n: "tests/test_showcase.py::test_long_name_" + "x" * 900),
                          ("cut at 500", lambda n: n[:500])):
            with self.subTest(title):
                found = diffs_of("long-names", renamed(fn))
                self.assertNotIn("items.test", found)
                self.assertEqual({d["level"] for d in found.values()} - {"INFO"}, set())
        self.assertIn("items.test", diffs_of("long-names", renamed(lambda n: "long name")))  # no filler

    def test_unicode_name_in_another_normal_form(self) -> None:
        def nfd(launch, items, logs):
            test = next(i for i in items if i["type"] == "STEP")
            test["name"] = unicodedata.normalize("NFD", test["name"])
        self.assertNotEqual(unicodedata.normalize("NFD", BY_ID["unicode"]["reference"]["items"][0]["children"][0]
                                                  ["name"]), BY_ID["unicode"]["reference"]["items"][0]["children"][0]
                            ["name"])  # the scenario has a decomposable character
        self.assertEqual(diffs_of("unicode", nfd), {})

    def test_passed_on_timeout_or_interrupt_is_a_must_difference(self) -> None:
        def timeout_passed(launch, items, logs):
            named(items, "timeout")["status"] = "PASSED"
            launch["status"] = "PASSED"
            launch["statistics"]["executions"] = {"total": 1, "passed": 1}
        found = diffs_of("timeout", timeout_passed)
        self.assertEqual(found["items.test.status"]["requirement"], "RPI-STATUS-002")
        self.assertEqual(found["launch.status"]["level"], "MUST")

        def interrupted_passed(launch, items, logs):
            named(items, "interrupted")["status"] = "PASSED"
            launch["status"] = "PASSED"
            launch["statistics"]["executions"] = {"total": 2, "passed": 2}
        found = diffs_of("interrupted", interrupted_passed)
        self.assertEqual((found["items.interrupted.status"]["requirement"],
                          found["items.interrupted.status"]["level"]), ("RPI-STATUS-002", "MUST"))
        self.assertEqual(found["launch.executions"]["requirement"], "RPI-FIN-003")

    def test_test_left_open_at_launch_finish_gives_the_same_tree(self) -> None:
        # recorded on 6.0.0: the launch finished while the suite and the running test were open
        left = json.loads((ROOT / "tests/fixtures/showcase-readback-6.0.0-left-open.json")
                          .read_text(encoding="utf-8"))["scenarios"]["interrupted"]
        tree = cs.observe_tree(BY_ID["interrupted"], left["launch"], left["items"],
                               {int(k): v for k, v in left["logs"].items()})
        self.assertEqual(tree, GOLDEN["interrupted"])

    def test_missing_launch_follows_its_rule(self) -> None:
        class Gone:
            def read(self, name, timeout, files=False):
                return [], False, [], {}
        for sid, level in (("passed", "MUST"), ("many-attributes", "MUST")):
            res = cs.check_one(Gone(), BY_ID[sid], GOLDEN[sid], "n", cs.policy_for(POLICY, BY_ID[sid]), 1.0)
            self.assertEqual((res["result"], res["level"]), ("missing", level))
            self.assertEqual(cs.exit_code({sid: res}, strict=True), 1)
        self.assertEqual(cs.summarise({"many-attributes": res}, BY_ID, POLICY)["RPI-LIMIT-003"]["result"], "fail")

    def test_limit_and_content_scenarios_credit_their_requirements(self) -> None:
        results = {sid: {"result": "match", "differences": []}
                   for sid in ("long-names", "many-attributes", "attachments", "unicode", "markdown-log")}
        self.assertEqual(set(cs.summarise(results, BY_ID, POLICY)),
                         {"RPI-LIMIT-001", "RPI-LIMIT-003", "RPI-LOG-009", "RPI-ITEM-007", "RPI-LOG-010"})


class CaptureTest(unittest.TestCase):
    def test_new_scenarios_are_not_differences(self) -> None:
        capture = load_script("capture_showcase")
        golden = {"scenarios": {"passed": GOLDEN["passed"]}}
        captured = {"scenarios": {"passed": GOLDEN["passed"], "failed": GOLDEN["failed"]}}
        self.assertEqual(capture.compare_golden(golden, captured), ({}, ["failed"]))
        captured["scenarios"]["passed"] = GOLDEN["failed"]
        diffs, new = capture.compare_golden(golden, captured)
        self.assertIn("passed", diffs)
        self.assertEqual(new, ["failed"])

    def run_main(self, golden: dict | None, argv=("--sandbox",), server_error: bool = False) -> int:
        """capture_showcase.main against recorded read-backs: a fake server and driver, a temporary golden."""
        capture = load_script("capture_showcase")
        prefix = capture.cs.PREFIX

        class Server:
            def __init__(self):
                if server_error:
                    raise capture.cs.CheckError("set RP_ENDPOINT")

            def service_api(self):
                return "6.0.0"

            def launches(self, start):
                return []

            def delete(self, launches):
                return {}

            def read(self, name, timeout=0, files=False):
                rb = copy.deepcopy(READBACK[name[len(prefix):].split("-", 1)[1]])
                return [rb["launch"]], True, rb["items"], {int(k): v for k, v in rb["logs"].items()}

        class Driver:
            def __init__(self, server):
                pass

            def scenario(self, run_id, scenario):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            capture.GOLDEN = Path(tmp)
            if golden is not None:
                (Path(tmp) / "6.0.0.json").write_text(json.dumps({"service_api": "6.0.0", "scenarios": golden}))
            capture.cs.Server, capture.Driver = Server, Driver
            env = os.environ.pop("RP_SHOWCASE_SANDBOX", None)
            try:
                with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                    return capture.main(list(argv))
            finally:
                if env is not None:
                    os.environ["RP_SHOWCASE_SANDBOX"] = env

    def test_main_exit_codes(self) -> None:
        self.assertEqual(self.run_main(GOLDEN), 0)
        partial = {k: v for k, v in GOLDEN.items() if k != "unicode"}
        self.assertEqual(self.run_main(partial), 2)  # a new scenario only: a warning
        changed = {**partial, "passed": GOLDEN["failed"]}
        self.assertEqual(self.run_main(changed), 1)  # a difference is never hidden behind the warning
        self.assertEqual(self.run_main(None), 2)  # no golden for this version yet
        self.assertEqual(self.run_main(GOLDEN, argv=()), 3)  # no --sandbox
        self.assertEqual(self.run_main(GOLDEN, argv=("--sandbox", "nope")), 3)
        self.assertEqual(self.run_main(GOLDEN, server_error=True), 3)

    def test_sweep_spares_other_live_runs(self) -> None:
        capture = load_script("capture_showcase")
        now = cs.instant("2026-12-14T12:00:00Z")

        def launch(name, status, minutes):
            start = datetime.fromtimestamp(now - minutes * 60, timezone.utc).isoformat().replace("+00:00", "Z")
            return {"name": name, "status": status, "startTime": start}
        own = cs.launch_name("r1", "")
        launches = [launch(own + "passed", "PASSED", 1), launch("skills-showcase-r2-passed", "IN_PROGRESS", 5),
                    launch("skills-showcase-r3-passed", "PASSED", 10), launch("skills-showcase-r4-x", "IN_PROGRESS", 60),
                    launch("skills-showcase-r5-x", "FAILED", 45), launch("skills-showcase-r6-x", "IN_PROGRESS", 2000)]
        names = [x["name"] for x in capture.sweepable(launches, own, now)]
        self.assertEqual(names, [own + "passed", "skills-showcase-r5-x", "skills-showcase-r6-x"])
        self.assertNotIn(own + "passed", [x["name"] for x in capture.sweepable(launches, own, now, keep=True)])

    def test_cut_keeps_characters_whole(self) -> None:
        capture = load_script("capture_showcase")
        self.assertEqual(capture.cut("abc", 3), "abc")
        self.assertEqual(capture.cut("abcdef", 5), "ab...")
        self.assertEqual(capture.cut("a" + "\U0001F680" * 3, 6), "a\U0001F680...")
        self.assertEqual(capture.cut("a" + "\U0001F680" * 3, 5), "a...")  # never half a surrogate pair


if __name__ == "__main__":
    unittest.main()
