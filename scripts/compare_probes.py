#!/usr/bin/env python3
"""Compare a run of scripts/probe_server.py with the expected observations.

Usage:
  python3 scripts/compare_probes.py OBSERVED.json                 # compare with facts/probes/<service-api>.json
  python3 scripts/compare_probes.py OBSERVED.json --write         # store OBSERVED as the expected result
  python3 scripts/compare_probes.py OBSERVED.json --summary FILE  # also append a markdown summary

Both sides are normalised first: identifiers, UUIDs, times, waits and
cleanup counters differ on every run and are replaced or dropped, so what is
left is what the server did. Exit codes: 0 same, 1 different, 2 no expected
result for this service-api version yet (run with --write after reviewing the
observations). Only the standard library is needed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = ROOT / "facts" / "probes"

# Keys whose values change on every run.
DROP_KEYS = {"date", "run_id", "cleanup", "cleanup_before", "id", "uuid", "startTime", "endTime", "time",
             "number"}
DROP_SUFFIXES = ("_s", "_after_s", "_ms")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ISO_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?")
NUMBERS = re.compile(r"\d+(?:,\d+)*")
BRACKETS = re.compile(r"\[(?:[^\[\]]|\[\])+\]")  # a [..] group; "[]" may occur inside


def normalise(value, key: str = ""):
    if isinstance(value, dict):
        return {k: normalise(v, k) for k, v in sorted(value.items())
                if k not in DROP_KEYS and not k.endswith(DROP_SUFFIXES)}
    if isinstance(value, list):
        return [normalise(v, key) for v in value]
    if isinstance(value, str):
        value = UUID.sub("<uuid>", value)
        value = ISO_TIME.sub("<time>", value)
        if key == "path" or " " in value:  # item paths and server messages carry database ids
            value = NUMBERS.sub("<n>", value)
        groups = BRACKETS.findall(value)
        if len(groups) > 1:  # validation errors come in no fixed order
            value = BRACKETS.sub("", value).rstrip() + " " + " ".join(sorted(groups))
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 10**9:
        return "<timestamp>"  # epoch milliseconds
    return value


def diff(expected, observed, path: str = "") -> list[str]:
    if isinstance(expected, dict) and isinstance(observed, dict):
        out = []
        for k in sorted(set(expected) | set(observed)):
            where = f"{path}.{k}" if path else k
            if k not in observed:
                out.append(f"{where}: missing (expected {json.dumps(expected[k])[:120]})")
            elif k not in expected:
                out.append(f"{where}: new (observed {json.dumps(observed[k])[:120]})")
            else:
                out += diff(expected[k], observed[k], where)
        return out
    if expected != observed:
        return [f"{path}: expected {json.dumps(expected)[:160]}, observed {json.dumps(observed)[:160]}"]
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("observed", type=Path)
    ap.add_argument("--write", action="store_true", help="store the observations as the expected result")
    ap.add_argument("--summary", type=Path, help="append a markdown summary to this file")
    args = ap.parse_args()

    run = json.loads(args.observed.read_text(encoding="utf-8"))
    version = (run.get("server") or {}).get("version")
    if not version or not re.fullmatch(r"\d+\.\d+\.\d+", str(version)):
        sys.exit(f"error: the run has no service-api version (server = {run.get('server')!r})")
    errors = {name: r["error"] for name, r in run.get("probes", {}).items() if "error" in r}
    observed = {"service_api": version, "probes": normalise(run.get("probes", {}))}
    target = EXPECTED / f"{version}.json"
    lines = [f"### service-api {version}", ""]

    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(observed, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {target.relative_to(ROOT)}")
        return 0

    if not target.exists():
        lines += [f"No expected result for service-api {version} yet. Review the observations, then store them "
                  f"with `python3 scripts/compare_probes.py <file> --write`."]
        code = 2
    else:
        expected = json.loads(target.read_text(encoding="utf-8"))
        changes = diff(expected["probes"], observed["probes"])
        if changes:
            lines += [f"**{len(changes)} difference(s)** from `{target.relative_to(ROOT)}`. The server may have "
                      "changed behaviour: check the facts these probes support before updating the expected "
                      "result.", "", "```", *changes, "```"]
            code = 1
        else:
            lines += [f"Same as `{target.relative_to(ROOT)}` ({len(observed['probes'])} probes)."]
            code = 0
    if errors:
        lines += ["", "Probes that failed to run: " + ", ".join(f"`{k}` ({v})" for k, v in errors.items())]
        code = max(code, 1)
    text = "\n".join(lines) + "\n"
    print(text)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
