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
the server's service-api version (assets/showcase/golden/<version>.json; when
there is none for the exact version, the newest one of the same major.minor
line, with a warning).

Reading needs no confirmation. Deleting does: --cleanup (this run's launches)
and --sweep (every launch whose name starts with "skills-showcase-") need
--sandbox (or RP_SHOWCASE_SANDBOX=1), because they delete launches in
RP_PROJECT. Nothing else is ever deleted. The API key is read from
RP_API_KEY_FILE (or RP_API_KEY) and is never printed.

Prints a JSON report: per scenario match | differ | missing | not_applicable |
no_expected | error, every difference with the requirement it breaks and its
level, the observed values a scenario reports for information (stored name
length, attachment, kept launch attributes) under "reported" also when it
matches, and a summary per requirement. Exit codes: 0 no MUST-level difference
(--strict: no MUST or SHOULD difference), 1 such a difference, a missing launch
(unless its scenario maps launch.missing lower) or
an error reading one, 2 no expected tree for this server version or scenario,
3 usage error, unconfirmed sandbox, unreachable server or failed cleanup.
Only the standard library is needed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter
from typing import Any, Callable, Iterable

PREFIX = "skills-showcase-"
ASSETS = Path(__file__).resolve().parent.parent / "assets" / "showcase"
TIMEOUT = 90.0
JUDGED = ("MUST", "SHOULD")
FILLER = 64  # a cut long name keeps at least this many of its filler x
MARKER = 16  # letters and digits a reporter may append to a cut name (a hash), after the filler
ATTRIBUTES_LIMIT, ATTRIBUTE_VALUE_LIMIT = 256, 512  # RPF-LIMIT-004, RPF-LIMIT-005


class CheckError(RuntimeError):
    pass


# pure helpers (unit-tested) ----------------------------------------------------
def slug(name: str) -> str:
    """Name as compared: NFC, case-folded, letters and digits only (any script), without a leading "test"."""
    s = "".join(ch for ch in unicodedata.normalize("NFC", str(name)).casefold() if ch.isalnum())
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


def instant(value) -> float:
    """A start time as seconds: epoch milliseconds or ISO 8601 with any number of fraction digits."""
    if isinstance(value, (int, float)):
        return float(value) / 1000.0
    text = str(value or "")
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?", text)
    if not m:
        return 0.0
    base = datetime.fromisoformat(m.group(1) + ("+00:00" if m.group(3) in (None, "Z") else m.group(3)))
    return base.timestamp() + float("0." + (m.group(2) or "0"))


def by_start(items: Iterable[dict]) -> list[dict]:
    return sorted(items, key=lambda i: (instant(i.get("startTime")), i.get("id") or 0))


def ancestors(item: dict, index: dict[int, dict]) -> list[int]:
    """IDs above an item: from its path ("1.2.3", the item last) or else its parent chain."""
    path = item.get("path")
    if path:
        ids = [int(p) for p in str(path).split(".") if p.isdigit()]
        return ids[:-1] if ids and ids[-1] == item.get("id") else ids
    out, parent = [], item.get("parent")
    while parent is not None and parent in index and parent not in out:
        out.append(parent)
        parent = index[parent].get("parent")
    return out


def walk(reference: list[dict]) -> Iterable[dict]:
    for item in reference:
        yield item
        yield from walk(item.get("children") or [])


def keyed(reference: list[dict]) -> list[dict]:
    """Reference items that are compared: everything except wrappers."""
    return [item for item in walk(reference) if not item.get("wrapper")]


def utf16_len(text) -> int:
    """Length as the server counts it: UTF-16 code units (RPF-LIMIT-003)."""
    return len(str(text).encode("utf-16-le")) // 2


def full_name(ref: dict) -> str:
    """The test name of a reference item: `name`, padded with "x" to `length` characters when it has one."""
    name = str(ref["name"])
    if ref.get("length"):
        name += " " + "x" * max(0, int(ref["length"]) - len(name) - 1)
    return name


def hook_family(item_type) -> str | None:
    """BEFORE_ or AFTER_ for a hook item type (BEFORE_METHOD, AFTER_CLASS, ...), else None."""
    text = str(item_type or "")
    return next((f for f in ("BEFORE_", "AFTER_") if text.startswith(f)), None)


def parameters(item: dict) -> list[dict]:
    """Stored parameters in a stable order: the server does not keep the order they were sent in."""
    found = [{"key": p.get("key"), "value": p.get("value")} for p in item.get("parameters") or []]
    return sorted(found, key=lambda p: (str(p["value"]), str(p["key"])))


def unquote(value) -> str:
    text = str(value).strip()
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"" else text


def values(params: list[dict] | None) -> list[str]:
    """Parameter values as compared: without surrounding quotes (repr-style values), sorted."""
    return sorted(unquote(p.get("value")) for p in params or [])


def has_values(want: list[str], stored: list[str]) -> bool:
    """The reference values are among the stored ones (a framework may add more, an index for example)."""
    return not Counter(want) - Counter(stored)


def candidates(name: str, items: list[dict], index: dict[int, dict], prefix: bool = False) -> list[dict]:
    """Stored items that stand for the reference item `name`.

    A container or a nested step with the same name (class TestFailed around test_failed,
    describe('failed') around it('failed')) is not the test: items that are ancestors of
    another match are dropped, and nested steps (hasStats false) when a counted match exists.
    With prefix, a long name the reporter cut matches: `name` with anything before it (a framework
    prefix such as tests/test_x.py::), followed by at least FILLER of its filler x and at most MARKER
    letters or digits (a hash marker; punctuation such as "..." or brackets is ignored anyway).
    """
    want = slug(name)
    pattern = re.compile(re.escape(want) + "x{%d,}.{0,%d}$" % (FILLER, MARKER), re.S)

    def match(stored: str) -> bool:
        return bool(pattern.search(stored)) if prefix else stored == want

    found = [i for i in items if match(slug(i.get("name") or ""))]
    above = {a for i in found for a in ancestors(i, index)}
    found = [i for i in found if i.get("id") not in above]
    if any(i.get("hasStats") is not False for i in found):
        found = [i for i in found if i.get("hasStats") is not False]
    return by_start(found)


def find(ref: dict, items: list[dict], index: dict[int, dict], ordinal: int = 0) -> list[dict]:
    """Stored items that stand for a reference item, oldest first.

    A hook (BEFORE_*/AFTER_*) is found by its type, since frameworks name hooks in their own way.
    Hooks of the family with the reference status come first (a passing BEFORE_SUITE is not the
    failed setup): the exact type, the reference name, any; then hooks of the exact type or name
    whatever their status; then an item with the reference name (a hook reported as a STEP).
    An instance of a parametrized test is found by its parameter values (the reference ones among
    the stored ones), else by its name followed by the values (TestParametrized/alpha,
    test_parametrized[alpha]), else as the `ordinal`-th item with the test's name. A long name is
    matched by its start and filler (see candidates).
    """
    family = hook_family(ref.get("type"))
    if family:
        hooks = [i for i in items if hook_family(i.get("type")) == family]
        exact = [i for i in hooks if i.get("type") == ref["type"]]
        same_name = [i for i in hooks if slug(i.get("name") or "") == slug(ref["name"])]
        same_status = [i for i in hooks if i.get("status") == ref.get("status")]
        for found in ([i for i in exact if i in same_status], [i for i in same_name if i in same_status],
                      same_status, exact, same_name):
            if found:
                return by_start(found)
        return candidates(ref["name"], items, index)
    if ref.get("parameters"):
        want = values(ref["parameters"])
        found = [i for i in items if i.get("parameters") and has_values(want, values(i["parameters"]))]
        if found:
            return by_start(found)
        start = slug(ref["name"])
        found = [i for i in items if slug(i.get("name") or "").startswith(start)
                 and all(slug(v) in slug(i.get("name") or "")[len(start):] for v in want)]
        above = {a for i in found for a in ancestors(i, index)}
        found = [i for i in found if i.get("id") not in above]
        if found:
            return by_start(found)
        same = candidates(ref["name"], items, index)  # instances told apart by nothing but their order
        return [same[ordinal]] if ordinal < len(same) else []
    return candidates(ref["name"], items, index, prefix=bool(ref.get("length")))


def user_attributes(launch: dict) -> dict:
    """The scenario's own launch attributes (showcase-<n>) that the server kept: how many, and the longest value."""
    kept = [a for a in launch.get("attributes") or []
            if not a.get("system") and re.fullmatch(r"showcase-\d+", str(a.get("key") or ""))]
    return {"count": len(kept), "longest": max((utf16_len(a.get("value") or "") for a in kept), default=0)}


def observed_log(log: dict) -> dict:
    out = {"level": log.get("level"), "message": log.get("message")}
    if "file" in log:  # read with files=True: the stored attachment
        out["file"] = log["file"]
    return out


def observe_tree(scenario: dict, launch: dict, items: list[dict], logs: dict[int, list[dict]],
                 launches: int = 1) -> dict:
    """Reduce what the server stored for one scenario to the fields that are compared.

    Fields a scenario does not ask for (parameters, name length, attachments, launch attributes)
    are left out, so adding them did not change the trees of the other scenarios.
    """
    tree: dict = {"launch": {"status": launch.get("status"),
                             "executions": dict(sorted(((launch.get("statistics") or {}).get("executions")
                                                        or {}).items())),
                             "defects": defects(launch.get("statistics")),
                             "count": launches},
                  "items": {}}
    if (scenario["reference"].get("launch") or {}).get("attributes"):
        tree["launch"]["attributes"] = user_attributes(launch)
    index = {i.get("id"): i for i in items}
    seen: Counter = Counter()
    for ref in keyed(scenario["reference"]["items"]):
        found = find(ref, items, index, seen[slug(ref["name"])])
        seen[slug(ref["name"])] += 1
        if not found:
            tree["items"][ref["key"]] = None
            continue
        main = found[-1]
        attempts = []
        for item in found:
            attempts += [r.get("status") for r in by_start(item.get("retries") or [])] + [item.get("status")]
        below = [i["id"] for i in items if main.get("id") in ancestors(i, index)]  # nested steps of the test
        own = [log for iid in [main.get("id"), *below] for log in logs.get(iid, [])]
        tree["items"][ref["key"]] = {
            "type": main.get("type"),
            "hasStats": main.get("hasStats"),
            "status": main.get("status"),
            "issue": issue_group(main.get("issue")),
            "visible": len(found),
            "attempts": attempts,
            "logs": [observed_log(log)
                     for log in sorted(own, key=lambda g: (instant(g.get("time")), g.get("id") or 0))],
        }
        if ref.get("parameters"):
            tree["items"][ref["key"]]["parameters"] = parameters(main)
        if ref.get("length"):
            tree["items"][ref["key"]]["nameLength"] = utf16_len(main.get("name") or "")
    either = scenario["reference"].get("either")
    if either:  # the outcome may show on any of these items: failed on one, the error logged on one
        shown = [tree["items"].get(k) for k in either if tree["items"].get(k)]
        tree["either"] = {"failed": any(i["status"] == "FAILED" for i in shown),
                          "logs": [g for i in shown for g in i["logs"] if str(g.get("level")).lower() == "error"]}
    return tree


def logs_match(expected: list[dict], observed: list[dict]) -> list[dict]:
    """Expected logs that have no stored log of the same level whose message contains theirs."""
    return [e for e in expected
            if not any(str(o.get("level")).lower() == str(e.get("level")).lower()
                       and str(e.get("message")) in str(o.get("message") or "")
                       for o in observed)]


def files_match(expected: list[dict], observed: list[dict]) -> list[tuple[dict, list]]:
    """Expected attachments whose log is stored but without the same file (content type, size, sha256)."""
    out = []
    for e in expected:
        if not e.get("file"):
            continue
        same = [o for o in observed if str(o.get("level")).lower() == str(e.get("level")).lower()
                and str(e.get("message")) in str(o.get("message") or "")]
        want = {k: e["file"].get(k) for k in ("contentType", "size", "sha256")}
        if same and not any({k: (o.get("file") or {}).get(k) for k in want} == want for o in same):
            out.append((e, [o.get("file") for o in same]))
    return out


def reported(observed: dict) -> dict:
    """The scenario-specific values the scenarios promise to report (name length, stored files, kept launch
    attributes), so they are in the report whether the scenario matches or not. Never judged here."""
    out: dict = {}
    if "attributes" in observed["launch"]:
        out["launch.attributes"] = observed["launch"]["attributes"]
    for key, item in observed["items"].items():
        if not item:
            continue
        if "nameLength" in item:
            out[f"items.{key}.nameLength"] = item["nameLength"]
        files = [log["file"] for log in item.get("logs") or [] if log.get("file")]
        if files:
            out[f"items.{key}.logs.file"] = files
    return out


def policy_for(policy: dict, scenario: dict | None) -> dict:
    """The comparison policy of one scenario: compare.yaml with the scenario's own `compare` on top."""
    return {**policy, **((scenario or {}).get("compare") or {})}


def compare(expected: dict, observed: dict, policy: dict) -> list[dict]:
    """Differences between an expected and an observed tree, each tied to a requirement.

    A rule for the exact path (items.<key>.<field>, from a scenario's `compare`) wins over the
    rule for the field (item.<field>). Fields missing from the expected tree are not compared.
    """
    out: list[dict] = []

    def add(path: str, field: str, exp, obs, note: str | None = None, key: str | None = None,
            info: bool = False) -> None:
        rule = {} if info else policy[key] if key in policy else policy.get(field) or {}
        otherwise = rule.get("except")
        if otherwise and obs in otherwise["values"]:  # e.g. PASSED: a plain wrong status, not the scenario's case
            rule = otherwise
        entry = {"path": path, "expected": exp, "observed": obs,
                 "requirement": rule.get("requirement"), "level": rule.get("level", "INFO")}
        if note:
            entry["note"] = note
        out.append(entry)

    if observed["launch"].get("count", 1) != 1:
        add("launch.count", "launch.count", 1, observed["launch"].get("count"),
            "more than one launch has this name: one run must produce one launch")
    if "attributes" in expected["launch"]:  # bounds, not the driver's own count: reporters add system attributes
        kept = observed["launch"].get("attributes") or {}
        if not (1 <= kept.get("count", 0) <= ATTRIBUTES_LIMIT and kept.get("longest", 0) <= ATTRIBUTE_VALUE_LIMIT):
            add("launch.attributes", "launch.attributes",
                f"1 to {ATTRIBUTES_LIMIT} kept, values up to {ATTRIBUTE_VALUE_LIMIT}", kept)
    for field in ("status", "executions", "defects"):
        if expected["launch"].get(field) != observed["launch"].get(field):
            add(f"launch.{field}", f"launch.{field}", expected["launch"].get(field), observed["launch"].get(field))
    for key, exp in expected["items"].items():
        obs = observed["items"].get(key)
        if exp is None:
            continue
        where = f"items.{key}"
        if obs is None:
            add(where, "item.missing", "present", None,
                "no item with this name: check the test name against references/showcase.md before the status",
                key=f"{where}.missing")
            continue
        for field in ("visible", "attempts", "status", "issue", "type", "hasStats", "nameLength"):
            if field == "nameLength" and field not in exp:
                continue
            if field == "attempts" and len(exp.get(field) or []) <= 1 and len(obs.get(field) or []) <= 1:
                continue  # a single attempt is the status, compared on its own
            e, o = exp.get(field), obs.get(field)
            if field == "type" and hook_family(e) and hook_family(e) == hook_family(o) and e != o:
                add(f"{where}.type", "item.type", e, o, "another hook type of the same family", info=True)
            elif e != o:
                add(f"{where}.{field}", f"item.{field}", e, o, key=f"{where}.{field}")
        if "parameters" in exp:
            e, o = exp["parameters"], obs.get("parameters") or []
            if not has_values(values(e), values(o)) or any(not str(p.get("key") or "").strip() for p in o):
                add(f"{where}.parameters", "item.parameters", e, o, key=f"{where}.parameters")
            elif Counter(str(p.get("key")) for p in e) - Counter(str(p.get("key")) for p in o):
                add(f"{where}.parameters.keys", "item.parameters.keys", e, o, key=f"{where}.parameters.keys",
                    note="the values match; parameter keys depend on how the framework names arguments")
        for log in logs_match(exp.get("logs") or [], obs.get("logs") or []):
            field = "logs.error" if str(log.get("level")).lower() == "error" else "logs"
            add(f"{where}.logs", f"item.{field}", log, None, key=f"{where}.{field}")
        for log, stored in files_match(exp.get("logs") or [], obs.get("logs") or []):
            add(f"{where}.logs.file", "item.logs.file", log["file"], stored, key=f"{where}.logs.file")
    if "either" in expected:
        exp, obs = expected["either"], observed.get("either") or {}
        if exp.get("failed") and not obs.get("failed"):
            add("either.failed", "either.failed", True, False, "no item of the group is FAILED")
        for log in logs_match(exp.get("logs") or [], obs.get("logs") or []):
            add("either.logs", "either.logs.error", log, None, "the error is logged on no item of the group")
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


def summarise(results: dict, scenarios: dict, policy: dict) -> dict:
    """Per requirement that a compared field checks: fail when a difference cites it or its launch is missing."""
    out: dict = {}
    for sid, res in results.items():
        if res["result"] in ("not_applicable", "no_expected"):
            continue
        if res["result"] == "missing" and res.get("level") == "INFO":
            continue
        checked = {rule["requirement"] for rule in policy_for(policy, scenarios[sid]).values()
                   if rule.get("requirement")}
        cited = {d["requirement"]: d["level"] for d in res.get("differences", []) if d.get("requirement")}
        for req in sorted((set(scenarios[sid].get("covers") or []) & checked) | set(cited)):
            entry = out.setdefault(req, {"result": "pass", "scenarios": []})
            entry["scenarios"].append(sid)
            if res["result"] in ("missing", "error") or req in cited:
                entry["result"] = "fail"
                if req in cited:
                    entry["level"] = cited[req]
    return dict(sorted(out.items()))


def exit_code(results: dict, strict: bool) -> int:
    code = 0
    for res in results.values():
        if res["result"] == "error":
            return 1
        if res["result"] == "missing" and (res.get("level", "MUST") == "MUST"
                                           or (strict and res.get("level") in JUDGED)):
            return 1
        if res["result"] == "no_expected":
            code = 2
        for d in res.get("differences", []):
            if d.get("level") == "MUST" or (strict and d.get("level") in JUDGED):
                return 1
    return code


def pick_golden(version: str | None, available: Iterable[str]) -> tuple[str | None, str | None]:
    """The golden for a service-api version: exact, else the newest of the same major.minor line."""
    names = set(available)
    if not version:
        return None, None
    if version in names:
        return version, None

    def key(v: str) -> tuple[int, ...]:
        return tuple(int(p) for p in re.findall(r"\d+", v))

    line = [v for v in names if key(v)[:2] == key(version)[:2]]
    if not line:
        return None, None
    best = max(line, key=key)
    return best, f"no expected trees for service-api {version}; using {best} of the same line"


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

    def call(self, method: str, path: str, body=None, raw: bytes | None = None, ctype: str | None = None):
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self._key}")
        if data is not None:
            req.add_header("Content-Type", ctype or "application/json")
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

    def attachment(self, binary_id) -> dict:
        """Size and sha256 of a stored attachment (GET /api/v1/data/<project>/<id>), read in chunks."""
        path = f"/api/v1/data/{urllib.parse.quote(self.project, safe='')}/{urllib.parse.quote(str(binary_id))}"
        req = urllib.request.Request(self.base + path)
        req.add_header("Authorization", f"Bearer {self._key}")
        digest, size = hashlib.sha256(), 0
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                while chunk := resp.read(65536):
                    digest.update(chunk)
                    size += len(chunk)
        except urllib.error.HTTPError as err:
            raise CheckError(f"GET attachment {binary_id}: {err.code}") from None
        return {"size": size, "sha256": digest.hexdigest()}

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

    def launches(self, name_start: str) -> list[dict]:
        """Launches whose name starts with name_start (always under PREFIX); the server filter is a substring."""
        if not name_start.startswith(PREFIX):
            raise CheckError(f"refusing to look up launches outside {PREFIX}*")
        found = self.pages("launch", {"filter.cnt.name": name_start, "page.sort": "id,ASC"})
        return [launch for launch in found if str(launch.get("name") or "").startswith(name_start)]

    def launches_named(self, name: str) -> list[dict]:
        return [launch for launch in self.launches(name) if launch.get("name") == name]

    def items(self, launch_id: int) -> list[dict]:
        return self.pages("item", {"filter.eq.launchId": launch_id, "isLatest": "false", "launchesLimit": 0})

    def logs(self, item_id: int) -> list[dict]:
        return self.pages("log", {"filter.eq.item": item_id})

    def read(self, name: str, timeout: float = TIMEOUT, files: bool = False) -> tuple[list[dict], bool, list, dict]:
        """Wait until the launch is finished and its items and logs stop changing.

        Returns (launches with this name, finished, items, logs by item id) for the last launch.
        With files, every log with an attachment gets "file": its name, content type, size and sha256.
        """
        named, _ = poll(lambda: self.launches_named(name), bool, min(timeout, 10.0))
        if not named:  # the reporter ran before the check: a launch that is not there is missing
            return [], False, [], {}
        named, finished = poll(lambda: self.launches_named(name),
                               lambda ls: bool(ls) and all(x.get("status") != "IN_PROGRESS" for x in ls), timeout)
        launch_id = named[-1]["id"]
        last: list = [None]

        def snapshot():
            items = self.items(launch_id)
            return items, {i["id"]: self.logs(i["id"]) for i in items}

        def stable(value) -> bool:
            items, logs = value
            sig = sorted((i["id"], i.get("status"), len(logs.get(i["id"], [])),
                          sum(1 for g in logs.get(i["id"], []) if g.get("binaryContent"))) for i in items)
            same, last[0] = sig == last[0], sig
            return same

        (items, logs), _ = poll(snapshot, stable, min(timeout, 20.0))
        if files:
            for log in (g for entries in logs.values() for g in entries if (g.get("binaryContent") or {}).get("id")):
                content = log["binaryContent"]
                log["file"] = {"name": content.get("fileName"), "contentType": content.get("contentType"),
                               **self.attachment(content["id"])}
        named = self.launches_named(name) or named  # statistics settle after the finish
        return named, finished, items, logs

    def delete(self, launches: list[dict]) -> dict:
        report = {"stopped": 0, "deleted": 0}
        for launch in launches:
            if not str(launch.get("name") or "").startswith(PREFIX):
                raise CheckError(f"refusing to delete {launch.get('name')!r}")
            if launch.get("status") == "IN_PROGRESS":
                end = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                status, _ = self.call("PUT", self.p(f"launch/{launch['id']}/stop"),
                                      {"endTime": end, "status": "STOPPED"})
                if status not in (200, 406):  # 406: it finished between the listing and the stop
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


def available_goldens(assets: Path = ASSETS) -> list[str]:
    return [p.stem for p in (assets / "golden").glob("*.json")]


def load_golden(version: str, assets: Path = ASSETS) -> dict:
    return json.loads((assets / "golden" / f"{version}.json").read_text(encoding="utf-8"))


def wants_files(scenario: dict) -> bool:
    return any(log.get("file") for item in walk(scenario["reference"]["items"]) for log in item.get("logs") or [])


def check_one(server: Server, scenario: dict, expected: dict | None, name: str, policy: dict,
              timeout: float) -> dict:
    """Read one scenario's launch and compare it; `policy` is the scenario's own (policy_for)."""
    if expected is None:
        return {"result": "no_expected", "launch": name,
                "note": "the expected trees of this server version have no entry for this scenario"}
    named, finished, items, logs = server.read(name, timeout, files=wants_files(scenario))
    if not named:
        rule = policy.get("launch.missing") or {}
        return {"result": "missing", "launch": name, "requirement": rule.get("requirement"),
                "level": rule.get("level", "MUST")}
    observed = observe_tree(scenario, named[-1], items, logs, launches=len(named))
    diffs = compare(expected, observed, policy)
    if not finished:
        rule = policy.get("launch.finished") or {}
        diffs.insert(0, {"path": "launch.finished", "expected": True, "observed": False,
                         "requirement": rule.get("requirement"), "level": rule.get("level", "MUST"),
                         "note": f"still IN_PROGRESS after {timeout:.0f} s"})
    out = {"result": "differ" if diffs else "match", "launch": name, "differences": diffs}
    info = reported(observed)
    if info:
        out["reported"] = info
    return out


def check(server: Server, spec: dict, scenarios: dict, golden: dict, run_id: str,
          selected: list[str], manifest: dict | None, timeout: float) -> dict:
    results: dict = {}
    for sid in selected:
        ok, reason = applicable(scenarios[sid], manifest)
        if not ok:
            results[sid] = {"result": "not_applicable", "reason": reason}
            continue
        name = launch_name(run_id, sid)
        try:
            results[sid] = check_one(server, scenarios[sid], (golden.get("scenarios") or {}).get(sid), name,
                                     policy_for(spec["policy"], scenarios[sid]), timeout)
        except (CheckError, urllib.error.URLError, OSError) as err:
            results[sid] = {"result": "error", "launch": name, "error": str(err)}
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
    try:
        args = ap.parse_args(argv)
    except SystemExit as err:  # argparse exits 2, which means "no expected trees" here
        return 0 if err.code == 0 else 3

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
    if not args.sweep and (not args.run or not re.fullmatch(r"[A-Za-z0-9]+", args.run)):
        print("error: give --run <id> (letters and digits)", file=sys.stderr)
        return 3
    unknown = [s for s in args.scenario if s not in scenarios]
    if unknown:
        print(f"error: unknown scenario(s): {', '.join(unknown)} (see --list)", file=sys.stderr)
        return 3
    try:
        server = Server()
        if args.sweep:
            print(json.dumps({"swept": server.delete(server.launches(PREFIX))}))
            return 0
        manifest = json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest else None
        version = server.service_api()
    except (CheckError, urllib.error.URLError, OSError, ValueError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 3
    if not version:
        print("error: /api/info gives no service-api version (wrong endpoint or no access?)", file=sys.stderr)
        return 3
    report: dict = {"service_api": version, "spec": spec["version"], "run": args.run,
                    "manifest": {k: manifest.get(k) for k in ("framework", "reporter", "spec")} if manifest else None,
                    "warnings": []}
    if manifest and manifest.get("spec") != spec["version"]:
        report["warnings"].append(f"the manifest names spec {manifest.get('spec')}, this checker has {spec['version']}")
    golden_version, warning = pick_golden(version, available_goldens())
    if warning:
        report["warnings"].append(warning)
    if golden_version is None:
        report["error"] = f"no expected trees for service-api {version} or its line"
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 2
    report["golden"] = golden_version
    results = check(server, spec, scenarios, load_golden(golden_version), args.run,
                    args.scenario or list(scenarios), manifest, args.timeout)
    report["scenarios"] = results
    report["requirements"] = summarise(results, scenarios, spec["policy"])
    code = exit_code(results, args.strict)
    if args.cleanup:
        try:
            report["cleanup"] = server.delete(server.launches(launch_name(args.run, "")))
        except (CheckError, urllib.error.URLError, OSError) as err:
            report["cleanup"] = {"error": str(err)}
            code = 3
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
