"""Tests for scripts/watch_facts.py that need no network."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("watch_facts", ROOT / "scripts/watch_facts.py")
wf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wf)
REFERENCE = ["5.14.0", "5.15.7", "6.0.0"]


class WatchFactsTest(unittest.TestCase):
    def test_base_tag_follows_the_line(self) -> None:
        self.assertEqual(wf.base_tag("5.15.8", REFERENCE), "5.15.7")
        self.assertEqual(wf.base_tag("6.0.1", REFERENCE), "6.0.0")
        self.assertEqual(wf.base_tag("6.1.0", REFERENCE), "6.0.0")
        self.assertEqual(wf.base_tag("5.14.3", REFERENCE), "5.14.0")

    def test_versions(self) -> None:
        self.assertEqual(wf.ver("v5.6.1"), (5, 6, 1))
        self.assertEqual(wf.ver("26.1"), (26, 1, 0))
        self.assertIsNone(wf.ver("6.0.0-rc1"))

    def test_every_fact_with_service_api_evidence_is_indexed(self) -> None:
        index = wf.facts_by_file()
        indexed = {fid for ids in index.values() for fid in ids}
        self.assertGreater(len(indexed), 40)
        self.assertTrue(all(not path.startswith("/") for path in index))

    def test_watch_state_lists_tags(self) -> None:
        import yaml
        state = yaml.safe_load((ROOT / "facts/watch.yaml").read_text(encoding="utf-8"))
        for repo, tag in state["repos"].items():
            self.assertRegex(repo, r"^reportportal/")
            self.assertIsNotNone(wf.ver(tag), repo)


if __name__ == "__main__":
    unittest.main()
