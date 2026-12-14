"""Tests for skills/rp-reporter-audit/scripts/check_report.py.

Run: python3 -m unittest discover -s tests   (needs jsonschema)
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("check_report", ROOT / "skills/rp-reporter-audit/scripts/check_report.py")
cr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cr)


def valid_report() -> dict:
    """A skeleton filled in so that it passes: every requirement not_applicable, one pass with code evidence."""
    r = cr.skeleton()
    r["subject"].update(repo="example/reporter", commit="abcdef0", language="Go", kind=["client"])
    r["environment"].update(date="2026-12-10", auditor="test")
    for res in r["results"]:
        res.update(verdict="not_applicable", note="fixture")
    first = r["results"][0]
    first.update(verdict="pass", note="", evidence=[
        {"kind": "code", "location": "src/main.go:2", "quote": "func main() {}", "role": "supports", "detail": "entry point"}])
    counts, must = cr.score(r["results"])
    r["summary"].update(counts=counts, must_score=must, headline="fixture")
    return r


class CheckReportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "src/main.go").write_text("package main\nfunc main() {}\n", encoding="utf-8")
        self.report = valid_report()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def errors(self, report: dict) -> list[str]:
        return cr.check(report, self.repo)

    def mutate(self, fn) -> list[str]:
        r = copy.deepcopy(self.report)
        fn(r)
        return self.errors(r)

    def test_valid_report_passes(self) -> None:
        self.assertEqual(self.errors(self.report), [])

    def test_commit_warnings(self) -> None:
        self.assertIn("not the root of a git checkout", cr.commit_warnings(self.report, self.repo)[0])
        g = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
             "-c", "commit.gpgsign=false"]
        subprocess.run(g + ["init", "-q"], check=True)
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-qm", "x"], check=True)
        head = subprocess.run(g + ["rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        warned = cr.commit_warnings(self.report, self.repo)  # the fixture cites commit abcdef0
        self.assertEqual(len(warned), 1)
        self.assertIn("audits abcdef0", warned[0])
        r = copy.deepcopy(self.report)
        r["subject"]["commit"] = head[:7]
        self.assertEqual(cr.commit_warnings(r, self.repo), [])
        (self.repo / "src/main.go").write_text("package main\nfunc main() {}\n// edited\n", encoding="utf-8")
        (self.repo / "notes.md").write_text("not cited\n", encoding="utf-8")
        warned = cr.commit_warnings(r, self.repo)
        self.assertEqual(warned, ["cited files have uncommitted changes: src/main.go"])
        self.assertEqual(self.errors(r), [])  # a warning, never an error
        # through main(): warnings are printed, the exit code stays 0
        path = Path(self.tmp.name) / "report.json"
        path.write_text(json.dumps(r), encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["check_report.py", str(path), "--repo", str(self.repo)]), \
                contextlib.redirect_stdout(out):
            self.assertEqual(cr.main(), 0)
        self.assertIn("warning: cited files have uncommitted changes: src/main.go", out.getvalue())
        with mock.patch.object(cr, "git", side_effect=lambda repo, *a: None if a[0] == "status" else
                               (str(self.repo.resolve()) if "--show-toplevel" in a else head)):
            self.assertIn("unknown", cr.commit_warnings(r, self.repo)[0])

    def test_render_works(self) -> None:
        self.assertIn("# Conformance report: example/reporter", cr.render(self.report))

    def test_bad_verdict_is_a_schema_error(self) -> None:
        errs = self.mutate(lambda r: r["results"][1].update(verdict="banana"))
        self.assertTrue(any(e.startswith("schema:") for e in errs), errs)

    def test_missing_level_does_not_crash(self) -> None:
        errs = self.mutate(lambda r: r["results"][1].pop("level"))
        self.assertTrue(errs)

    def test_placeholders_rejected(self) -> None:
        errs = self.mutate(lambda r: r["subject"].update(commit="0000000"))
        self.assertTrue(any("placeholder" in e for e in errs), errs)

    def test_catalog_version_mismatch(self) -> None:
        errs = self.mutate(lambda r: r["environment"].update(catalog_version="0.0.1"))
        self.assertTrue(any("catalog_version" in e for e in errs), errs)

    def test_code_evidence_needs_location_and_quote(self) -> None:
        errs = self.mutate(lambda r: r["results"][0].update(evidence=[{"kind": "code", "detail": "x"}]))
        self.assertTrue(any("location and a quote" in e for e in errs), errs)

    def test_wrong_quote(self) -> None:
        errs = self.mutate(lambda r: r["results"][0]["evidence"][0].update(quote="nothing like this"))
        self.assertTrue(any("quote not found" in e for e in errs), errs)

    def test_path_outside_checkout(self) -> None:
        errs = self.mutate(lambda r: r["results"][0]["evidence"][0].update(location="../../etc/hosts:1"))
        self.assertTrue(any("outside the checkout" in e for e in errs), errs)

    def test_inherited_not_allowed_for_a_client(self) -> None:
        def fn(r):
            r["results"][1].update(verdict="inherited", note="", evidence=[{"kind": "dependency", "detail": "x"}])
            r["summary"]["counts"], r["summary"]["must_score"] = cr.score(r["results"])
        errs = self.mutate(fn)
        self.assertTrue(any("inherited is only" in e for e in errs), errs)

    def test_summary_must_match(self) -> None:
        errs = self.mutate(lambda r: r["summary"].update(must_score="9/9"))
        self.assertTrue(any("must_score" in e for e in errs), errs)

    def test_every_requirement_needs_a_result(self) -> None:
        errs = self.mutate(lambda r: r["results"].pop())
        self.assertTrue(any("no result" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
