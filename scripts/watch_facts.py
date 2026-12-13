#!/usr/bin/env python3
"""Report what changed upstream since the facts were last read, for a human to act on.

Usage:
  python3 scripts/watch_facts.py --report REPORT.md [--no-update]

Steps:
  1. For each watched repository (facts/watch.yaml), find releases newer than
     the last one seen.
  2. For each new service-api release, compare it with the reference tag it
     follows (facts/reference.yaml) and list the facts whose evidence files
     changed: those must be re-read before the new version is trusted.
  3. Write a markdown report and, unless --no-update, record the releases as
     seen in facts/watch.yaml.

It decides nothing: facts are never changed here. The weekly workflow
(.github/workflows/facts-watch.yml) opens a pull request with the report;
a maintainer re-reads the listed facts. Uses GITHUB_TOKEN when set. Needs
PyYAML.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("error: PyYAML is required (pip install pyyaml)")

ROOT = Path(__file__).resolve().parent.parent
FACTS = ROOT / "facts"
STATE = FACTS / "watch.yaml"
SEMVER = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$")  # product releases may have two parts (26.1)
EVIDENCE = re.compile(r"github\.com/reportportal/service-api/blob/[^/]+/([^#?]+)")


def api(path: str):
    req = urllib.request.Request(f"https://api.github.com/{path}",
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": "reportportal-skills-facts-watch"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def ver(tag: str) -> tuple[int, int, int] | None:
    m = SEMVER.match(str(tag))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def releases(repo: str) -> list[dict]:
    """Published, non-prerelease releases with a semantic version tag, newest first."""
    out = []
    for r in api(f"repos/{repo}/releases?per_page=50"):
        if r["draft"] or r["prerelease"] or ver(r["tag_name"]) is None:
            continue
        out.append({"tag": r["tag_name"], "date": r["published_at"][:10], "url": r["html_url"]})
    return sorted(out, key=lambda r: ver(r["tag"]), reverse=True)


def changed_files(base: str, head: str) -> list[str]:
    files, page = [], 1
    while True:
        data = api(f"repos/reportportal/service-api/compare/{base}...{head}?per_page=100&page={page}")
        batch = [f["filename"] for f in data.get("files") or []]
        files += batch
        if len(batch) < 100 or page >= 30:
            return files
        page += 1


def base_tag(tag: str, reference: list[str]) -> str:
    """The reference tag a new release follows: the newest one not above it."""
    below = [t for t in reference if ver(t) <= ver(tag)]
    return max(below or reference, key=ver)


def facts_by_file() -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for path in sorted((FACTS / "server").glob("*.yaml")):
        for f in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
            if f.get("status") == "retired":
                continue
            for e in f.get("evidence") or []:
                m = EVIDENCE.search(str(e.get("url", "")))
                if m:
                    index.setdefault(m.group(1), []).append(f["id"])
    return index


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--no-update", action="store_true", help="do not record new releases in facts/watch.yaml")
    args = ap.parse_args()

    state = yaml.safe_load(STATE.read_text(encoding="utf-8"))
    reference = [str(t) for t in yaml.safe_load((FACTS / "reference.yaml").read_text(encoding="utf-8"))["reference_tags"]]
    index = facts_by_file()
    lines = ["# Facts watch", "",
             "Releases published since the last run, and the facts each one may affect. "
             "Nothing here changes a fact: re-read the listed facts at the new tag, then update "
             "`read_at`, the range or the statement (see facts/SCHEMA.md).", ""]
    anything = False
    for repo, seen in state["repos"].items():
        new = [r for r in releases(repo) if seen is None or ver(r["tag"]) > ver(seen)]
        if not new:
            continue
        anything = True
        lines += [f"## {repo}", ""]
        for r in reversed(new):
            lines.append(f"- [{r['tag']}]({r['url']}) ({r['date']})")
        lines.append("")
        if repo == "reportportal/service-api":
            for r in reversed(new):
                if r["tag"] in reference:
                    lines += [f"service-api {r['tag']} is already a reference tag: the facts were read there.", ""]
                    continue
                base = base_tag(r["tag"], reference)
                files = changed_files(base, r["tag"])
                hit = sorted({fid for f in files for fid in index.get(f, [])})
                lines += [f"### service-api {r['tag']} against {base}", "",
                          f"{len(files)} files changed. "
                          + (f"Facts whose evidence changed: {', '.join(hit)}." if hit else
                             "No fact cites a changed file; still check the release notes."), ""]
                if r["tag"] not in reference and ver(r["tag"])[:2] != ver(base)[:2]:
                    lines += [f"{r['tag']} starts a new line: add it to facts/reference.yaml once a product "
                              "release ships it; `render_catalog.py --check` then lists every fact to re-read.", ""]
        if not args.no_update:
            state["repos"][repo] = new[0]["tag"]
    if not anything:
        lines.append("No new releases.")
    args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not args.no_update:
        STATE.write_text(yaml.safe_dump(state, sort_keys=False), encoding="utf-8")
    print(f"wrote {args.report}" + ("" if anything else " (no new releases)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
