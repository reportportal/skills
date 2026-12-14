#!/usr/bin/env python3
"""Check what a reporter stored for the showcase scenarios against the expected trees.

Usage:
  RP_ENDPOINT=https://rp.example.com RP_PROJECT=<project key> RP_API_KEY_FILE=<file> \
    python3 scripts/check_showcase.py --run <run id> [--manifest showcase.json] \
        [--scenario <id> ...] [--out report.json] [--strict] [--sandbox --cleanup]
  python3 scripts/check_showcase.py --list
  python3 scripts/check_showcase.py --sweep --sandbox

The reporter under test reports each scenario as its own launch named
"skills-showcase-<run id>-<scenario id>" (see references/showcase.md). The
script finds those launches, waits until they are finished, reads the launch,
its items, retries and logs back, and compares them with the expected tree for
the server's service-api version (assets/showcase/golden/<version>.json).

Reading needs no confirmation. Deleting does: --cleanup (this run's launches)
and --sweep (every launch whose name starts with "skills-showcase-") need
--sandbox, because they delete launches in RP_PROJECT. Nothing else is ever
deleted. The API key is read from RP_API_KEY_FILE (or RP_API_KEY) and is never
printed.

Prints a JSON report: per scenario match | differ | missing | not_applicable,
every difference with the requirement it breaks and its level, and a summary
per requirement. Exit codes: 0 no MUST-level difference (--strict: no
difference at all), 1 a difference or a missing launch, 2 no expected tree for
this service-api version, 3 usage error, unconfirmed sandbox or failed cleanup.
Only the standard library is needed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

PREFIX = "skills-showcase-"
ASSETS = Path(__file__).resolve().parent.parent / "assets" / "showcase"
TIMEOUT = 90.0


class CheckError(RuntimeError):
    pass


# pure helpers (unit-tested) ----------------------------------------------------
def slug(name: str) -> str:
    """Name as compared: case-folded, letters and digits only, without a leading "test"."""
    s = re.sub(r"[^0-9a-z]", "", str(name).casefold())
    return s[4:] if s.startswith("test") and len(s) > 4 else s


def launch_name(run_id: str, scenario: str) -> str:
    return f"{PREFIX}{run_id}-{scenario}"


def issue_group(issue: dict | None) -> str | None:
    """Defect group of an issue locator: ti001 -> ti, pb_xyz -> pb."""
    locator = (issue or {}).get("issueType")
    return str(locator)[:2].lower() if locator else None


def defects(statistics: dict | None) -> dict:
    out = {}
    for group, counts in ((statistics or {}).get("defects") or {}).items():
        total = (counts or {}).get("total") or 0
        if total:
            out[group] = total
    return out


def by_start(items: Iterable[dict]) -> list[dict]:
    return sorted(items, key=lambda i: (str(i.get("startTime") or ""), i.get("id") or 0))


def walk(reference: list[dict]) -> Iterable[dict]:
    for item in reference:
        yield item
        yield from walk(item.get("children") or [])


def keyed(reference: list[dict]) -> list[dict]:
    """Reference items that are compared: everything except wrappers."""
    return [item for item in walk(reference) if not item.get("wrapper")]


def observe_tree(scenario: dict, launch: dict, items: list[dict], logs: dict[int, list[dict]]) -> dict:
    """Reduce what the server stored for one scenario to the fields that are compared."""
    tree: dict = {"launch": {"status": launch.get("status"),
                             "executions": dict(sorted(((launch.get("statistics") or {}).get("executions")
                                                        or {}).items())),
                             "defects": defects(launch.get("statistics"))},
                  "items": {}}
    for ref in keyed(scenario["reference"]["items"]):
        found = by_start(i for i in items if slug(i.get("name") or "") == slug(ref["name"]))
        if not found:
            tree["items"][ref["key"]] = None
            continue
        main = found[-1]
        attempts = []
        for item in found:
            attempts += [r.get("status") for r in by_start(item.get("retries") or [])] + [item.get("status")]
        tree["items"][ref["key"]] = {
            "type": main.get("type"),
            "hasStats": main.get("hasStats"),
            "status": main.get("status"),
            "issue": issue_group(main.get("issue")),
            "visible": len(found),
            "attempts": attempts,
            "logs": [{"level": log.get("level"), "message": log.get("message")}
                     for log in sorted(logs.get(main.get("id"), []), key=lambda g: (str(g.get("time")), g.get("id")))],
        }
    return tree


def logs_match(expected: list[dict], observed: list[dict]) -> list[dict]:
    """Expected logs that have no stored log of the same level whose message contains theirs."""
    return [e for e in expected
            if not any(o.get("level") == e.get("level") and str(e.get("message")) in str(o.get("message") or "")
                       for o in observed)]


def compare(expected: dict, observed: dict, policy: dict) -> list[dict]:
    """Differences between an expected and an observed tree, each tied to a requirement."""
    out: list[dict] = []

    def add(path: str, field: str, exp, obs) -> None:
        rule = policy.get(field) or {}
        out.append({"path": path, "expected": exp, "observed": obs,
                    "requirement": rule.get("requirement"), "level": rule.get("level", "MUST")})

    for field in ("status", "executions", "defects"):
        if expected["launch"].get(field) != observed["launch"].get(field):
            add(f"launch.{field}", f"launch.{field}", expected["launch"].get(field), observed["launch"].get(field))
    for key, exp in expected["items"].items():
        obs = observed["items"].get(key)
        if exp is None:
            continue
        if obs is None:
            add(f"items.{key}", "item.missing", "present", None)
            continue
        for field in ("visible", "attempts", "status", "issue", "type", "hasStats"):
            if exp.get(field) != obs.get(field):
                add(f"items.{key}.{field}", f"item.{field}", exp.get(field), obs.get(field))
        for log in logs_match(exp.get("logs") or [], obs.get("logs") or []):
            add(f"items.{key}.logs", "item.logs", log, None)
    return out


def applicable(scenario: dict, manifest: dict | None) -> tuple[bool, str | None]:
    if manifest is None:
        return True, None
    skip = manifest.get("skip") or {}
    if scenario["id"] in skip:
        return False, str(skip[scenario["id"]])
    missing = sorted(set(scenario.get("needs") or []) - set(manifest.get("provides") or []))
    if missing:
        return False, f"the framework does not provide: {', '.join(missing)}"
    return True, None


def summarise(results: dict, scenarios: dict) -> dict:
    """Per requirement: fail when a difference cites it or a launch it is covered by is missing."""
    out: dict = {}
    for sid, res in results.items():
        if res["result"] == "not_applicable":
            continue
        cited = {d["requirement"]: d["level"] for d in res.get("differences", []) if d.get("requirement")}
        for req in sorted(set(scenarios[sid].get("covers") or []) | set(cited)):
            entry = out.setdefault(req, {"result": "pass", "scenarios": []})
            entry["scenarios"].append(sid)
            if res["result"] == "missing" or req in cited:
                entry["result"] = "fail"
                if req in cited:
                    entry["level"] = cited[req]
    return dict(sorted(out.items()))


def exit_code(results: dict, strict: bool) -> int:
    for res in results.values():
        if res["result"] == "missing":
            return 1
        for d in res.get("differences", []):
            if strict or d.get("level") == "MUST":
                return 1
    return 0


def poll(fetch: Callable[[], Any], done: Callable[[Any], bool], timeout: float,
         interval: float = 1.0, sleep: Callable[[float], None] = time.sleep,
         clock: Callable[[], float] = time.monotonic) -> tuple[Any, bool]:
    start = clock()
    while True:
        value = fetch()
        if done(value):
            return value, True
        if clock() - start >= timeout:
            return value, False
        sleep(interval)


# server ------------------------------------------------------------------------
class Server:
    def __init__(self) -> None:
        try:
            self.base = os.environ["RP_ENDPOINT"].rstrip("/")
            self.project = os.environ["RP_PROJECT"]
        except KeyError as err:
            raise CheckError(f"set {err.args[0]}") from None
        key = os.environ.get("RP_API_KEY")
        if not key and os.environ.get("RP_API_KEY_FILE"):
            with open(os.path.expanduser(os.environ["RP_API_KEY_FILE"]), encoding="utf-8") as fh:
                key = fh.read().strip()
        if not key:
            raise CheckError("set RP_API_KEY_FILE or RP_API_KEY")
        self._key = key

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self._key}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                status, text = resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            status, text = err.code, err.read().decode("utf-8", "replace")
        try:
            return status, json.loads(text) if text else None
        except ValueError:
            return status, text[:300]

    def p(self, rest: str) -> str:
        return f"/api/v1/{urllib.parse.quote(self.project, safe='')}/{rest}"

    def get(self, rest: str) -> dict:
        status, body = self.call("GET", self.p(rest))
        if status != 200 or not isinstance(body, dict):
            raise CheckError(f"GET {rest.split('?')[0]}: {status} {body if isinstance(body, str) else ''}".strip())
        return body

    def service_api(self) -> str | None:
        status, info = self.call("GET", "/api/info")
        if status != 200 or not isinstance(info, dict):
            return None
        return (info.get("build") or {}).get("version")

    def pages(self, rest: str, params: dict) -> list[dict]:
        found, page = [], 1
        while True:
            query = urllib.parse.urlencode({**params, "page.page": page, "page.size": 300})
            body = self.get(f"{rest}?{query}")
            found += body.get("content") or []
            meta = body.get("page") or {}
            if int(meta.get("number") or 0) >= int(meta.get("totalPages") or 0):
                return found
            page += 1

    def launches(self, name_part: str) -> list[dict]:
        found = self.pages("launch", {"filter.cnt.name": name_part, "page.sort": "id,ASC"})
        return [launch for launch in found if str(launch.get("name") or "").startswith(PREFIX)]

    def launch_by_name(self, name: str) -> dict | None:
        found = [launch for launch in self.launches(name) if launch.get("name") == name]
        return found[-1] if found else None

    def items(self, launch_id: int) -> list[dict]:
        return self.pages("item", {"filter.eq.launchId": launch_id, "isLatest": "false", "launchesLimit": 0})

    def logs(self, item_id: int) -> list[dict]:
        return self.pages("log", {"filter.eq.item": item_id})

    def read(self, scenario: dict, name: str, timeout: float = TIMEOUT) -> tuple[dict | None, list, dict]:
        """Wait until the launch is finished and its items and logs stop changing; return what is stored."""
        launch, _ = poll(lambda: self.launch_by_name(name), lambda b: b is not None, min(timeout, 10.0))
        if launch is None:  # the reporter has run before the check: a launch that is not there is missing
            return None, [], {}
        launch, finished = poll(lambda: self.launch_by_name(name),
                                lambda b: b is not None and b.get("status") != "IN_PROGRESS", timeout)
        if not finished:
            raise CheckError(f"launch {name} is still IN_PROGRESS after {timeout:.0f} s")
        wanted = {slug(ref["name"]) for ref in keyed(scenario["reference"]["items"])}
        last: list = [None]

        def snapshot():
            items = self.items(launch["id"])
            logs = {i["id"]: self.logs(i["id"]) for i in items if slug(i.get("name") or "") in wanted}
            return items, logs

        def stable(value) -> bool:
            sig = (len(value[0]), sorted((k, len(v)) for k, v in value[1].items()))
            same, last[0] = sig == last[0], sig
            return same

        (items, logs), _ = poll(snapshot, stable, min(timeout, 20.0))
        launch = self.launch_by_name(name) or launch  # statistics settle after the finish
        return launch, items, logs

    def delete(self, launches: list[dict]) -> dict:
        report = {"stopped": 0, "deleted": 0}
        for launch in launches:
            if not str(launch.get("name") or "").startswith(PREFIX):
                raise CheckError(f"refusing to delete {launch.get('name')!r}")
            if launch.get("status") == "IN_PROGRESS":
                end = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                status, _ = self.call("PUT", self.p(f"launch/{launch['id']}/stop"),
                                      {"endTime": end, "status": "STOPPED"})
                if status != 200:
                    raise CheckError(f"stop launch {launch['id']}: {status}")
                report["stopped"] += 1
        ids = [launch["id"] for launch in launches]
        for i in range(0, len(ids), 50):
            status, body = self.call("DELETE", self.p("launch?ids=" + ",".join(map(str, ids[i:i + 50]))))
            if status != 200 or not isinstance(body, dict) or body.get("errors"):
                raise CheckError(f"delete launches: {status} {body if isinstance(body, dict) else ''}")
            report["deleted"] += len(body.get("successfullyDeleted") or [])
        return report


# assets ------------------------------------------------------------------------
def load_assets(assets: Path = ASSETS) -> tuple[dict, dict]:
    spec = json.loads((assets / "scenarios.json").read_text(encoding="utf-8"))
    return spec, {s["id"]: s for s in spec["scenarios"]}


def load_golden(version: str | None, assets: Path = ASSETS) -> dict | None:
    if not version:
        return None
    path = assets / "golden" / f"{version}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def check(server: Server, spec: dict, scenarios: dict, golden: dict, run_id: str,
          selected: list[str], manifest: dict | None, timeout: float) -> dict:
    results: dict = {}
    for sid in selected:
        scenario = scenarios[sid]
        ok, reason = applicable(scenario, manifest)
        name = launch_name(run_id, sid)
        if not ok:
            results[sid] = {"result": "not_applicable", "reason": reason}
            continue
        expected = (golden.get("scenarios") or {}).get(sid)
        if expected is None:
            results[sid] = {"result": "differ", "launch": name, "differences": [],
                            "note": "no expected tree for this scenario in this version's golden"}
            continue
        launch, items, logs = server.read(scenario, name, timeout)
        if launch is None:
            results[sid] = {"result": "missing", "launch": name}
            continue
        observed = observe_tree(scenario, launch, items, logs)
        diffs = compare(expected, observed, spec["policy"])
        results[sid] = {"result": "differ" if diffs else "match", "launch": name, "differences": diffs}
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", help="run id: the launches are named skills-showcase-<run id>-<scenario id>")
    ap.add_argument("--scenario", action="append", default=[], help="check only this scenario (repeatable)")
    ap.add_argument("--manifest", type=Path, help="the reporter's showcase.json (what its framework provides)")
    ap.add_argument("--out", type=Path, help="also write the JSON report to this file")
    ap.add_argument("--strict", action="store_true", help="fail on SHOULD-level differences too")
    ap.add_argument("--timeout", type=float, default=TIMEOUT, help="seconds to wait for each launch to finish")
    ap.add_argument("--sandbox", action="store_true", help="confirm RP_PROJECT is a sandbox: allows deleting")
    ap.add_argument("--cleanup", action="store_true", help="delete this run's launches afterwards (needs --sandbox)")
    ap.add_argument("--sweep", action="store_true", help="delete every skills-showcase-* launch (needs --sandbox)")
    ap.add_argument("--list", action="store_true", help="list the scenarios")
    args = ap.parse_args(argv)

    spec, scenarios = load_assets()
    if args.list:
        for s in spec["scenarios"]:
            needs = f" (needs {', '.join(s['needs'])})" if s.get("needs") else ""
            print(f"{s['id']}: {s['title']}{needs}")
        return 0
    if (args.cleanup or args.sweep) and not (args.sandbox or os.environ.get("RP_SHOWCASE_SANDBOX") == "1"):
        print("error: --cleanup and --sweep delete launches in RP_PROJECT; confirm it is a sandbox with --sandbox",
              file=sys.stderr)
        return 3
    try:
        server = Server()
        if args.sweep:
            print(json.dumps({"swept": server.delete(server.launches(PREFIX))}))
            return 0
        if not args.run or not re.fullmatch(r"[A-Za-z0-9_.]+", args.run):
            print("error: give --run <id> (letters, digits, '_' and '.')", file=sys.stderr)
            return 3
        unknown = [s for s in args.scenario if s not in scenarios]
        if unknown:
            print(f"error: unknown scenario(s): {', '.join(unknown)} (see --list)", file=sys.stderr)
            return 3
        manifest = json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest else None
        version = server.service_api()
        golden = load_golden(version)
        report: dict = {"service_api": version, "spec": spec["version"], "run": args.run,
                        "manifest": {k: manifest.get(k) for k in ("framework", "reporter", "spec")} if manifest else None}
        if manifest and manifest.get("spec") != spec["version"]:
            report["warning"] = f"the manifest names spec {manifest.get('spec')}, this checker has {spec['version']}"
        if golden is None:
            report["error"] = f"no expected trees for service-api {version}"
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 2
        results = check(server, spec, scenarios, golden, args.run, args.scenario or list(scenarios),
                        manifest, args.timeout)
        report["scenarios"] = results
        report["requirements"] = summarise(results, scenarios)
        code = exit_code(results, args.strict)
        if args.cleanup:
            report["cleanup"] = server.delete(server.launches(launch_name(args.run, "")))
    except (CheckError, urllib.error.URLError, OSError, ValueError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 3
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
