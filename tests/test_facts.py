"""Tests for the fact checks in scripts/render_catalog.py.

Run: python3 -m unittest discover -s tests   (needs pyyaml)
"""

from __future__ import annotations

import importlib.util
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("render_catalog", ROOT / "scripts/render_catalog.py")
rc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rc)

AREAS = {"LIMIT": "Limits", "ITEM": "Items"}
GOOD = """\
- id: RPF-LIMIT-001
  title: "Launch name: 1 to 256 characters"
  statement: A blank or longer name is rejected with 400.
  server: all
  status: read-in-source
  read_at: [5.14.0, 6.0.0]
  evidence:
    - ref: StartLaunchRQ.java
      url: https://github.com/reportportal/service-api/blob/6.0.0/src/StartLaunchRQ.java
"""


class FactsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.facts = Path(self.tmp.name)
        (self.facts / "server").mkdir()
        (self.facts / "reference.yaml").write_text("reference_tags: [5.14.0, 6.0.0]\n", encoding="utf-8")
        self.saved = rc.FACTS
        rc.FACTS = self.facts

    def tearDown(self) -> None:
        rc.FACTS = self.saved
        self.tmp.cleanup()

    def errors(self, text: str, name: str = "limit.yaml") -> list[str]:
        (self.facts / "server" / name).write_text(textwrap.dedent(text), encoding="utf-8")
        return rc.load_facts(AREAS)[1]

    def test_good_fact(self) -> None:
        self.assertEqual(self.errors(GOOD), [])

    def test_wrong_file(self) -> None:
        self.assertTrue(any("belongs in" in e for e in self.errors(GOOD, "item.yaml")))

    def test_unpinned_url(self) -> None:
        errs = self.errors(GOOD.replace("/blob/6.0.0/", "/blob/develop/"))
        self.assertTrue(any("pinned" in e for e in errs), errs)

    def test_bad_range(self) -> None:
        errs = self.errors(GOOD.replace("server: all", "server: '26.1+'"))
        self.assertTrue(any("server must be" in e for e in errs), errs)

    def test_range_forms(self) -> None:
        cases = {">=5.14.0": "[5.14.0, 6.0.0]", "<6.0.0": "[5.14.0]", ">=5.14.0 <6.0.0": "[5.14.0]",
                 ">5.14.0": "[6.0.0]", "<=6.0.0": "[5.14.0, 6.0.0]"}
        for r, read in cases.items():
            text = GOOD.replace("server: all", f"server: '{r}'").replace("[5.14.0, 6.0.0]", read)
            self.assertEqual(self.errors(text), [], r)

    def test_inverted_range(self) -> None:
        errs = self.errors(GOOD.replace("server: all", "server: '>=6.0.0 <5.0.0'"))
        self.assertTrue(any("server must be" in e for e in errs), errs)

    def test_read_at_outside_range(self) -> None:
        errs = self.errors(GOOD.replace("server: all", "server: '<6.0.0'"))
        self.assertTrue(any("outside server" in e for e in errs), errs)

    def test_range_needs_every_reference_tag(self) -> None:
        errs = self.errors(GOOD.replace("[5.14.0, 6.0.0]", "[6.0.0]"))
        self.assertTrue(any("covers 5.14.0" in e for e in errs), errs)

    def test_live_version_must_be_read(self) -> None:
        live = GOOD.replace("status: read-in-source", "status: verified-live").replace(
            "  evidence:", "  verified_live:\n    - {service_api: 5.15.7, date: '2026-12-13', how: x}\n  evidence:")
        errs = self.errors(live)
        self.assertTrue(any("not in read_at" in e for e in errs), errs)

    def test_unknown_fact_reference_in_text(self) -> None:
        errs = self.errors(GOOD.replace("is rejected with 400.", "is rejected with 400 (see RPF-LIMIT-099)."))
        self.assertTrue(any("RPF-LIMIT-099" in e for e in errs), errs)

    def test_verified_live_needs_entry(self) -> None:
        errs = self.errors(GOOD.replace("status: read-in-source", "status: verified-live"))
        self.assertTrue(any("verified_live" in e for e in errs), errs)

    def test_read_in_source_needs_read_at(self) -> None:
        errs = self.errors(GOOD.replace("  read_at: [5.14.0, 6.0.0]\n", ""))
        self.assertTrue(any("needs read_at" in e for e in errs), errs)

    def test_duplicate_id(self) -> None:
        errs = self.errors(GOOD + GOOD)
        self.assertTrue(any("duplicate" in e for e in errs), errs)


class MustOnUnverifiedTest(unittest.TestCase):
    def test_server_enforced_must_needs_a_settled_fact(self) -> None:
        facts = [{"id": "RPF-LIMIT-001", "status": "unverified"}]
        req = {"id": "RPI-LIMIT-001", "level": "MUST", "class": "server-enforced", "facts": ["RPF-LIMIT-001"]}
        self.assertTrue(rc.check_requirement_facts([req], facts))
        facts[0]["status"] = "read-in-source"
        self.assertEqual(rc.check_requirement_facts([req], facts), [])


class RepositoryTest(unittest.TestCase):
    def test_catalog_and_facts_are_valid(self) -> None:
        self.assertEqual(rc.load()[2], [])


if __name__ == "__main__":
    unittest.main()
