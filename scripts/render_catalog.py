#!/usr/bin/env python3
"""Validate the requirement catalog and render it into the skills that use it.

Usage:
  python3 scripts/render_catalog.py          # validate, then write the rendered files
  python3 scripts/render_catalog.py --check  # validate, and fail if a rendered file is stale

The catalog in catalog/requirements/*.yaml is the source of truth. The rendered
markdown is committed into each consuming skill (skills are copied on install,
so they cannot reference files outside their own directory). Never edit the
rendered files by hand.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("error: PyYAML is required (pip install pyyaml)")

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog"
FACTS = ROOT / "facts"
TARGETS = [
    ROOT / "skills/rp-reporter-audit/references",
    ROOT / "skills/rp-reporter-build/references",
]

ID_RE = re.compile(r"^RPI-([A-Z]+)-(\d{3})$")
FACT_RE = re.compile(r"^RPF-([A-Z]+)-(\d{3})$")
FACT_STATUSES = {"unverified", "read-in-source", "verified-live", "retired"}
FACT_REQUIRED = ["id", "title", "statement", "server", "status", "evidence"]
SEMVER = r"\d+\.\d+\.\d+"
BOUND_RE = re.compile(rf"^(>=|>|<=|<)({SEMVER})$")
FACT_REF_RE = re.compile(r"RPF-[A-Z]+-\d{3}")
WARNINGS: list[str] = []


def ver(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def parse_range(text: str):
    """'all', '>=5.14.0', '<6.0.0', '>=5.14.0 <6.0.0' (also > and <=) -> list of (op, version) or None."""
    text = str(text).strip()
    if text == "all":
        return []
    parts = text.split()
    bounds = [BOUND_RE.match(p) for p in parts]
    if not parts or len(parts) > 2 or not all(bounds):
        return None
    bounds = [(m.group(1), ver(m.group(2))) for m in bounds]
    if len(bounds) == 2:
        (op1, v1), (op2, v2) = bounds
        if op1[0] != ">" or op2[0] != "<" or v1 > v2 or (v1 == v2 and (op1, op2) != (">=", "<=")):
            return None
    return bounds


def in_range(version: str, bounds) -> bool:
    v = ver(version)
    ops = {">=": v.__ge__, ">": v.__gt__, "<=": v.__le__, "<": v.__lt__}
    return all(ops[op](b) for op, b in bounds)


def probe_names() -> set[str]:
    path = ROOT / "scripts" / "probe_server.py"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    return set(re.findall(r"@probe\s*\ndef (\w+)\(", text))


def reference_tags() -> list[str]:
    path = FACTS / "reference.yaml"
    if not path.exists():
        return []
    return [str(t) for t in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("reference_tags") or []]


def newest_service_api() -> str | None:
    path = FACTS / "versions.yaml"
    if not path.exists():
        return None
    rels = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("releases") or []
    apis = [r["services"]["service-api"] for r in rels if (r.get("services") or {}).get("service-api")]
    return max(apis, key=ver) if apis else None
PINNED_URL = re.compile(r"/(blob|tree|releases/tag)/(\d+\.\d+\.\d+|[0-9a-f]{7,40})/?")
LEVELS = {"MUST", "SHOULD", "MAY"}
CLASSES = {"server-enforced", "uniform-convention", "proposed"}
APPLIES = {"client", "cli", "agent"}
VERIFY = {"static", "wire", "tree", "manual"}
CAPABILITIES = {
    None, "retries", "parameters", "nested-steps", "hooks", "parallel", "timeouts", "append", "rerun",
}
CONFIDENCE = {"confirmed", "read-in-source", "unverified"}
STATUSES = {"draft", "reviewed", "retired"}
REQUIRED = ["id", "title", "level", "class", "applies_to", "server", "verify",
            "statement", "rationale", "how_to_check", "status"]


def load_facts(areas: dict[str, str]) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    facts: list[dict] = []
    seen: set[str] = set()
    for path in sorted((FACTS / "server").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        if not isinstance(data, list):
            errors.append(f"facts/{path.name}: top level must be a list")
            continue
        for i, f in enumerate(data):
            if not isinstance(f, dict):
                errors.append(f"facts/{path.name}[{i}]: entry must be a mapping")
                continue
            where = f"facts/{path.name}[{i}] {f.get('id', '?')}"
            for k in FACT_REQUIRED:
                if f.get(k) in (None, "", []):
                    errors.append(f"{where}: missing '{k}'")
            m = FACT_RE.match(str(f.get("id", "")))
            if not m:
                errors.append(f"{where}: id must look like RPF-AREA-001")
            elif m.group(1) not in areas:
                errors.append(f"{where}: unknown area {m.group(1)}")
            elif path.stem.upper() != m.group(1):
                errors.append(f"{where}: belongs in facts/server/{m.group(1).lower()}.yaml")
            if f.get("id") in seen:
                errors.append(f"{where}: duplicate id")
            seen.add(f.get("id"))
            if f.get("status") not in FACT_STATUSES:
                errors.append(f"{where}: status must be one of {sorted(FACT_STATUSES)}")
            bounds = parse_range(f.get("server", ""))
            if bounds is None:
                errors.append(f"{where}: server must be 'all' or a range such as '>=5.14.0 <6.0.0' (lower bound first)")
                bounds = []
            read_at = [str(t) for t in f.get("read_at") or []]
            for tag in read_at:
                if not re.fullmatch(SEMVER, tag):
                    errors.append(f"{where}: read_at entries are service-api versions such as 6.0.0")
                elif not in_range(tag, bounds):
                    errors.append(f"{where}: read_at {tag} is outside server {f.get('server')}")
            if f.get("status") in ("read-in-source", "verified-live") and not f.get("read_at"):
                errors.append(f"{where}: {f.get('status')} needs read_at")
            if f.get("status") == "verified-live" and not f.get("verified_live"):
                errors.append(f"{where}: verified-live needs a verified_live entry")
            for v in f.get("verified_live") or []:
                if not isinstance(v, dict) or not all(v.get(k) for k in ("service_api", "date", "how")):
                    errors.append(f"{where}: verified_live entries need service_api, date and how")
                    continue
                if str(v["service_api"]) not in read_at:
                    errors.append(f"{where}: verified_live on {v['service_api']}, which is not in read_at")
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v["date"])):
                    errors.append(f"{where}: verified_live date must be YYYY-MM-DD")
                if v.get("api") not in (None, "v1", "v2", "both"):
                    errors.append(f"{where}: verified_live api must be v1, v2 or both")
                if v.get("probe") and v["probe"] not in probe_names():
                    errors.append(f"{where}: verified_live probe {v['probe']!r} is not in scripts/probe_server.py")
            if f.get("status") in ("read-in-source", "verified-live"):
                missing = [t for t in reference_tags() if in_range(t, bounds) and t not in read_at]
                if missing:
                    errors.append(f"{where}: server {f.get('server')} covers {', '.join(missing)}, which is not in "
                                  "read_at: read it there or narrow server")
            newest = newest_service_api()
            if (newest and f.get("status") in ("read-in-source", "verified-live") and in_range(newest, bounds)
                    and newest not in read_at):
                WARNINGS.append(f"{where}: not read at the newest service-api {newest}")
            for e in f.get("evidence") or []:
                if not isinstance(e, dict) or not e.get("ref"):
                    errors.append(f"{where}: every evidence entry needs a ref")
                elif "github.com" in str(e.get("url", "")) and not PINNED_URL.search(e["url"]):
                    errors.append(f"{where}: GitHub evidence must be pinned to a tag or commit: {e['url']}")
            facts.append(f)
    ids = {f.get("id") for f in facts}
    for f in facts:
        for key in ("title", "statement", "note"):
            for ref in FACT_REF_RE.findall(str(f.get(key) or "")):
                if ref not in ids:
                    errors.append(f"{f.get('id')}: {key} mentions {ref}, which does not exist")
    return facts, errors


def load() -> tuple[dict[str, str], list[dict], list[str]]:
    errors: list[str] = []
    areas = yaml.safe_load((CATALOG / "areas.yaml").read_text(encoding="utf-8"))
    if not re.fullmatch(r"\d+\.\d+\.\d+", (CATALOG / "VERSION").read_text(encoding="utf-8").strip()):
        errors.append("catalog/VERSION must hold a version such as 1.2.3")
    reqs: list[dict] = []
    seen: set[str] = set()
    for path in sorted((CATALOG / "requirements").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        if not isinstance(data, list):
            errors.append(f"{path.name}: top level must be a list")
            continue
        for i, r in enumerate(data):
            if not isinstance(r, dict):
                errors.append(f"{path.name}[{i}]: entry must be a mapping")
                continue
            where = f"{path.name}[{i}] {r.get('id', '?')}"
            for f in REQUIRED:
                if r.get(f) in (None, "", []):
                    errors.append(f"{where}: missing '{f}'")
            m = ID_RE.match(str(r.get("id", "")))
            if not m:
                errors.append(f"{where}: id must look like RPI-AREA-001")
            elif m.group(1) not in areas:
                errors.append(f"{where}: unknown area {m.group(1)}")
            elif path.stem.upper() != m.group(1):
                errors.append(f"{where}: belongs in {m.group(1).lower()}.yaml")
            if r.get("id") in seen:
                errors.append(f"{where}: duplicate id")
            seen.add(r.get("id"))
            if r.get("level") not in LEVELS:
                errors.append(f"{where}: level must be one of {sorted(LEVELS)}")
            if r.get("class") not in CLASSES:
                errors.append(f"{where}: class must be one of {sorted(CLASSES)}")
            if r.get("class") == "proposed":
                if r.get("level") == "MUST":
                    errors.append(f"{where}: a proposed requirement cannot be MUST yet")
                if r.get("target_level") not in LEVELS:
                    errors.append(f"{where}: proposed requirement needs target_level")
            if not set(r.get("applies_to") or []) <= APPLIES:
                errors.append(f"{where}: applies_to must be within {sorted(APPLIES)}")
            if not set(r.get("verify") or []) <= VERIFY:
                errors.append(f"{where}: verify must be within {sorted(VERIFY)}")
            if r.get("capability") not in CAPABILITIES:
                errors.append(f"{where}: unknown capability {r.get('capability')!r}")
            if r.get("status") not in STATUSES:
                errors.append(f"{where}: status must be one of {sorted(STATUSES)}")
            if r.get("level") == "MUST" and not r.get("evidence"):
                errors.append(f"{where}: a MUST needs at least one evidence entry")
            if r.get("class") != "proposed" and r.get("target_level") is not None:
                errors.append(f"{where}: target_level is only for proposed requirements")
            if not isinstance(r.get("server"), str):
                errors.append(f"{where}: server must be a string such as 'all' or '>=26.1'")
            for e in r.get("evidence") or []:
                if not isinstance(e, dict) or not e.get("ref"):
                    errors.append(f"{where}: every evidence entry needs a ref")
            for d in r.get("divergences") or []:
                if not isinstance(d, dict) or not d.get("repo") or not d.get("note"):
                    errors.append(f"{where}: every divergence needs a repo and a note")
                    continue
                if d.get("confidence") not in CONFIDENCE:
                    errors.append(f"{where}: divergence confidence must be one of {sorted(CONFIDENCE)}")
            if r.get("status") != "retired":
                reqs.append(r)
    facts, fact_errors = load_facts(areas)
    errors += fact_errors + check_requirement_facts(reqs, facts)
    LOADED_FACTS[:] = [f for f in facts if isinstance(f, dict) and f.get("status") != "retired"]
    return areas, reqs, errors


LOADED_FACTS: list[dict] = []


def check_requirement_facts(reqs: list[dict], facts: list[dict]) -> list[str]:
    errors = []
    live = {f["id"]: f for f in facts if isinstance(f, dict) and f.get("status") != "retired"}
    for r in reqs:
        cited = r.get("facts") or []
        for fid in cited:
            if fid not in live:
                errors.append(f"{r.get('id')}: cites {fid}, which is not a current fact")
        if (r.get("level") == "MUST" and r.get("class") == "server-enforced" and cited
                and all(live.get(fid, {}).get("status") == "unverified" for fid in cited)):
            errors.append(f"{r.get('id')}: a server-enforced MUST cannot rest on unverified facts only")
    return errors


def one_line(text: str) -> str:
    return " ".join(str(text).split())


HOW_TO_READ = [
    "- **Level** follows RFC 2119. **Class** says how settled it is: `server-enforced` (the server",
    "  rejects, drops or mis-stores data otherwise), `uniform-convention` (every maintained reporter",
    "  already does it), `proposed` (reporters differ today; the target level applies once signed off).",
    "- **Applies to** limits who is judged: a client library is never failed for agent behaviour.",
    "- **Verify**: `static` (read the code), `wire` (inspect the requests), `tree` (read the launch",
    "  back from the server), `manual`.",
]


def capabilities_section() -> list[str]:
    """The capability definitions from catalog/SCHEMA.md, up to the removal note."""
    text = (CATALOG / "SCHEMA.md").read_text(encoding="utf-8")
    body = text.split("## Capabilities", 1)[1]
    body = re.split(r"\n## |\nRemoved in", body, maxsplit=1)[0].strip()
    return ["## Capabilities", "", body, ""]


def level_text(r: dict) -> str:
    return r["level"] + (f" → {r['target_level']}" if r.get("target_level") else "")


def render(areas: dict[str, str], reqs: list[dict]) -> dict[str, str]:
    """Return {file name: content}: a compact index plus one full file per area."""
    by_area: dict[str, list[dict]] = {a: [] for a in areas}
    for r in reqs:
        by_area[ID_RE.match(r["id"]).group(1)].append(r)
    counts = {lvl: sum(r["level"] == lvl for r in reqs) for lvl in ("MUST", "SHOULD", "MAY")}
    version = (CATALOG / "VERSION").read_text(encoding="utf-8").strip()
    header = "<!-- Generated by scripts/render_catalog.py from catalog/requirements/*.yaml. Do not edit. -->"
    index = [
        header, "", "# ReportPortal reporter requirements: index", "",
        f"Catalog version: {version}", "",
        f"{len(reqs)} requirements: {counts['MUST']} MUST, {counts['SHOULD']} SHOULD, {counts['MAY']} MAY.",
        "The full text of each area (statement, rationale, how to check, evidence, known divergences)",
        "is in requirements-<area>.md, for example requirements-cfg.md. Read the area files one",
        "at a time.", "", *HOW_TO_READ, "", *capabilities_section(), "## Requirements", "",
        "| ID | Level | Class | Applies to | Capability | Server | Verify | Title |",
        "|---|---|---|---|---|---|---|---|",
    ]
    files: dict[str, str] = {}
    for area, items in by_area.items():
        if not items:
            continue
        index.append(f"| **{area}** | | | | | | | **{areas[area]}**: requirements-{area.lower()}.md |")
        body = [header, "", f"# {area}: {areas[area]}", "",
                "Part of the ReportPortal reporter requirements; the index is requirements.md."]
        for r in items:
            index.append(f"| {r['id']} | {level_text(r)} | {r['class']} | "
                         f"{', '.join(r['applies_to'])} | {r.get('capability') or ''} | {r['server']} | "
                         f"{', '.join(r['verify'])} | {one_line(r['title'])} |")
            meta = [f"**{r['level']}**" + (f" (target {r['target_level']})" if r.get("target_level") else ""),
                    r["class"], "applies to " + ", ".join(r["applies_to"])]
            if r.get("capability"):
                meta.append(f"capability `{r['capability']}`")
            meta += [f"server {r['server']}", "verify " + ", ".join(r["verify"])]
            body += ["", f"## {r['id']}", "", f"**{one_line(r['title'])}**", "", " · ".join(meta), "",
                     one_line(r["statement"]), "", f"*Why:* {one_line(r['rationale'])}", "",
                     f"*How to check:* {one_line(r['how_to_check'])}"]
            if r.get("note"):
                body += ["", f"*Note:* {one_line(r['note'])}"]
            if r.get("evidence"):
                refs = "; ".join(f"[{one_line(e['ref'])}]({e['url']})" if e.get("url") else one_line(e["ref"])
                                 for e in r["evidence"])
                body += ["", f"*Evidence:* {refs}"]
            if r.get("divergences"):
                body += ["", "*Known divergences:*", ""]
                body += [f"- `{d['repo']}` ({d['confidence']}): {one_line(d['note'])}" for d in r["divergences"]]
            if r.get("facts"):
                titles = {f["id"]: one_line(f["title"]) for f in LOADED_FACTS}
                body += ["", "*Server facts* (facts.md): " + "; ".join(f"{fid} {titles[fid]}" for fid in r["facts"])]
            if r.get("issue"):
                body += ["", f"*Issue:* {r['issue']}"]
        files[f"requirements-{area.lower()}.md"] = "\n".join(body) + "\n"
    files["requirements.md"] = "\n".join(index) + "\n"
    files["facts.md"] = render_facts(areas, header)
    return files


def render_facts(areas: dict[str, str], header: str) -> str:
    versions = yaml.safe_load((FACTS / "versions.yaml").read_text(encoding="utf-8"))
    cited: dict[str, list[str]] = {}
    out = [header.replace("catalog/requirements/*.yaml", "facts/"), "", "# ReportPortal server facts", "",
           "What the server does, independent of any reporter. Ranges are service-api versions; the table",
           "below maps them to product releases. `read-in-source` facts were read at the listed tags;",
           "`verified-live` facts were also observed on a running server of the listed version only.", "",
           "## Product releases and service-api versions", "",
           "| Product | Released | service-api |", "|---|---|---|"]
    lines: dict[str, list[str]] = {}
    for rel in versions["releases"]:
        line = ".".join(str(rel["product"]).split(".")[:2])
        lines.setdefault(line, []).append(f"{rel['product']} → {rel['services'].get('service-api', '?')}")
    for rel in versions["releases"]:
        line = ".".join(str(rel["product"]).split(".")[:2])
        if lines.get(line) is None:
            continue
        first, last = versions_span(versions["releases"], line)
        out.append(f"| {line} | {first} | {last} |")
        lines[line] = None
    by_area: dict[str, list[dict]] = {}
    for f in LOADED_FACTS:
        by_area.setdefault(FACT_RE.match(f["id"]).group(1), []).append(f)
    for area in areas:
        items = by_area.get(area)
        if not items:
            continue
        out += ["", f"## {area}: {areas[area]}"]
        for f in items:
            meta = [f"server {f['server']}", f["status"]]
            if f.get("read_at"):
                meta.append("read at " + ", ".join(str(t) for t in f["read_at"]))
            for v in f.get("verified_live") or []:
                meta.append(f"live on {v['service_api']} ({v['date']}" + (f", {v['api']}" if v.get("api") else "") + ")")
            out += ["", f"### {f['id']}: {one_line(f['title'])}", "", " · ".join(meta), "", one_line(f["statement"])]
            if f.get("note"):
                out += ["", f"*Note:* {one_line(f['note'])}"]
            refs = "; ".join(f"[{one_line(e['ref'])}]({e['url']})" if e.get("url") else one_line(e["ref"])
                             for e in f["evidence"])
            out += ["", f"*Evidence:* {refs}"]
    return "\n".join(out) + "\n"


def versions_span(releases: list[dict], line: str) -> tuple[str, str]:
    """First release date of a product line, and the service-api versions it shipped."""
    rows = [r for r in releases if ".".join(str(r["product"]).split(".")[:2]) == line]
    dates = sorted(str(r["date"]) for r in rows)
    apis = sorted({r["services"].get("service-api", "?") for r in rows}, key=lambda v: [int(x) for x in v.split(".")])
    span = apis[0] if len(apis) == 1 else f"{apis[0]} … {apis[-1]}"
    return dates[0], span


def main() -> int:
    check = "--check" in sys.argv[1:]
    areas, reqs, errors = load()
    if errors:
        print("\n".join(f"error: {e}" for e in errors))
        return 1
    files = render(areas, reqs)
    stale = []
    for target in TARGETS:
        existing = {p.name for p in target.glob("requirements*.md")} | {p.name for p in target.glob("facts.md")}
        for name in sorted(existing - set(files)):
            if check:
                stale.append(target.relative_to(ROOT) / name)
            else:
                (target / name).unlink()
        for name, text in files.items():
            path = target / name
            if check:
                if not path.exists() or path.read_text(encoding="utf-8") != text:
                    stale.append(path.relative_to(ROOT))
            else:
                target.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
    for w in WARNINGS:
        print(f"warning: {w}")
    if stale:
        print("\n".join(f"error: {s} is stale; run scripts/render_catalog.py" for s in stale))
        return 1
    print(f"catalog OK: {len(reqs)} requirements" + ("" if check else f", rendered into {len(TARGETS)} skills"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
