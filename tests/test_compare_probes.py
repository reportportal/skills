"""Tests for scripts/compare_probes.py."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("compare_probes", ROOT / "scripts/compare_probes.py")
cp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cp)


class NormaliseTest(unittest.TestCase):
    def test_run_specific_values_are_removed(self) -> None:
        a = {"id": "x", "waited_s": 1.5, "status": 201, "path": "16.18", "endTime": 1797187576701,
             "msg": "TestItem with ID = '3a1f2c3d-0000-4000-8000-000000000001' and '42' finished at 2026-12-13T18:45:30.121Z"}
        b = {"id": "y", "waited_s": 0.0, "status": 201, "path": "3002.3004", "endTime": 1797187999999,
             "msg": "TestItem with ID = '9b1f2c3d-0000-4000-8000-000000000002' and '7' finished at 2026-12-14T01:00:00Z"}
        self.assertEqual(cp.normalise(a), cp.normalise(b))

    def test_status_codes_are_kept(self) -> None:
        self.assertNotEqual(cp.normalise({"status": 400}), cp.normalise({"status": 201}))
        self.assertNotEqual(cp.normalise(["unknown"]), cp.normalise(["warn"]))

    def test_validation_errors_in_any_order(self) -> None:
        a = "Incorrect Request. [Field 'attributes[].value' should be set.] [Field 'name' too long.] "
        b = "Incorrect Request. [Field 'name' too long.] [Field 'attributes[].value' should be set.]"
        self.assertEqual(cp.normalise(a), cp.normalise(b))

    def test_diff_names_the_path(self) -> None:
        out = cp.diff({"p": {"v1": [406, 40025]}}, {"p": {"v1": [201, None]}})
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("p.v1:"))

    def test_expected_files_are_normalised(self) -> None:
        import json
        for path in (ROOT / "facts/probes").glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["service_api"] + ".json", path.name)
            self.assertEqual(cp.normalise(data["probes"]), data["probes"], path.name)


if __name__ == "__main__":
    unittest.main()
