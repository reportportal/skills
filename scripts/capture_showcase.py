#!/usr/bin/env python3
"""Capture the expected showcase trees from a real server, with a reference driver.

Usage:
  RP_ENDPOINT=http://localhost:8080 RP_PROJECT=<project key> RP_API_KEY_FILE=<file> \
    python3 scripts/capture_showcase.py --sandbox [--write] [--summary FILE] [--keep] [scenario ...]

For each scenario in showcase/scenarios/ the driver sends what a reporter that
follows the requirement catalog sends (the scenario's `reference`) over
/api/v1, as the launch "skills-showcase-<run id>-<scenario id>". It then reads
the launches back with the same code as
skills/rp-reporter-build/scripts/check_showcase.py, so expected and checked
trees go through one path. The requests are authored from the catalog; the
tree is what the server made of them (statuses, statistics, issues, retries,
log levels).

Without --write the result is compared with showcase/golden/<service-api>.json
(exit 0 same, 1 different, 2 no golden yet). With --write it is stored there
after review; run scripts/render_showcase.py afterwards.

The driver writes into RP_PROJECT, so it needs --sandbox (or
RP_SHOWCASE_SANDBOX=1). At the end it deletes this run's launches and every
other launch named "skills-showcase-*" (--keep leaves this run's launches).
Exit codes: 0 same, 1 different or a scenario failed to run, 2 no golden yet,
3 cleanup failed.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "showcase" / "golden"
_spec = importlib.util.spec_from_file_location(
    "check_showcase", ROOT / "skills" / "rp-reporter-build" / "scripts" / "check_showcase.py")
cs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cs)

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("error: needs PyYAML (python3 -m pip install pyyaml)")


class Clock:
    """Strictly increasing timestamps, so that every request is later than the one before."""

    def __init__(self) -> None:
        self.t = datetime.now(timezone.utc)

    def next(self) -> str:
        self.t = max(self.t + timedelta(milliseconds=5), datetime.now(timezone.utc))
        return self.t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Driver:
    def __init__(self, server: cs.Server) -> None:
        self.s = server
        self.clock = Clock()

    def post(self, path: str, body: dict) -> dict:
        status, answer = self.s.call("POST", self.s.p(path), body)
        if status >= 300 or not isinstance(answer, dict):
            raise cs.CheckError(f"POST {path}: {status} {answer}")
        return answer

    def put(self, path: str, body: dict) -> None:
        status, answer = self.s.call("PUT", self.s.p(path), body)
        if status >= 300:
            raise cs.CheckError(f"PUT {path}: {status} {answer}")

    def log(self, launch: str, item: str, level: str, message: str) -> None:
        self.post("log/entry", {"launchUuid": launch, "itemUuid": item, "time": self.clock.next(),
                                "level": level, "message": message})

    def start(self, launch: str, parent: str | None, item: dict, **extra) -> str:
        rq = {"name": item["name"], "type": item["type"], "launchUuid": launch, "startTime": self.clock.next(),
              "codeRef": f"showcase/{item['key']}", **extra}
        return self.post("item" + (f"/{parent}" if parent else ""), rq)["id"]

    def finish(self, launch: str, item_uuid: str, status: str | None) -> None:
        rq = {"launchUuid": launch, "endTime": self.clock.next()}
        if status:
            rq["status"] = status
        self.put(f"item/{item_uuid}", rq)

    def item(self, launch: str, parent: str | None, item: dict) -> None:
        if item.get("attempts"):
            previous = None
            attempts = item["attempts"]
            for n, status in enumerate(attempts, 1):
                extra = {"uniqueId": f"showcase-{item['key']}", "testCaseId": f"showcase/{item['key']}"}
                if previous:
                    extra.update(retry=True, retryOf=previous)  # RPI-RETRY-001/002: the latest attempt
                current = self.start(launch, parent, item, **extra)
                if n < len(attempts):
                    self.log(launch, current, "error", "showcase: attempt failed")
                else:
                    for log in item.get("logs") or []:
                        self.log(launch, current, log["level"], log["message"])
                self.finish(launch, current, status)
                previous = current
            return
        current = self.start(launch, parent, item)
        for log in item.get("logs") or []:
            self.log(launch, current, log["level"], log["message"])
        for child in item.get("children") or []:
            self.item(launch, current, child)
        self.finish(launch, current, None if item.get("wrapper") else item["status"])

    def scenario(self, run_id: str, scenario: dict) -> None:
        launch = self.post("launch", {"name": cs.launch_name(run_id, scenario["id"]), "mode": "DEFAULT",
                                      "startTime": self.clock.next(),
                                      "attributes": [{"key": "showcase", "value": scenario["id"]}]})["id"]
        for item in scenario["reference"]["items"]:
            self.item(launch, None, item)
        self.put(f"launch/{launch}/finish", {"endTime": self.clock.next()})


def diff(expected, observed, path: str) -> list[str]:
    """Exact differences: the driver sends the same requests every time, so the trees must be equal."""
    if isinstance(expected, dict) and isinstance(observed, dict):
        out = []
        for k in sorted(set(expected) | set(observed)):
            out += diff(expected.get(k), observed.get(k), f"{path}.{k}")
        return out
    if expected != observed:
        return [f"{path}: expected {json.dumps(expected, ensure_ascii=False)[:160]}, "
                f"observed {json.dumps(observed, ensure_ascii=False)[:160]}"]
    return []


def load_scenarios() -> dict[str, dict]:
    out = {}
    for path in sorted((ROOT / "showcase" / "scenarios").glob("*.yaml")):
        s = yaml.safe_load(path.read_text(encoding="utf-8"))
        out[s["id"]] = s
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scenario", nargs="*")
    ap.add_argument("--sandbox", action="store_true")
    ap.add_argument("--write", action="store_true", help="store the result as showcase/golden/<service-api>.json")
    ap.add_argument("--summary", type=Path, help="append a markdown summary to this file")
    ap.add_argument("--out", type=Path, help="write the captured trees to this file")
    ap.add_argument("--keep", action="store_true", help="do not delete this run's launches")
    try:
        args = ap.parse_args(argv)
    except SystemExit as err:  # argparse exits 2, which means "no golden yet" here
        return 0 if err.code == 0 else 3
    if not (args.sandbox or os.environ.get("RP_SHOWCASE_SANDBOX") == "1"):
        sys.exit("error: the driver writes to RP_PROJECT and deletes skills-showcase-* launches there; "
                 "confirm it is a sandbox project with --sandbox or RP_SHOWCASE_SANDBOX=1")
    scenarios = load_scenarios()
    selected = args.scenario or list(scenarios)
    unknown = [s for s in selected if s not in scenarios]
    if unknown:
        sys.exit(f"error: unknown scenario(s): {', '.join(unknown)}")

    server = cs.Server()
    version = server.service_api()
    if not version:
        print("error: /api/info gives no service-api version", file=sys.stderr)
        return 3
    run_id = uuid.uuid4().hex[:8]
    driver = Driver(server)
    captured: dict = {"service_api": version, "scenarios": {}}
    errors: dict = {}
    code = 0
    try:
        server.delete(server.launches(cs.PREFIX))  # leftovers of earlier runs
        for sid in selected:
            try:
                driver.scenario(run_id, scenarios[sid])
            except cs.CheckError as err:
                errors[sid] = str(err)
        for sid in selected:
            if sid in errors:
                continue
            named, finished, items, logs = server.read(cs.launch_name(run_id, sid))
            if not named or not finished:
                errors[sid] = "launch not found" if not named else "launch not finished"
                continue
            captured["scenarios"][sid] = cs.observe_tree(scenarios[sid], named[-1], items, logs, len(named))
    except (cs.CheckError, OSError) as err:
        errors["(run)"] = str(err)
    finally:
        try:
            # this run's launches unless --keep, and leftovers of other runs either way
            server.delete([launch for launch in server.launches(cs.PREFIX)
                           if not (args.keep and launch["name"].startswith(cs.launch_name(run_id, "")))])
        except (cs.CheckError, OSError) as err:
            print(f"error: cleanup failed: {err}", file=sys.stderr)
            code = 3
    if args.out:
        args.out.write_text(json.dumps(captured, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                            encoding="utf-8")
    target = GOLDEN / f"{version}.json"
    lines = [f"### Showcase, service-api {version} (run {run_id})", ""]
    if errors:  # a broken capture fails, also where no expected trees exist yet (exit 2 is only a warning)
        lines += ["Scenarios that failed to run: " + ", ".join(f"`{k}` ({v})" for k, v in errors.items()), ""]
        code = max(code, 1)
    elif args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():  # a partial capture keeps the other scenarios that still exist
            old = json.loads(target.read_text(encoding="utf-8")).get("scenarios", {})
            captured["scenarios"] = {**{k: v for k, v in old.items() if k in scenarios}, **captured["scenarios"]}
        target.write_text(json.dumps(captured, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                          encoding="utf-8")
        lines.append(f"wrote {target.relative_to(ROOT)}; run scripts/render_showcase.py")
    elif not target.exists():
        lines.append(f"No expected trees for service-api {version} yet. Review the capture, then store it with "
                     "`python3 scripts/capture_showcase.py --sandbox --write`.")
        code = max(code, 2)
    else:
        golden = json.loads(target.read_text(encoding="utf-8"))
        diffs = {}
        for sid, observed in captured["scenarios"].items():
            found = diff(golden["scenarios"].get(sid), observed, sid)
            if found:
                diffs[sid] = found
        if diffs:
            lines += [f"**Differences** from `{target.relative_to(ROOT)}`. The server may have changed behaviour: "
                      "check the facts the scenarios cite before updating the expected trees.", "", "```"]
            for found in diffs.values():
                lines += found
            lines.append("```")
            code = max(code, 1)
        else:
            lines.append(f"Same as `{target.relative_to(ROOT)}` ({len(captured['scenarios'])} scenarios).")
    text = "\n".join(lines) + "\n"
    print(text)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
