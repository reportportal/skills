"""Tests for skills/rp-pricing-advisor/scripts/estimate.py and its price list.

The expected totals are list-price arithmetic done by hand from the price list,
not copied from the script's output.

Run: python3 -m unittest discover -s tests
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills/rp-pricing-advisor"
SPEC = importlib.util.spec_from_file_location("estimate", SKILL / "scripts/estimate.py")
est = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(est)

PRICING = json.loads((SKILL / "assets/pricing.json").read_text(encoding="utf-8"))
PRICING_MD = (SKILL / "references/pricing.md").read_text(encoding="utf-8")


def run(*argv: str) -> tuple[int, dict | None, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = est.main([*argv, "--json"])
    return code, (json.loads(out.getvalue()) if code == 0 else None), err.getvalue()


def totals(*argv: str) -> tuple:
    code, res, err = run(*argv)
    assert code == 0, err
    t = res["totals"]
    return t["recurring_per_year"], t["one_time"], t["year_1"]


# (arguments, recurring per year, one-time, year 1)
SCENARIOS = [
    (("--plan", "startup", "--billing", "quarterly"), 7188, 0, 7188),
    (("--plan", "startup", "--billing", "yearly"), 6828, 0, 6828),
    (("--plan", "startup", "--billing", "yearly", "--service", "quick-start"), 6828, 7500, 14328),
    (("--plan", "startup", "--billing", "quarterly", "--service", "quick-start"), 7188, 7500, 14688),
    (("--plan", "enterprise-dedicated", "--volume", "3000000"), 63000, 0, 63000),
    (("--plan", "enterprise-dedicated", "--volume", "3000000", "--addon", "non-production"), 79800, 0, 79800),
    (("--plan", "enterprise-self-managed", "--volume", "8000000", "--service", "air-gapped-installation"),
     60000, 18000, 78000),
    (("--plan", "enterprise-self-managed", "--volume", "8000000", "--service", "air-gapped-installation",
      "--service", "managed-service"), 120000, 18000, 138000),
    (("--plan", "enterprise-dedicated", "--volume", "50000"), 33000, 0, 33000),
    (("--plan", "enterprise-self-managed", "--volume", "50000"), 12000, 0, 12000),
    (("--plan", "enterprise-self-managed", "--volume", "1000000"), 12000, 0, 12000),
    (("--plan", "enterprise-self-managed", "--volume", "1000001"), 30000, 0, 30000),
    (("--plan", "enterprise-self-managed", "--volume", "20000000"), 60000, 0, 60000),
    (("--plan", "enterprise-dedicated", "--tier", "1m", "--service", "migration:1.2tb"), 33000, 12500, 45500),
    (("--plan", "enterprise-dedicated", "--tier", "1m", "--service", "migration:1.6tb"), 33000, 15500, 48500),
    (("--plan", "enterprise-dedicated", "--tier", "1m", "--service", "migration:400gb"), 33000, 9500, 42500),
    (("--plan", "enterprise-dedicated", "--tier", "20m", "--addon", "non-production", "--addon", "extra-storage:2",
      "--addon", "production-instance"), 196800, 0, 196800),
    (("--plan", "enterprise-dedicated", "--volume", "3000000", "--storage-tb", "5"), 69000, 0, 69000),
    (("--plan", "enterprise-self-managed", "--tier", "5m", "--service", "managed-service",
      "--service", "premium-support"), 90000, 0, 90000),
    (("--plan", "enterprise-self-managed", "--volume", "4000000", "--service", "premium-support",
      "--service", "engineering-hours:150"), 45000, 24000, 69000),
    (("--plan", "enterprise-dedicated", "--tier", "1m", "--service", "engineering-hours:40"), 33000, 7200, 40200),
    (("--plan", "enterprise-dedicated", "--tier", "1m", "--service", "engineering-hours:140"), 33000, 24000, 57000),
    (("--plan", "community",), 0, 0, 0),
]


class Totals(unittest.TestCase):
    def test_scenarios(self):
        for argv, recurring, one_time, year_1 in SCENARIOS:
            with self.subTest(argv=" ".join(argv)):
                self.assertEqual(totals(*argv), (recurring, one_time, year_1))

    def test_startup_shows_both_billing_options(self):
        _, res, _ = run("--plan", "startup")
        per_year = {o["billing"]: o["per_year"] for o in res["billing_options"]}
        self.assertEqual(per_year, {"quarterly": 7188, "yearly": 6828})

    def test_above_20m_is_custom(self):
        code, res, _ = run("--plan", "enterprise-dedicated", "--volume", "25000000")
        self.assertEqual(code, 0)
        self.assertEqual(res["tier"], "custom")
        self.assertIsNone(res["totals"]["recurring_per_year"])
        self.assertIsNone(res["totals"]["year_1"])

    def test_partial_tb_rounds_up(self):
        _, res, _ = run("--plan", "enterprise-dedicated", "--tier", "1m", "--service", "migration:1.2tb")
        self.assertEqual(res["totals"]["one_time"], 12500)
        self.assertEqual(res["unconfirmed"], [])
        self.assertTrue(any("rounded up" in n for n in res["notes"]))

    def test_engineering_hours_packs(self):
        # 150 h pack $24,000 paid in advance; hours above a pack $225 each,
        # unless another pack is cheaper (more than 106.7 extra hours).
        for hours, expected in ((140, 24000), (200, 35250), (250, 46500), (260, 48000), (300, 48000),
                                (40, 7200)):
            code, res, err = run("--plan", "enterprise-dedicated", "--tier", "1m",
                                 "--service", f"engineering-hours:{hours}")
            self.assertEqual(code, 0, err)
            self.assertEqual(res["totals"]["one_time"], expected, hours)
            self.assertEqual(res["unconfirmed"], [])

    def test_every_result_is_labelled(self):
        _, res, _ = run("--plan", "startup")
        self.assertIn("not a quote", res["label"])
        self.assertEqual(res["as_of"], PRICING["as_of"])


class Combinations(unittest.TestCase):
    def assertRejected(self, *argv: str, says: str):
        code, _, err = run(*argv)
        self.assertEqual(code, 2, err)
        self.assertIn(says, err)

    def test_offered_only_where_listed(self):
        self.assertRejected("--plan", "enterprise-dedicated", "--service", "managed-service", says="Self-Managed")
        self.assertRejected("--plan", "enterprise-dedicated", "--service", "air-gapped-installation",
                            says="Self-Managed")
        self.assertRejected("--plan", "startup", "--service", "premium-support", says="Enterprise")
        self.assertRejected("--plan", "enterprise-self-managed", "--addon", "non-production", says="free licenses")
        self.assertRejected("--plan", "startup", "--addon", "extra-storage:1", says="Dedicated")

    def test_startup_storage_limit(self):
        self.assertRejected("--plan", "startup", "--storage-tb", "0.3", says="100 GB")
        self.assertRejected("--plan", "startup", "--service", "migration:400gb", says="100 GB")

    def test_community_services(self):
        for service in ("premium-support", "managed-service", "air-gapped-installation"):
            self.assertRejected("--plan", "community", "--service", service, says="available only with")
        code, res, err = run("--plan", "community", "--service", "engineering-hours:40")
        self.assertEqual(code, 0, err)
        self.assertEqual(res["totals"]["one_time"], 7200)
        self.assertEqual(res["unconfirmed"], [])

    def test_migration_must_fit(self):
        code, res, _ = run("--plan", "enterprise-dedicated", "--tier", "1m", "--service", "migration:1.2tb")
        self.assertTrue(any("Extra storage" in n for n in res["notes"]))

    def test_bad_count(self):
        self.assertRejected("--plan", "enterprise-dedicated", "--addon", "production-instance:abc",
                            says="cannot read the count")

    def test_unknown_ids(self):
        self.assertRejected("--plan", "nope", says="unknown plan")
        self.assertRejected("--plan", "enterprise-dedicated", "--tier", "2m", says="unknown tier")


class PriceListConsistency(unittest.TestCase):
    def front_matter(self) -> dict:
        block = PRICING_MD.split("---")[1]
        return dict(
            (k.strip(), v.strip()) for k, _, v in (line.partition(":") for line in block.strip().splitlines())
        )

    def test_dates_and_versions_match(self):
        fm = self.front_matter()
        self.assertEqual(fm["as_of"], PRICING["as_of"])
        self.assertEqual(fm["version"], PRICING["version"])
        self.assertEqual(fm["currency"], PRICING["currency"])
        self.assertEqual(fm["canonical_url"], PRICING["canonical_url"])
        self.assertEqual(fm["contact"], PRICING["contact_url"])

    def test_every_price_appears_in_the_document(self):
        def amounts(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key in {"schema_version", "max_results_per_month", "storage_gb", "storage_tb", "hours",
                               "valid_months", "free_trial_days", "retention_months_max", "retention_years_max",
                               "included_gb", "projects"}:
                        continue
                    yield from amounts(value)
            elif isinstance(node, list):
                for value in node:
                    yield from amounts(value)
            elif isinstance(node, (int, float)) and not isinstance(node, bool) and node > 0:
                yield node

        document = PRICING_MD.replace(",", "")
        for amount in set(amounts({k: PRICING[k] for k in ("plans", "addons", "services")})):
            with self.subTest(amount=amount):
                self.assertRegex(document, rf"\${int(amount)}\b")

    def test_tiers_are_ordered(self):
        for plan in PRICING["plans"].values():
            limits = [t["max_results_per_month"] for t in plan.get("tiers", [])]
            if limits:
                self.assertIsNone(limits[-1])
                self.assertEqual(limits[:-1], sorted(limits[:-1]))

    def test_no_local_paths_or_tags(self):
        self.assertNotRegex(PRICING_MD, r"/Users/|TODO|ASSUMPTION")


if __name__ == "__main__":
    unittest.main()
