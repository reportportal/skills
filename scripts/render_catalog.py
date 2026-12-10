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
TARGETS = [
    ROOT / "skills/rp-reporter-audit/references",
    ROOT / "skills/rp-reporter-build/references",
]

ID_RE = re.compile(r"^RPI-([A-Z]+)-(\d{3})$")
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
    return areas, reqs, errors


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
            if r.get("issue"):
                body += ["", f"*Issue:* {r['issue']}"]
        files[f"requirements-{area.lower()}.md"] = "\n".join(body) + "\n"
    files["requirements.md"] = "\n".join(index) + "\n"
    return files


def main() -> int:
    check = "--check" in sys.argv[1:]
    areas, reqs, errors = load()
    if errors:
        print("\n".join(f"error: {e}" for e in errors))
        return 1
    files = render(areas, reqs)
    stale = []
    for target in TARGETS:
        existing = {p.name for p in target.glob("requirements*.md")}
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
    if stale:
        print("\n".join(f"error: {s} is stale; run scripts/render_catalog.py" for s in stale))
        return 1
    print(f"catalog OK: {len(reqs)} requirements" + ("" if check else f", rendered into {len(TARGETS)} skills"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
