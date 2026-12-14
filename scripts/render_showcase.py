#!/usr/bin/env python3
"""Validate the showcase scenarios and render them into rp-reporter-build.

Usage: python3 scripts/render_showcase.py [--check]

Reads showcase/scenarios/*.yaml, showcase/compare.yaml, showcase/VERSION and
showcase/golden/*.json, checks them against the requirement catalog and the
server facts, and writes into skills/rp-reporter-build/:

  assets/showcase/scenarios.json     scenarios + comparison policy (read by scripts/check_showcase.py)
  assets/showcase/golden/<v>.json    expected trees per service-api version (copies)
  references/showcase.md             the scenario table for people and agents

--check fails when a generated file is out of date instead of writing it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("error: needs PyYAML (python3 -m pip install pyyaml)")

ROOT = Path(__file__).resolve().parent.parent
SHOWCASE = ROOT / "showcase"
SKILL = ROOT / "skills" / "rp-reporter-build"
ASSETS = SKILL / "assets" / "showcase"

# What a framework can provide; a scenario needs a subset (see showcase/SCHEMA.md).
NEEDS = {"retries", "parameters", "nested-steps", "hooks", "parallel", "timeouts", "attachments",
         "item-attributes"}
ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
ITEM_FIELDS = {"key", "name", "type", "wrapper", "status", "attempts", "logs", "children", "hasStats", "parameters",
               "length"}
LOG_FIELDS = {"level", "message", "file"}
STATUSES = {"PASSED", "FAILED", "SKIPPED", "INTERRUPTED", "STOPPED", "CANCELLED", "INFO", "WARN"}
TYPES = {"SUITE", "STORY", "TEST", "SCENARIO", "STEP", "BEFORE_CLASS", "BEFORE_GROUPS", "BEFORE_METHOD",
         "BEFORE_SUITE", "BEFORE_TEST", "AFTER_CLASS", "AFTER_GROUPS", "AFTER_METHOD", "AFTER_SUITE", "AFTER_TEST"}
LAUNCH_FIELDS = {"missing", "finished", "count", "status", "executions", "defects", "attributes"}
ITEM_COMPARED = {"missing", "visible", "attempts", "status", "issue", "type", "hasStats", "nameLength",
                 "parameters", "parameters.keys", "logs.error", "logs", "logs.file"}
COMPARED = {f"launch.{f}" for f in LAUNCH_FIELDS} | {f"item.{f}" for f in ITEM_COMPARED} \
    | {"either.failed", "either.logs.error"}
NAME_LIMIT = 1024  # RPF-LIMIT-002


def load_yaml_list(directory: Path) -> list[dict]:
    out = []
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        out += data if isinstance(data, list) else [data]
    return out


def catalog() -> dict[str, dict]:
    return {r["id"]: r for r in load_yaml_list(ROOT / "catalog" / "requirements")}


def facts() -> dict[str, dict]:
    return {f["id"]: f for f in load_yaml_list(ROOT / "facts" / "server")}


def resolve(field: str, rid, reqs: dict[str, dict], where: str, errors: list[str]) -> dict | None:
    """A compared field's rule: a requirement that a tree can verify, or null for information only."""
    if rid is None:  # informational: reported, never fails
        return {"requirement": None, "level": "INFO"}
    req = reqs.get(rid)
    if req is None or req.get("status") == "retired":
        errors.append(f"{where}: {field}: unknown or retired requirement {rid}")
        return None
    if "tree" not in (req.get("verify") or []):
        errors.append(f"{where}: {field}: {rid} is not verified by tree (its verify is {req.get('verify')}); "
                      "map the field to null")
        return None
    return {"requirement": rid, "level": req["level"]}


def scenario_compare(sid: str, src, keys: set[str], reqs: dict[str, dict], errors: list[str],
                     policy: dict | None = None) -> dict:
    """A scenario's own rules: launch.<field>, item.<field> (all its items) or items.<key>.<field>.

    A rule is a requirement, null, or {requirement: <id or null>, except: [<observed values>]}: for
    those observed values (PASSED, say) the rule of compare.yaml applies instead.
    """
    out = {}
    if not isinstance(src, dict):
        errors.append(f"{sid}: compare must be a mapping")
        return out
    for path, rid in sorted(src.items()):
        parts = str(path).split(".", 2)
        if path in COMPARED:
            pass
        elif len(parts) == 3 and parts[0] == "items" and parts[1] in keys and f"item.{parts[2]}" in COMPARED:
            pass
        else:
            errors.append(f"{sid}: compare: unknown field {path} (launch.<field>, item.<field> or "
                          "items.<key>.<field> of a compared item)")
            continue
        exceptions = None
        if isinstance(rid, dict):
            if set(rid) != {"requirement", "except"} or not isinstance(rid["except"], list) or not rid["except"]:
                errors.append(f"{sid}: compare: {path}: a mapping rule is {{requirement, except: [values]}}")
                continue
            rid, exceptions = rid["requirement"], rid["except"]
        rule = resolve(path, rid, reqs, f"{sid}: compare", errors)
        if rule and exceptions:
            general = path if path in COMPARED else f"item.{parts[2]}"
            rule["except"] = {"values": exceptions, **((policy or {}).get(general)
                                                       or {"requirement": None, "level": "INFO"})}
        if rule:
            out[path] = rule
    return out


def check_items(sid: str, items: list, errors: list[str], keys: set[str], depth: int = 0) -> None:
    for item in items:
        where = f"{sid}: item {item.get('key')!r}"
        extra = set(item) - ITEM_FIELDS
        if extra:
            errors.append(f"{where}: unknown field(s) {sorted(extra)}")
        for field in ("key", "name", "type"):
            if not item.get(field):
                errors.append(f"{where}: missing {field}")
        if item.get("type") and item["type"] not in TYPES:
            errors.append(f"{where}: unknown type {item['type']}")
        if "hasStats" in item and item["hasStats"] is not False:
            errors.append(f"{where}: hasStats is only given as false (a nested step)")
        params = item.get("parameters")
        if params is not None and (not isinstance(params, list) or not params or any(
                not isinstance(p, dict) or set(p) != {"key", "value"} or not str(p["key"]).strip()
                or p["value"] is None for p in params)):
            errors.append(f"{where}: parameters is a list of {{key, value}} with a key and a value (RPF-ID-002)")
        if "length" in item and (not isinstance(item["length"], int) or item["length"] <= NAME_LIMIT):
            errors.append(f"{where}: length is a number of characters above the item name limit {NAME_LIMIT}")
        if item.get("key") in keys:
            errors.append(f"{where}: duplicate key")
        keys.add(item.get("key"))
        if item.get("wrapper"):
            if item.get("status") or item.get("attempts"):
                errors.append(f"{where}: a wrapper has no status or attempts (the server computes them)")
        else:
            if bool(item.get("status")) == bool(item.get("attempts")):
                errors.append(f"{where}: give exactly one of status and attempts")
            for st in [item.get("status")] + list(item.get("attempts") or []):
                if st and st not in STATUSES:
                    errors.append(f"{where}: unknown status {st}")
            if item.get("attempts") and depth == 0:
                errors.append(f"{where}: attempts need a parent (RPI-RETRY-004)")
        for log in item.get("logs") or []:
            if not {"level", "message"} <= set(log) <= LOG_FIELDS:
                errors.append(f"{where}: a log has level and message, and may have file")
            file = log.get("file")
            if file is not None and (not isinstance(file, dict) or set(file) != {"name", "content"}
                                     or not all(isinstance(file[k], str) and file[k] for k in file)):
                errors.append(f"{where}: a log file has a name and a text content")
        check_items(sid, item.get("children") or [], errors, keys, depth + 1)


def checker_keyed(items: list) -> list[dict]:
    """The compared items of a reference, the same walk as check_showcase.keyed (wrappers skipped)."""
    out = []
    for item in items:
        if isinstance(item, dict):
            if not item.get("wrapper"):
                out.append(item)
            out += checker_keyed(item.get("children") or [])
    return out


def build(errors: list[str]) -> tuple[dict, dict[str, dict]]:
    reqs, known_facts = catalog(), facts()
    version = (SHOWCASE / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        errors.append(f"showcase/VERSION: not a version: {version!r}")
    policy_src = yaml.safe_load((SHOWCASE / "compare.yaml").read_text(encoding="utf-8")) or {}
    policy = {}
    for field, rid in sorted(policy_src.items()):
        if field not in COMPARED:
            errors.append(f"compare.yaml: unknown field {field}")
        rule = resolve(field, rid, reqs, "compare.yaml", errors)
        if rule:
            policy[field] = rule
    for field in sorted(COMPARED - set(policy_src)):
        errors.append(f"compare.yaml: no requirement for {field}")

    scenarios = []
    for path in sorted((SHOWCASE / "scenarios").glob("*.yaml")):
        s = yaml.safe_load(path.read_text(encoding="utf-8"))
        sid = s.get("id")
        if sid != path.stem or not ID.match(str(sid)):
            errors.append(f"{path.name}: id must be the file name in kebab-case")
        for field in ("title", "intent", "reference"):
            if not s.get(field):
                errors.append(f"{sid}: missing {field}")
        if not isinstance(s.get("covers"), list):  # [] for a scenario that judges no requirement yet
            errors.append(f"{sid}: covers is a list of requirements (may be empty)")
        extra = set(s) - {"id", "title", "needs", "intent", "reference", "covers", "facts", "compare"}
        if extra:
            errors.append(f"{sid}: unknown field(s) {sorted(extra)}")
        reference = s.get("reference") or {}
        if set(reference) - {"items", "launch", "either"}:
            errors.append(f"{sid}: reference has items and may have launch and either")
        launch = reference.get("launch")
        if launch is not None:
            attrs = (launch or {}).get("attributes") if isinstance(launch, dict) else None
            if set(launch or {}) != {"attributes"} or not isinstance(attrs, dict) or set(attrs) != {"count", "long"} \
                    or not all(isinstance(v, int) and v > 0 for v in attrs.values()):
                errors.append(f"{sid}: reference.launch is {{attributes: {{count: <n>, long: <characters>}}}}")
        items = reference.get("items") or []
        keys = {i.get("key") for i in checker_keyed(items)}
        either = reference.get("either")
        if either is not None and (not isinstance(either, list) or len(either) < 2 or set(either) - keys):
            errors.append(f"{sid}: reference.either lists two or more keys of compared items")
        own = scenario_compare(sid, s.get("compare") or {}, keys, reqs, errors, policy)
        checked = {r.get("requirement") for r in {**policy, **own}.values()}
        for need in s.get("needs") or []:
            if need not in NEEDS:
                errors.append(f"{sid}: unknown need {need!r} (known: {', '.join(sorted(NEEDS))})")
        for rid in s.get("covers") or []:
            req = reqs.get(rid)
            if req is None or req.get("status") == "retired":
                errors.append(f"{sid}: unknown or retired requirement {rid}")
            elif "tree" not in (req.get("verify") or []):
                errors.append(f"{sid}: {rid} is not verified by tree (its verify is {req.get('verify')})")
            elif rid not in checked:
                errors.append(f"{sid}: no compared field checks {rid} (see compare.yaml and the scenario's compare)")
        for fid in s.get("facts") or []:
            if fid not in known_facts:
                errors.append(f"{sid}: unknown fact {fid}")
        check_items(sid, items, errors, set())
        scenarios.append({**{k: s.get(k) for k in ("id", "title", "needs", "intent", "reference", "covers", "facts")},
                          "compare": own})
    spec = {"version": version, "policy": policy, "scenarios": scenarios}

    goldens: dict[str, dict] = {}
    ids = {s["id"] for s in scenarios}
    for path in sorted((SHOWCASE / "golden").glob("*.json")):
        g = json.loads(path.read_text(encoding="utf-8"))
        if g.get("service_api") != path.stem:
            errors.append(f"golden/{path.name}: service_api is {g.get('service_api')!r}")
        unknown = set(g.get("scenarios") or {}) - ids
        if unknown:
            errors.append(f"golden/{path.name}: scenarios not in showcase/scenarios: {sorted(unknown)}")
        goldens[path.name] = g
    return spec, goldens


def markdown(spec: dict, goldens: dict[str, dict]) -> str:
    lines = [
        "<!-- Generated by scripts/render_showcase.py from showcase/. Do not edit. -->",
        "",
        f"# Showcase scenarios (spec {spec['version']})",
        "",
        "Each scenario is a small test the reporter's framework runs, reported as its own launch named",
        "`skills-showcase-<run id>-<scenario id>`. The skill's check script (scripts/check_showcase) reads the launches back and",
        "compares them with the expected trees in assets/showcase/golden/ of the skill, which were captured from a real",
        "server for each service-api version: "
        + (", ".join(sorted(f"`{n[:-5]}`" for n in goldens)) or "none yet") + ".",
        "",
        "Write each test from its intent. Use the names and messages exactly as given: the check matches",
        "item names in NFC without regard to case, spaces, underscores and a leading `test`, and log",
        "messages by substring, so `TestRetryThenPass` and `test_retry_then_pass` both match `retry then pass`.",
        "Containers above the test (suite, file, class) are free, also when one has the test's name; only",
        "the test items are compared, with the logs of their nested steps. A hook is found by its",
        "BEFORE_*/AFTER_* type and status (a passing hook of another type is not the failed one), an",
        "instance of a parametrized test by its parameter values (else by its name followed by the value,",
        "else by its order), a cut long name by the test name followed by at least 64 of its `x` (a framework",
        "prefix before it and a marker of up to 16 letters or digits after it are fine).",
        "",
        "| Scenario | Needs | Intent | Covers |",
        "|---|---|---|---|",
    ]
    for s in spec["scenarios"]:
        intent = " ".join(str(s["intent"]).split()).replace("|", "\\|")
        needs = ", ".join(s.get("needs") or []) or "-"
        lines.append(f"| `{s['id']}` | {needs} | {intent} | {', '.join(s['covers']) or '- (informational)'} |")
    lines += [
        "",
        "## What is compared",
        "",
        "| Field | Requirement | Level |",
        "|---|---|---|",
    ]
    for field, rule in spec["policy"].items():
        lines.append(f"| `{field}` | {rule['requirement'] or '-'} | {rule['level']} |")
    own = [(s["id"], path, rule) for s in spec["scenarios"] for path, rule in (s.get("compare") or {}).items()]
    if own:
        lines += [
            "",
            "Where a scenario checks a field for another requirement, or only reports it because the catalog",
            "leaves the outcome open, its own rule wins (`items.<key>.<field>` for one item):",
            "",
            "| Scenario | Field | Requirement | Level |",
            "|---|---|---|---|",
        ]
        for sid, path, rule in own:
            level = rule["level"]
            if rule.get("except"):
                ex = rule["except"]
                level += f"; observed {', '.join(ex['values'])}: {ex['requirement'] or '-'} {ex['level']}"
            lines.append(f"| `{sid}` | `{path}` | {rule['requirement'] or '-'} | {level} |")
    lines += [
        "",
        "`INFO` differences are reported and never fail. A requirement counts as passed only through a",
        "compared field; the others a scenario covers need the audit's static or wire checks.",
        "",
        "Not compared: IDs, UUIDs, times, paths, codeRef/testCaseId/uniqueId values, the order of siblings,",
        "logs beyond the expected ones. Parameters, name lengths, attachments and launch attributes are",
        "compared only in the scenarios that ask for them. The values such a scenario reports for information",
        "(the stored name length, the stored file, the kept launch attributes) are in the scenario's `reported`",
        "entry of the check report, also when it matches.",
        "",
        "## The manifest of a reporter",
        "",
        "A reporter keeps its showcase tests next to its code, in `conformance/`, with a `showcase.json`:",
        "",
        "```json",
        "{",
        f'  "spec": "{spec["version"]}",',
        '  "framework": "go test",',
        '  "reporter": "gorp report test2json",',
        '  "provides": ["parameters", "timeouts"],',
        '  "skip": {"retry-then-pass": "go test has no retries"}',
        "}",
        "```",
        "",
        "`provides` lists what the framework can do, counting an API the reporter itself offers to the tests",
        "(a step or attach helper of an agent), from: " + ", ".join(f"`{n}`" for n in sorted(NEEDS)) + ".",
        "A scenario that needs something not provided, or is listed in `skip` with a reason, is reported",
        "`not_applicable`; every other scenario must have its launch. Pass the manifest with `--manifest`.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    check = "--check" in argv
    errors: list[str] = []
    spec, goldens = build(errors)
    if errors:
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        return 1
    outputs = {
        ASSETS / "scenarios.json": json.dumps(spec, indent=2, ensure_ascii=False) + "\n",
        SKILL / "references" / "showcase.md": markdown(spec, goldens),
    }
    for name, g in goldens.items():
        outputs[ASSETS / "golden" / name] = json.dumps(g, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    stale_goldens = [p for p in (ASSETS / "golden").glob("*.json") if p.name not in goldens] \
        if (ASSETS / "golden").exists() else []
    stale = [p for p, text in outputs.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    if check:
        for p in stale + stale_goldens:
            print(f"error: {p.relative_to(ROOT)} is out of date; run python3 scripts/render_showcase.py",
                  file=sys.stderr)
        return 1 if stale or stale_goldens else 0
    for p in stale:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(outputs[p], encoding="utf-8")
        print(f"wrote {p.relative_to(ROOT)}")
    for p in stale_goldens:
        p.unlink()
        print(f"removed {p.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
