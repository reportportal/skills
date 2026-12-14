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
(exit 0 same, 1 different, 2 no golden yet or a scenario it does not have yet).
With --write it is stored there after review (a partial capture keeps the other
scenarios); run scripts/render_showcase.py afterwards. --record stores the raw
read-backs (the fields the checker uses) for unit tests.

The driver writes into RP_PROJECT, so it needs --sandbox (or
RP_SHOWCASE_SANDBOX=1). At the start and the end it deletes this run's
launches (--keep leaves them) and leftovers of other runs named
"skills-showcase-*": finished ones older than 30 minutes and any older than a
day. A reporter run being checked on the same sandbox is left alone.
Exit codes: 0 same, 1 different or a scenario failed to run (also when some
scenarios have no expected tree yet), 2 no golden yet or only scenarios
without an expected tree, 3 usage error, unreachable server or failed cleanup.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "showcase" / "golden"
NAME_LIMIT = 1024  # RPF-LIMIT-002, RPI-LIMIT-001
ATTRIBUTES_LIMIT = 256  # RPF-LIMIT-004, RPI-LIMIT-003
ATTRIBUTE_LENGTH = 128  # RPI-LIMIT-004 (the reporters' convention; the server cuts at 512)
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


def cut(text: str, limit: int, mark: str = "...") -> str:
    """Shorten to `limit` UTF-16 code units with a trailing mark, never splitting a character (RPI-LIMIT-002)."""
    if cs.utf16_len(text) <= limit:
        return text
    out, size = [], 0
    for ch in text:
        width = 2 if ord(ch) > 0xFFFF else 1
        if size + width > limit - len(mark):
            break
        out.append(ch)
        size += width
    return "".join(out) + mark


def launch_attributes(scenario: dict) -> list[dict]:
    """What the driver sends: its system attribute agent first, so a cut cannot drop it (RPI-ATTR-002), the
    showcase attribute, then the scenario's generated attributes showcase-1 ... showcase-<count> with the
    value value-<n> (showcase-1 has <long> x instead); values cut to 128 (RPI-LIMIT-004), at most 256 in all
    (RPI-LIMIT-003, the first ones kept)."""
    version = (ROOT / "showcase" / "VERSION").read_text(encoding="utf-8").strip()
    out = [{"key": "agent", "value": f"skills-showcase-driver|{version}", "system": True},
           {"key": "showcase", "value": scenario["id"]}]
    spec = (scenario["reference"].get("launch") or {}).get("attributes")
    if spec:
        out += [{"key": f"showcase-{n}", "value": "x" * spec["long"] if n == 1 else f"value-{n}"}
                for n in range(1, spec["count"] + 1)]
    return [{**a, "key": cut(a["key"], ATTRIBUTE_LENGTH), "value": cut(a["value"], ATTRIBUTE_LENGTH)}
            for a in out[:ATTRIBUTES_LIMIT]]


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

    def log(self, launch: str, item: str, level: str, message: str, file: dict | None = None) -> None:
        rq = {"launchUuid": launch, "itemUuid": item, "time": self.clock.next(), "level": level, "message": message}
        if not file:
            self.post("log/entry", rq)
            return
        # RPI-LOG-004: a JSON array in json_request_part, the file part named after file.name
        rq["file"] = {"name": file["name"]}
        boundary = "skillsshowcase" + uuid.uuid4().hex
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"json_request_part\"\r\n"
                f"Content-Type: application/json\r\n\r\n{json.dumps([rq], ensure_ascii=False)}\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{file['name']}\"\r\n"
                f"Content-Type: text/plain\r\n\r\n").encode() \
            + file["content"].encode("utf-8") + f"\r\n--{boundary}--\r\n".encode()
        status, answer = self.s.call("POST", self.s.p("log"), raw=body,
                                     ctype=f"multipart/form-data; boundary={boundary}")
        # RPI-LOG-008: the batch answers 201 also when an entry was not saved
        if status >= 300 or not isinstance(answer, dict) or any(
                not r.get("id") or r.get("message") for r in answer.get("responses") or [{}]):
            raise cs.CheckError(f"POST log (multipart): {status} {answer}")

    def start(self, launch: str, parent: str | None, item: dict, **extra) -> str:
        rq = {"name": cut(cs.full_name(item), NAME_LIMIT), "type": item["type"], "launchUuid": launch,
              "startTime": self.clock.next(), "codeRef": f"showcase/{item['key']}", **extra}
        if item.get("hasStats") is False:  # RPI-ITEM-004; RPF-ITEM-007: its children too
            rq["hasStats"] = False
        if item.get("parameters"):  # RPI-ID-004
            rq["parameters"] = [{"key": p["key"], "value": str(p["value"])} for p in item["parameters"]]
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
                        self.log(launch, current, log["level"], log["message"], log.get("file"))
                self.finish(launch, current, status)
                previous = current
            return
        current = self.start(launch, parent, item)
        for log in item.get("logs") or []:
            self.log(launch, current, log["level"], log["message"], log.get("file"))
        for child in item.get("children") or []:
            self.item(launch, current, child)
        self.finish(launch, current, None if item.get("wrapper") else item["status"])

    def scenario(self, run_id: str, scenario: dict) -> None:
        launch = self.post("launch", {"name": cs.launch_name(run_id, scenario["id"]), "mode": "DEFAULT",
                                      "startTime": self.clock.next(),
                                      "attributes": launch_attributes(scenario)})["id"]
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


def compare_golden(golden: dict, captured: dict) -> tuple[dict[str, list[str]], list[str]]:
    """Differences per scenario, and the captured scenarios the golden has no tree for yet (a new scenario
    whose expected tree for this version is still to be captured: a warning, not a difference)."""
    diffs, new = {}, []
    for sid, observed in captured["scenarios"].items():
        if sid not in (golden.get("scenarios") or {}):
            new.append(sid)
            continue
        found = diff(golden["scenarios"][sid], observed, sid)
        if found:
            diffs[sid] = found
    return diffs, new


RANK = {0: 0, 2: 1, 1: 2, 3: 3}  # 3 (usage, cleanup) > 1 (difference, failed scenario) > 2 (warning) > 0
STALE = 30 * 60  # seconds: another run's finished launch older than this is a leftover
ABANDONED = 24 * 3600  # seconds: another run's launch still IN_PROGRESS after this is a leftover too


def shown(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def worse(a: int, b: int) -> int:
    """The exit code that wins: a difference is never hidden behind the warning 2."""
    return a if RANK[a] >= RANK[b] else b


def sweepable(launches: list[dict], own: str, now: float, keep: bool = False) -> list[dict]:
    """Launches a capture may delete: this run's (unless keep), and leftovers of other runs, which are
    finished and older than STALE, or older than ABANDONED. Another run's live or recent launch (a
    reporter being checked on the same sandbox) is never touched."""
    out = []
    for launch in launches:
        if launch["name"].startswith(own):
            if not keep:
                out.append(launch)
            continue
        age = now - cs.instant(launch.get("startTime"))
        if age > ABANDONED or (age > STALE and launch.get("status") != "IN_PROGRESS"):
            out.append(launch)
    return out


RECORDED_ITEM = ("id", "name", "type", "status", "hasStats", "startTime", "path", "parent", "issue", "retries",
                 "parameters")
RECORDED_LOG = ("id", "time", "level", "message", "file")


def recorded(launch: dict, items: list[dict], logs: dict) -> dict:
    """The read-back of one scenario, cut to what observe_tree uses, for unit tests."""
    def pick(d: dict, keys) -> dict:
        return {k: d[k] for k in keys if k in d}
    return {"launch": pick(launch, ("status", "statistics", "attributes")),
            "items": [pick(i, RECORDED_ITEM) for i in items],
            "logs": {str(k): [pick(g, RECORDED_LOG) for g in v] for k, v in logs.items() if v}}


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
    ap.add_argument("--record", type=Path, help="write the raw read-backs (for unit tests) to this file")
    try:
        args = ap.parse_args(argv)
    except SystemExit as err:  # argparse exits 2, which means "no golden yet" here
        return 0 if err.code == 0 else 3
    if not (args.sandbox or os.environ.get("RP_SHOWCASE_SANDBOX") == "1"):
        print("error: the driver writes to RP_PROJECT and deletes skills-showcase-* launches there; "
              "confirm it is a sandbox project with --sandbox or RP_SHOWCASE_SANDBOX=1", file=sys.stderr)
        return 3
    scenarios = load_scenarios()
    selected = args.scenario or list(scenarios)
    unknown = [s for s in selected if s not in scenarios]
    if unknown:
        print(f"error: unknown scenario(s): {', '.join(unknown)}", file=sys.stderr)
        return 3
    try:
        server = cs.Server()
        version = server.service_api()
    except (cs.CheckError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 3
    if not version:
        print("error: /api/info gives no service-api version", file=sys.stderr)
        return 3
    run_id = uuid.uuid4().hex[:8]
    driver = Driver(server)
    captured: dict = {"service_api": version, "scenarios": {}}
    readbacks: dict = {"service_api": version, "scenarios": {}}
    errors: dict = {}
    code = 0
    own = cs.launch_name(run_id, "")
    try:
        server.delete(sweepable(server.launches(cs.PREFIX), own, time.time()))  # leftovers of earlier runs
        for sid in selected:
            try:
                driver.scenario(run_id, scenarios[sid])
            except cs.CheckError as err:
                errors[sid] = str(err)
        for sid in selected:
            if sid in errors:
                continue
            try:
                named, finished, items, logs = server.read(cs.launch_name(run_id, sid),
                                                           files=cs.wants_files(scenarios[sid]))
            except cs.CheckError as err:  # one scenario that cannot be read keeps the others' trees
                errors[sid] = str(err)
                continue
            if not named or not finished:
                errors[sid] = "launch not found" if not named else "launch not finished"
                continue
            captured["scenarios"][sid] = cs.observe_tree(scenarios[sid], named[-1], items, logs, len(named))
            readbacks["scenarios"][sid] = recorded(named[-1], items, logs)
    except (cs.CheckError, OSError) as err:
        errors["(run)"] = str(err)
    finally:
        try:
            # this run's launches unless --keep, and stale leftovers of other runs
            server.delete(sweepable(server.launches(cs.PREFIX), own, time.time(), keep=args.keep))
        except (cs.CheckError, OSError) as err:
            print(f"error: cleanup failed: {err}", file=sys.stderr)
            code = 3
    if args.out:
        args.out.write_text(json.dumps(captured, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                            encoding="utf-8")
    if args.record:
        args.record.write_text(json.dumps(readbacks, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
                               encoding="utf-8")
    target = GOLDEN / f"{version}.json"
    lines = [f"### Showcase, service-api {version} (run {run_id})", ""]
    if errors:  # a broken capture fails, also where no expected trees exist yet (exit 2 is only a warning)
        lines += ["Scenarios that failed to run: " + ", ".join(f"`{k}` ({v})" for k, v in errors.items()), ""]
        code = worse(code, 1)
    elif args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():  # a partial capture keeps the other scenarios that still exist
            old = json.loads(target.read_text(encoding="utf-8")).get("scenarios", {})
            captured["scenarios"] = {**{k: v for k, v in old.items() if k in scenarios}, **captured["scenarios"]}
        target.write_text(json.dumps(captured, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                          encoding="utf-8")
        lines.append(f"wrote {shown(target)}; run scripts/render_showcase.py")
    elif not target.exists():
        lines.append(f"No expected trees for service-api {version} yet. Review the capture, then store it with "
                     "`python3 scripts/capture_showcase.py --sandbox --write`.")
        code = worse(code, 2)
    else:
        golden = json.loads(target.read_text(encoding="utf-8"))
        diffs, new = compare_golden(golden, captured)
        if new:
            lines += [f"No expected trees in `{shown(target)}` yet for: {', '.join(new)}. Review the "
                      "capture, then store it with `python3 scripts/capture_showcase.py --sandbox --write`.", ""]
            code = worse(code, 2)
        if diffs:
            lines += [f"**Differences** from `{shown(target)}`. The server may have changed behaviour: "
                      "check the facts the scenarios cite before updating the expected trees.", "", "```"]
            for found in diffs.values():
                lines += found
            lines.append("```")
            code = worse(code, 1)
        else:
            lines.append(f"Same as `{shown(target)}` ({len(captured['scenarios']) - len(new)} scenarios).")
    text = "\n".join(lines) + "\n"
    print(text)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
