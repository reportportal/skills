#!/usr/bin/env python3
"""Check a conformance report and render its markdown.

Usage:
  python3 check_report.py --skeleton > REPORT.json
  python3 check_report.py REPORT.json --repo CHECKOUT [--render REPORT.md]

--skeleton prints a report with one result per catalog requirement (level and
class filled in, verdict "unknown") to start from.

Checks:
  - the JSON matches assets/report.schema.json (needs the jsonschema package);
  - the report uses the catalog version of the installed skill, and no skeleton placeholder is left;
  - every catalog requirement has exactly one result, with the catalog's level and class;
  - every code/doc evidence location exists inside CHECKOUT, and its quote appears in the
    cited lines (whitespace-insensitive); code evidence has both; quotes are at most five lines;
  - `inherited` is used only by an agent or CLI, on a requirement that applies to clients, with evidence;
  - fail/partial results have a consequence, not_applicable results a note, and
    `verified` confidence appears only with a dynamic method;
  - summary.counts and summary.must_score match the results.
Warns (without failing) when CHECKOUT is a git checkout whose HEAD is not subject.commit, or
whose cited files have uncommitted changes: the quotes were then checked against other lines than
the audited commit's. Commit before auditing your own working copy, and edit nothing tracked
until this check has run.
With --render, writes the markdown report from the JSON, only when there is no error.
Exits non-zero on any error, never on a warning. Needs Python 3.9+ and the jsonschema package.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
INDEX = SKILL / "references" / "requirements.md"
SCHEMA = SKILL / "assets" / "report.schema.json"
ROW = re.compile(r"^\| (RPI-[A-Z]+-\d{3}) \| (MUST|SHOULD|MAY)[^|]*\| ([a-z-]+) \| ([^|]+) \|")
LOC = re.compile(r"^(?P<path>[^\s:]+):(?P<a>\d+)(?:-(?P<b>\d+))?$")
VERDICTS = ["pass", "partial", "fail", "unknown", "not_applicable", "inherited"]
LEVELS = ["MUST", "SHOULD", "MAY"]
READ_ONLY = ("This audit read code{probe} and wrote this report. It changed nothing in the audited "
             "repository, filed no issue or pull request, and sent nothing to a ReportPortal server.")


PLACEHOLDERS = {("subject", "repo"): "owner/name", ("subject", "commit"): "0000000",
                ("environment", "date"): "YYYY-MM-DD"}


def catalog_version() -> str:
    """The catalog version stamped into the rendered index."""
    m = re.search(r"^Catalog version: (\S+)$", INDEX.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""


def catalog() -> dict[str, tuple[str, str, set[str]]]:
    """{id: (level, class, applies_to)} from the rendered index."""
    reqs = {}
    for line in INDEX.read_text(encoding="utf-8").splitlines():
        m = ROW.match(line)
        if m:
            reqs[m.group(1)] = (m.group(2), m.group(3), {a.strip() for a in m.group(4).split(",")})
    return reqs


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def score(results: list[dict]) -> tuple[dict, str]:
    counts: dict[str, Counter] = {lvl: Counter() for lvl in LEVELS}
    for r in results:
        if r.get("level") in counts:
            counts[r["level"]][r.get("verdict")] += 1
    must = counts["MUST"]
    applicable = must["pass"] + must["partial"] + must["fail"] + must["unknown"]
    return ({lvl: dict(c) for lvl, c in counts.items() if c}, f"{must['pass']}/{applicable}")


def skeleton() -> dict:
    return {
        "subject": {"repo": "owner/name", "commit": "0000000", "commit_published": True, "version": "",
                    "kind": ["agent"], "language": "", "framework": "", "built_on": "",
                    "capabilities": [], "entry_points": []},
        "environment": {"catalog_version": catalog_version(), "method": "static", "auditor": "",
                        "date": "YYYY-MM-DD"},
        "results": [{"req_id": rid, "level": lvl, "class": klass, "verdict": "unknown", "confidence": "claimed",
                     "evidence": [], "note": ""} for rid, (lvl, klass, _) in catalog().items()],
        "catalog_feedback": [],
        "summary": {"counts": {}, "must_score": "0/0", "headline": ""},
    }


def check(report: dict, repo: Path) -> list[str]:
    errors: list[str] = []
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return ["jsonschema is not installed (python3 -m pip install jsonschema); the report was not checked"]
    validator = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    errors += [f"schema: {'/'.join(map(str, e.path))}: {e.message}" for e in validator.iter_errors(report)]
    if errors:
        return errors  # the checks below assume the shape the schema describes

    for (part, key), placeholder in PLACEHOLDERS.items():
        if report[part].get(key) == placeholder:
            errors.append(f"{part}.{key} is still the skeleton placeholder {placeholder!r}")
    expected = catalog_version()
    if report["environment"]["catalog_version"] != expected:
        errors.append(f"environment.catalog_version is {report['environment']['catalog_version']}, but the installed "
                      f"catalog is {expected}: re-run the audit, or check it with the skill version it used")
    kinds = set(report["subject"].get("kind", []))
    root = repo.resolve()
    dynamic = "dynamic" in report["environment"]["method"]
    reqs = catalog()
    seen: Counter = Counter()
    for r in report.get("results", []):
        rid = r.get("req_id")
        seen[rid] += 1
        if rid not in reqs:
            errors.append(f"{rid}: not in the catalog index")
            continue
        level, klass, applies = reqs[rid]
        verdict = r.get("verdict")
        if r.get("level") != level:
            errors.append(f"{rid}: level {r.get('level')} but the catalog says {level}")
        if r.get("class") != klass:
            errors.append(f"{rid}: class {r.get('class')} but the catalog says {klass}")
        if verdict == "inherited" and not (kinds & {"agent", "cli"} and "client" in applies):
            errors.append(f"{rid}: inherited is only for an agent or CLI on a requirement that applies to clients")
        if verdict in ("pass", "fail", "partial", "inherited") and not r.get("evidence"):
            errors.append(f"{rid}: {verdict} without evidence")
        if verdict in ("fail", "partial") and not r.get("consequence"):
            errors.append(f"{rid}: {verdict} without a consequence")
        if verdict == "not_applicable" and not r.get("note"):
            errors.append(f"{rid}: not_applicable without a note giving the reason")
        if r.get("confidence") == "verified" and not dynamic:
            errors.append(f"{rid}: confidence verified, but the method has no dynamic run")
        for e in r.get("evidence", []):
            quote = e.get("quote") or ""
            if len(quote.splitlines()) > 5:
                errors.append(f"{rid}: quote longer than five lines")
            if e.get("kind") == "code" and not (e.get("location") and quote):
                errors.append(f"{rid}: code evidence needs a location and a quote")
                continue
            if e.get("kind") not in ("code", "doc") or not e.get("location"):
                continue
            m = LOC.match(e["location"])
            if not m:
                if e["kind"] == "code":
                    errors.append(f"{rid}: code location {e['location']!r} is not path:line[-line]")
                continue
            path = (root / m.group("path")).resolve()
            if not path.is_relative_to(root):
                errors.append(f"{rid}: {m.group('path')} is outside the checkout")
                continue
            if not path.is_file():
                errors.append(f"{rid}: {m.group('path')} does not exist in the checkout")
                continue
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            a, b = int(m.group("a")), int(m.group("b") or m.group("a"))
            if not 1 <= a <= b <= len(lines):
                errors.append(f"{rid}: {e['location']} is outside the file ({len(lines)} lines)")
                continue
            if quote and norm(quote) not in norm(" ".join(lines[a - 1:b])):
                errors.append(f"{rid}: quote not found at {e['location']}")
    errors += [f"{rid}: {n} results, expected one" for rid, n in seen.items() if n > 1]
    errors += [f"{rid}: no result" for rid in sorted(set(reqs) - set(seen))]

    counts, must_score = score(report.get("results", []))
    summary = report.get("summary", {})
    if summary.get("counts") != counts:
        errors.append(f"summary.counts should be {json.dumps(counts, sort_keys=True)}")
    if summary.get("must_score") != must_score:
        errors.append(f"summary.must_score should be {must_score}")
    return errors


def git(repo: Path, *args: str) -> str | None:
    # Read-only and literal: no index rewrite (--no-optional-locks), no fsmonitor hook, paths taken as
    # written, and no GIT_DIR / GIT_WORK_TREE from the caller pointing git at another repository.
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    cmd = ["git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false", "-C", str(repo), *args]
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    return run.stdout.rstrip("\n") if run.returncode == 0 else None


def commit_warnings(report: dict, repo: Path) -> list[str]:
    """Does the checkout show the audited commit? Only for a checkout whose root is REPO; never an error."""
    root = repo.resolve()
    top = git(root, "rev-parse", "--show-toplevel")
    if not top or Path(top).resolve() != root:
        return ["--repo is not the root of a git checkout: the audited commit was not compared with it"]
    out = []
    head, commit = git(root, "rev-parse", "HEAD") or "", str(report.get("subject", {}).get("commit") or "")
    if commit and not head.startswith(commit.lower()):
        out.append(f"the checkout is at {head[:12] or 'no commit'}, the report audits {commit}: "
                   f"the quotes were checked against other lines than the audited commit's")
    cited = sorted({m.group("path") for r in report.get("results", []) for e in r.get("evidence", [])
                    if e.get("kind") in ("code", "doc") and (m := LOC.match(e.get("location") or ""))})
    dirty = git(root, "status", "--porcelain", "--", *cited) if cited else ""
    if dirty is None:
        out.append("git status failed: whether the cited files have uncommitted changes is unknown")
    elif dirty:
        out.append("cited files have uncommitted changes: " + ", ".join(line[3:] for line in dirty.splitlines()))
    return out


def cell(text: str) -> str:
    return norm(text).replace("|", "\\|")


def evidence_text(e: dict) -> str:
    head = f"`{e['location']}`" if e.get("location") else e["kind"]
    role = f" ({e['role']})" if e.get("role") else ""
    body = f" “{norm(e['quote'])}”" if e.get("quote") else ""
    detail = f" — {norm(e['detail'])}" if e.get("detail") else ""
    return head + role + body + detail


def render(report: dict) -> str:
    s, env, res = report["subject"], report["environment"], report["results"]
    counts, must_score = score(res)
    probe = " and ran offline probes" if "probe" in env["method"] else ""
    out = [f"# Conformance report: {s['repo']}", "", READ_ONLY.format(probe=probe), "", "| | |", "|---|---|",
           f"| Commit | `{s['commit']}`" + (" (local, unpublished)" if s.get("commit_published") is False else "")
           + (f" ({s['version']})" if s.get("version") else "") + " |",
           f"| Kind | {', '.join(s['kind'])} · {s['language']}" + (f" · {s['framework']}" if s.get("framework") else "") + " |"]
    if s.get("built_on"):
        out.append(f"| Built on | {s['built_on']} |")
    if s.get("entry_points"):
        out.append(f"| Entry points | {cell(', '.join(s['entry_points']))} |")
    out += [f"| Capabilities | {', '.join(s.get('capabilities', [])) or 'none declared'} |",
            f"| Catalog | `{env['catalog_version']}` |",
            f"| Method | {env['method']} (verdicts are claims unless marked verified) |",
            f"| Date | {env['date']} |", "", "## Summary", ""]
    if report["summary"].get("headline"):
        out += [report["summary"]["headline"], ""]
    out += ["| Level | " + " | ".join(VERDICTS) + " |", "|---" * (len(VERDICTS) + 1) + "|"]
    out += [f"| {lvl} | " + " | ".join(str(counts.get(lvl, {}).get(v, "")) for v in VERDICTS) + " |"
            for lvl in LEVELS if lvl in counts]
    out += ["", f"MUST score: {must_score} (pass / pass + partial + fail + unknown).", ""]

    def section(title: str, pick) -> None:
        items = [r for r in res if pick(r)]
        out.extend([f"### {title}", ""])
        if not items:
            out.extend(["None.", ""])
            return
        for i, r in enumerate(items, 1):
            gap = next((e for e in r["evidence"] if e.get("role") == "gap"), r["evidence"][0] if r["evidence"] else None)
            where = f" Evidence: `{gap['location']}`." if gap and gap.get("location") else ""
            note = f" {norm(r['note'])}" if r.get("note") else ""
            out.append(f"{i}. **{r['req_id']}**: {norm(r.get('consequence', ''))}{note}{where}")
        out.append("")

    settled = lambda r: r.get("class") != "proposed"  # noqa: E731
    section("MUST failures", lambda r: r["level"] == "MUST" and r["verdict"] == "fail")
    section("MUST met only in part", lambda r: r["level"] == "MUST" and r["verdict"] == "partial")
    section("SHOULD gaps on settled requirements",
            lambda r: r["level"] == "SHOULD" and settled(r) and r["verdict"] in ("fail", "partial"))
    section("Differences on proposed requirements (not violations yet)",
            lambda r: r.get("class") == "proposed" and r["verdict"] in ("fail", "partial"))
    out += ["### Catalog feedback", ""]
    out += [f"- **{f['req_id']}**: {norm(f['feedback'])}" + (f" Suggestion: {norm(f['suggestion'])}" if f.get("suggestion") else "")
            for f in report.get("catalog_feedback", [])] or ["None."]
    out += ["", "## Details"]
    for r in sorted(res, key=lambda r: r["req_id"]):
        out += ["", f"### {r['req_id']}: {r['verdict']} ({r['level']}, {r.get('class', '')})", ""]
        if r.get("consequence"):
            out += [f"**Consequence:** {norm(r['consequence'])}", ""]
        if r.get("note"):
            out += [f"**Note:** {norm(r['note'])}", ""]
        if r.get("recorded"):
            out += ["**Recorded:** " + "; ".join(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in r["recorded"].items()), ""]
        out += [f"- {evidence_text(e)}" for e in r["evidence"]] or ["- no evidence"]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", type=Path, nargs="?")
    ap.add_argument("--skeleton", action="store_true", help="print a report skeleton with every requirement")
    ap.add_argument("--repo", type=Path, help="checkout of the audited repository at the audited commit (required)")
    ap.add_argument("--render", type=Path, help="write the markdown report here")
    args = ap.parse_args()
    if args.skeleton:
        json.dump(skeleton(), sys.stdout, indent=2)
        print()
        return 0
    if not args.report:
        ap.error("REPORT.json is required unless --skeleton is given")
    if not args.repo or not args.repo.is_dir():
        ap.error("--repo must name the checkout of the audited repository at the audited commit")
    report = json.loads(args.report.read_text(encoding="utf-8"))
    errors = check(report, args.repo)
    warnings = commit_warnings(report, args.repo)
    for e in errors:
        print(f"error: {e}")
    for w in warnings:
        print(f"warning: {w}")
    if args.render and not errors:
        args.render.write_text(render(report), encoding="utf-8")
        print(f"wrote {args.render}")
    print(f"{len(report.get('results', []))} results, {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
