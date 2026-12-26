#!/usr/bin/env python3
"""Estimate a ReportPortal plan at list prices from assets/pricing.json.

Usage:
  python3 scripts/estimate.py --plan enterprise-dedicated --volume 3000000 \
      --addon non-production --service migration:1.2tb
  python3 scripts/estimate.py --plan startup --billing yearly --service quick-start
  python3 scripts/estimate.py --plan enterprise-self-managed --tier 20m \
      --service air-gapped-installation --service managed-service --json
  python3 scripts/estimate.py --list

Options:
  --plan ID            a plan id from pricing.json (see --list)
  --tier ID            a volume tier of a tiered plan (1m, 5m, 20m, custom)
  --volume N           test results per month; picks the smallest tier that covers it
  --billing ID         billing option of a plan that has several (quarterly, yearly);
                       without it, every option is shown
  --storage-tb N       storage the customer needs on a plan with included storage;
                       adds Extra storage for the part above what the tier includes
  --addon ID[:N]       non-production, extra-storage:TB, production-instance[:COUNT]
  --service ID[:ARG]   premium-support, managed-service, engineering-hours:HOURS,
                       quick-start, migration:SIZE (e.g. 1.2tb, 800gb),
                       air-gapped-installation, custom-development
  --json               print JSON instead of text
  --pricing PATH       another pricing.json (default: ../assets/pricing.json)

Totals: recurring per year, one-time (fixed services and hours, year 1), year 1.
Every result is an estimate at list prices, not a quote. Exit codes: 0 ok,
2 invalid input or a combination the price list does not offer.
Standard library only; Python 3.8+.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

DEFAULT_PRICING = Path(__file__).resolve().parent.parent / "assets" / "pricing.json"


class Invalid(Exception):
    """An input the price list does not offer."""


def money(value: float | int | None) -> str:
    if value is None:
        return "custom (contact sales)"
    if float(value).is_integer():
        return f"${int(value):,}"
    return f"${value:,.2f}"


def parse_size_tb(text: str) -> float:
    """'1.2tb' -> 1.2, '800gb' -> 0.8, '1.5' -> 1.5 (TB). Decimal units: 1 TB = 1000 GB."""
    raw = text.strip().lower().replace(" ", "")
    try:
        if raw.endswith("tb"):
            return float(raw[:-2])
        if raw.endswith("gb"):
            return float(raw[:-2]) / 1000
        return float(raw)
    except ValueError as exc:
        raise Invalid(f"cannot read the size {text!r}: use e.g. 1.2tb or 800gb") from exc


def split(spec: str) -> tuple[str, str | None]:
    name, sep, arg = spec.partition(":")
    return name.strip(), (arg.strip() if sep else None)


class Estimate:
    def __init__(self, pricing: dict, plan_id: str):
        self.pricing = pricing
        plans = pricing["plans"]
        if plan_id not in plans:
            raise Invalid(f"unknown plan {plan_id!r}; plans: {', '.join(plans)}")
        self.plan_id = plan_id
        self.plan = plans[plan_id]
        self.tier: dict | None = None
        self.recurring: list[dict] = []
        self.one_time: list[dict] = []
        self.notes: list[str] = []
        self.flags: list[str] = []
        self.custom = False
        self.options: list[dict] = []

    # Plan --------------------------------------------------------------

    def choose_tier(self, tier_id: str | None, volume: int | None) -> None:
        tiers = self.plan.get("tiers")
        if not tiers:
            if tier_id:
                raise Invalid(f"{self.plan['name']} has no volume tiers")
            limit = self.plan.get("max_results_per_month")
            if volume is not None and limit is not None and volume > limit:
                raise Invalid(
                    f"{self.plan['name']} covers up to {limit:,} test results per month, "
                    f"not {volume:,}: choose a larger plan"
                )
            return
        if tier_id:
            match = [t for t in tiers if t["id"] == tier_id]
            if not match:
                raise Invalid(f"unknown tier {tier_id!r}; tiers: {', '.join(t['id'] for t in tiers)}")
            self.tier = match[0]
            limit = self.tier["max_results_per_month"]
            if volume is not None and limit is not None and volume > limit:
                raise Invalid(f"tier {tier_id} covers up to {limit:,} results per month, not {volume:,}")
            return
        if volume is None:
            self.tier = tiers[0]
            self.notes.append(
                "No volume given: the lowest tier is shown as a starting price. "
                "The tier follows the monthly volume the customer declares."
            )
            return
        for tier in tiers:
            limit = tier["max_results_per_month"]
            if limit is None or volume <= limit:
                self.tier = tier
                return

    def add_plan(self, billing: str | None) -> None:
        plan = self.plan
        if self.tier is not None:
            price = self.tier["price_per_year"]
            if price is None:
                self.custom = True
                self.notes.append("Above the largest listed tier the price is custom: hand off to sales.")
            self.recurring.append({"item": f"{plan['name']}, tier {self.tier['id']}", "per_year": price})
            return
        options = plan.get("billing", {})
        priced = {k: v for k, v in options.items() if isinstance(v, dict) and "per_month" in v}
        if priced:
            if billing is None:
                for key, opt in priced.items():
                    self.options.append({
                        "billing": key,
                        "label": opt.get("label", key),
                        "per_month": opt["per_month"],
                        "per_year": opt["per_month"] * 12,
                    })
                first_key = next(iter(priced))
                billing = first_key
                self.notes.append(
                    f"Totals use '{first_key}' billing; the other billing options are listed separately."
                )
            if billing not in priced:
                raise Invalid(f"{plan['name']} billing options: {', '.join(priced)}")
            opt = priced[billing]
            self.recurring.append({
                "item": f"{plan['name']}, {opt.get('label', billing)} ({money(opt['per_month'])} / month)",
                "per_year": opt["per_month"] * 12,
            })
            return
        if billing:
            raise Invalid(f"{plan['name']} has one billing option; drop --billing")
        if "price_per_month" in plan:
            self.recurring.append({
                "item": f"{plan['name']} ({money(plan['price_per_month'])} / month)",
                "per_year": plan["price_per_month"] * 12,
            })
        else:
            self.recurring.append({"item": plan["name"], "per_year": plan.get("price_per_year", 0)})

    # Add-ons and services ----------------------------------------------

    def _check_available(self, entry: dict, kind: str, entry_id: str) -> None:
        plans = entry.get("plans")
        if plans is not None and self.plan_id not in plans:
            names = ", ".join(self.pricing["plans"][p]["name"] for p in plans if p in self.pricing["plans"])
            hint = ""
            if entry_id == "non-production" and self.plan_id == "enterprise-self-managed":
                hint = " Enterprise Self-Managed already includes free licenses for non-production."
            raise Invalid(f"{kind} {entry['name']} is available only with: {names}.{hint}")

    def tier_storage_tb(self) -> float | None:
        if self.tier is not None:
            return self.tier.get("storage_tb")
        return None

    def add_storage_need(self, need_tb: float) -> None:
        if "storage_gb" in self.plan and self.tier is None:
            limit_tb = self.plan["storage_gb"] / 1000
            if need_tb > limit_tb:
                raise Invalid(
                    f"{self.plan['name']} includes {self.plan['storage_gb']} GB; {need_tb:g} TB does not fit. "
                    "The price list has no extra storage for this plan: look at a larger plan."
                )
            return
        included = self.tier_storage_tb()
        if included is None:
            raise Invalid(f"{self.plan['name']} has no included storage to compare with")
        extra = need_tb - included
        if extra > 0:
            self.add_addon("extra-storage", f"{extra:g}")
        else:
            self.notes.append(f"{need_tb:g} TB fits in the {included:g} TB included in tier {self.tier['id']}.")

    def add_addon(self, addon_id: str, arg: str | None) -> None:
        addons = self.pricing.get("addons", {})
        if addon_id not in addons:
            raise Invalid(f"unknown add-on {addon_id!r}; add-ons: {', '.join(addons) or 'none'}")
        addon = addons[addon_id]
        self._check_available(addon, "Add-on", addon_id)
        if "price_per_tb_year" in addon:
            if arg is None:
                raise Invalid(f"{addon['name']} needs a size: --addon {addon_id}:TB")
            tb = parse_size_tb(arg)
            whole = math.ceil(tb - 1e-9)
            if whole != tb:
                self.notes.append(f"{addon['name']}: {tb:g} TB rounded up to {whole} TB.")
            self.recurring.append({
                "item": f"{addon['name']}, {whole} TB",
                "per_year": whole * addon["price_per_tb_year"],
            })
        elif "price_per_year_by_tier" in addon:
            try:
                count = int(arg) if arg else 1
            except ValueError as exc:
                raise Invalid(f"cannot read the count {arg!r}: use e.g. production-instance:2") from exc
            if count < 1:
                raise Invalid("the count must be 1 or more")
            if self.tier is None:
                raise Invalid(f"{addon['name']} needs a tiered plan")
            price = addon["price_per_year_by_tier"].get(self.tier["id"])
            if price is None:
                self.custom = True
            self.recurring.append({
                "item": f"{addon['name']} x{count}, tier {self.tier['id']}",
                "per_year": None if price is None else price * count,
            })
        else:
            self.recurring.append({"item": addon["name"], "per_year": addon["price_per_year"]})

    def add_service(self, service_id: str, arg: str | None) -> None:
        services = self.pricing["services"]
        if service_id not in services:
            raise Invalid(f"unknown service {service_id!r}; services: {', '.join(services)}")
        svc = services[service_id]
        paid = {pid for pid, plan in self.pricing["plans"].items() if plan.get("price_per_year") != 0}
        offered = svc.get("plans")
        if self.plan_id == "community" and offered is not None and paid <= set(offered):
            pass  # Services offered on every paid plan can also be bought with Community.
        else:
            self._check_available(svc, "Service", service_id)
        kind = svc["kind"]
        if kind == "yearly":
            self.recurring.append({"item": svc["name"], "per_year": svc["price_per_year"], "service": service_id})
        elif kind == "fixed" and "included_gb" in svc:
            if arg is None:
                raise Invalid("Migration needs the data size: --service migration:1.2tb")
            size_tb = parse_size_tb(arg)
            if "storage_gb" in self.plan and size_tb * 1000 > self.plan["storage_gb"]:
                raise Invalid(
                    f"{size_tb:g} TB does not fit in the {self.plan['storage_gb']} GB of {self.plan['name']}: "
                    "look at a plan with more storage"
                )
            included = self.tier_storage_tb()
            if included is not None and size_tb > included:
                self.notes.append(
                    f"{size_tb:g} TB is more than the {included:g} TB included in tier {self.tier['id']}: "
                    "add Extra storage (--storage-tb)."
                )
            extra_tb = max(0.0, size_tb - svc["included_gb"] / 1000)
            whole = math.ceil(extra_tb - 1e-9)
            price = svc["price"] + whole * svc["price_per_extra_tb"]
            label = f"{svc['name']}, {size_tb:g} TB"
            if whole:
                label += f" (up to {svc['included_gb']} GB + {whole} extra TB)"
            if whole != round(extra_tb, 9) and extra_tb > 0:
                self.notes.append(
                    f"Migration: {extra_tb:g} TB above {svc['included_gb']} GB rounded up to {whole} extra TB "
                    "(1 TB = 1000 GB)."
                )
            self.one_time.append({"item": label, "amount": price})
        elif kind == "fixed":
            self.one_time.append({"item": svc["name"], "amount": svc["price"]})
        elif kind == "hourly":
            if arg is None:
                raise Invalid("Engineering Hours need a number: --service engineering-hours:40")
            try:
                hours = float(arg)
            except ValueError as exc:
                raise Invalid(f"cannot read the hours {arg!r}") from exc
            rate = svc["price_per_hour"]
            pack = svc.get("pack")
            hourly = hours * rate
            if pack and hours <= pack["hours"] and pack["price"] < hourly:
                self.one_time.append({
                    "item": f"{svc['name']}: pack of {pack['hours']} h, paid in advance, "
                    f"valid {pack['valid_months']} months",
                    "amount": pack["price"],
                })
                self.notes.append(f"{hours:g} h by the hour would be {money(hourly)}; the pack is cheaper.")
            elif pack and hours > pack["hours"]:
                # Hours beyond the packs cost the overage rate; when that is more than
                # another pack, buy one more pack instead.
                over = pack["overage_price_per_hour"]
                packs = int(hours // pack["hours"])
                rest = hours - packs * pack["hours"]
                if rest * over > pack["price"]:
                    packs, rest = packs + 1, 0.0
                label = f"{svc['name']}: {packs} pack{'s' if packs > 1 else ''} of {pack['hours']} h, paid in advance"
                if rest:
                    label += f" + {rest:g} h above the packs at {money(over)}"
                self.one_time.append({"item": label, "amount": packs * pack["price"] + rest * over})
                if rest:
                    self.notes.append(
                        f"Hours above a pack cost {money(over)} each; above "
                        f"{math.ceil(pack['price'] / over):g} extra hours, another pack is cheaper."
                    )
            else:
                self.one_time.append({"item": f"{svc['name']}: {hours:g} h at {money(rate)}", "amount": hourly})
        elif kind == "quote":
            self.one_time.append({"item": f"{svc['name']} (by quote)", "amount": None})
            self.notes.append("Custom development is priced by quote and is not in the totals.")
        else:
            raise Invalid(f"service kind {kind!r} is not supported")

    def apply_inclusions(self) -> None:
        services = self.pricing["services"]
        present = {r.get("service") for r in self.recurring}
        for row in list(self.recurring):
            sid = row.get("service")
            for included in services.get(sid, {}).get("includes", []):
                if included in present:
                    self.recurring = [r for r in self.recurring if r.get("service") != included]
                    self.notes.append(
                        f"{services[sid]['name']} already includes {services[included]['name']}: "
                        "it is not added again."
                    )

    # Output --------------------------------------------------------------

    def totals(self) -> dict:
        def total(values):
            values = list(values)
            if any(v is None for v in values):
                return None
            return sum(values)

        recurring = None if self.custom else total(r["per_year"] for r in self.recurring)
        one_time = total(r["amount"] for r in self.one_time if r["amount"] is not None)
        year_1 = None if recurring is None else recurring + one_time
        return {"recurring_per_year": recurring, "one_time": one_time, "year_1": year_1}

    def result(self) -> dict:
        return {
            "plan": self.plan_id,
            "plan_name": self.plan["name"],
            "tier": self.tier["id"] if self.tier else None,
            "recurring": [{k: v for k, v in r.items() if k != "service"} for r in self.recurring],
            "one_time": self.one_time,
            "billing_options": self.options,
            "totals": self.totals(),
            "notes": self.notes,
            "unconfirmed": self.flags,
            "as_of": self.pricing["as_of"],
            "pricing_version": self.pricing.get("version"),
            "label": f"Estimate at list prices, not a quote. Prices as of {self.pricing['as_of']}.",
            "contact_url": self.pricing.get("contact_url"),
        }


def render_text(res: dict) -> str:
    lines = [f"{res['plan_name']}" + (f", tier {res['tier']}" if res["tier"] else "")]
    lines.append("Recurring (per year):")
    for r in res["recurring"]:
        lines.append(f"  {r['item']}: {money(r['per_year'])}")
    if res["one_time"]:
        lines.append("One-time (year 1):")
        for r in res["one_time"]:
            lines.append(f"  {r['item']}: {money(r['amount']) if r['amount'] is not None else 'by quote'}")
    t = res["totals"]
    lines.append(f"Total recurring per year: {money(t['recurring_per_year'])}")
    lines.append(f"Total one-time: {money(t['one_time'])}")
    lines.append(f"Year 1: {money(t['year_1'])}")
    if res["billing_options"]:
        lines.append("Billing options for the plan:")
        for o in res["billing_options"]:
            lines.append(f"  {o['label']}: {money(o['per_month'])} / month = {money(o['per_year'])} / year")
    for n in res["notes"]:
        lines.append(f"Note: {n}")
    for f in res["unconfirmed"]:
        lines.append(f"Unconfirmed: {f}")
    lines.append(res["label"])
    return "\n".join(lines)


def build(pricing: dict, args: argparse.Namespace) -> dict:
    est = Estimate(pricing, args.plan)
    est.choose_tier(args.tier, args.volume)
    est.add_plan(args.billing)
    for spec in args.addon:
        est.add_addon(*split(spec))
    if args.storage_tb is not None:
        est.add_storage_need(args.storage_tb)
    for spec in args.service:
        est.add_service(*split(spec))
    est.apply_inclusions()
    return est.result()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ReportPortal list-price estimate")
    parser.add_argument("--plan")
    parser.add_argument("--tier")
    parser.add_argument("--volume", type=int)
    parser.add_argument("--billing")
    parser.add_argument("--storage-tb", type=float)
    parser.add_argument("--addon", action="append", default=[])
    parser.add_argument("--service", action="append", default=[])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--pricing", default=str(DEFAULT_PRICING))
    args = parser.parse_args(argv)

    try:
        pricing = json.loads(Path(args.pricing).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"error: cannot read {args.pricing}: {exc}", file=sys.stderr)
        return 2

    if args.list:
        print(f"Prices as of {pricing['as_of']} ({pricing['currency']})")
        print("Plans: " + ", ".join(pricing["plans"]))
        for pid, plan in pricing["plans"].items():
            if plan.get("tiers"):
                print(f"  {pid} tiers: " + ", ".join(t["id"] for t in plan["tiers"]))
        print("Add-ons: " + (", ".join(pricing.get("addons", {})) or "none"))
        print("Services: " + ", ".join(pricing["services"]))
        return 0
    if not args.plan:
        parser.error("--plan is required (or use --list)")

    try:
        res = build(pricing, args)
    except Invalid as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if args.json else render_text(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
