#!/usr/bin/env python3
"""Validate the Agent Skills in skills/ against the Agent Skills specification.

Usage: python3 scripts/validate_skills.py [skills_dir]

Exits non-zero when any error is found. Warnings never fail the build.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024
MAX_SKILL_LINES = 500
NAME_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
KNOWN_FIELDS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}
# Backticked or linked paths that point at a file bundled with the skill.
PATH_IN_BACKTICKS = re.compile(r"`([\w.\\/-]+\.(?:md|py|sh|json|yaml|yml|txt))`")
MARKDOWN_LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

REPO_ROOT = Path(__file__).resolve().parent.parent

errors: list[str] = []
warnings: list[str] = []


def display(where: Path) -> str:
    try:
        return str(where.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(where)


def error(where: Path, message: str) -> None:
    errors.append(f"{display(where)}: {message}")


def warn(where: Path, message: str) -> None:
    warnings.append(f"{display(where)}: {message}")


def parse_frontmatter(path: Path, text: str) -> dict[str, str] | None:
    """Read the YAML frontmatter block.

    Supports plain scalars, quoted scalars and block scalars (|, >, |-, >-),
    which covers the field shapes the specification allows for skills.
    """
    if not text.startswith("---\n"):
        error(path, "must start with a '---' frontmatter delimiter")
        return None
    end = text.find("\n---", 3)
    if end == -1:
        error(path, "frontmatter is not closed with '---'")
        return None

    fields: dict[str, str] = {}
    key: str | None = None
    block: list[str] | None = None

    for raw in text[4:end].splitlines():
        if block is not None and (raw.startswith((" ", "\t")) or not raw.strip()):
            block.append(raw.strip())
            continue
        if block is not None and key is not None:
            fields[key] = " ".join(part for part in block if part)
            block = None

        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if ":" not in raw:
            error(path, f"cannot parse frontmatter line: {raw!r}")
            continue

        key, _, value = raw.partition(":")
        key, value = key.strip(), value.strip()
        if value in {"|", ">", "|-", ">-", "|+", ">+"}:
            block = []
        else:
            fields[key] = value.strip("\"'")

    if block is not None and key is not None:
        fields[key] = " ".join(part for part in block if part)
    return fields


def check_frontmatter(skill_md: Path, skill_dir: Path, fields: dict[str, str]) -> None:
    name = fields.get("name", "")
    if not name:
        error(skill_md, "frontmatter is missing the required 'name' field")
    else:
        if not NAME_PATTERN.match(name):
            error(skill_md, f"name {name!r} must be lowercase kebab-case")
        if len(name) > MAX_NAME_LENGTH:
            error(skill_md, f"name is {len(name)} chars, limit is {MAX_NAME_LENGTH}")
        if name != skill_dir.name:
            error(skill_md, f"name {name!r} must match directory {skill_dir.name!r}")

    description = fields.get("description", "")
    if not description:
        error(skill_md, "frontmatter is missing the required 'description' field")
    else:
        if len(description) > MAX_DESCRIPTION_LENGTH:
            error(
                skill_md,
                f"description is {len(description)} chars, "
                f"limit is {MAX_DESCRIPTION_LENGTH}",
            )
        if re.search(r"<[a-zA-Z/]", description):
            error(skill_md, "description must not contain XML tags")
        if "use when" not in description.lower():
            warn(
                skill_md,
                "description has no 'Use when ...' trigger sentence, so the agent "
                "has little to match the user's request against",
            )

    for field in set(fields) - KNOWN_FIELDS:
        warn(skill_md, f"unknown frontmatter field {field!r}")


def check_references(doc: Path, skill_dir: Path, text: str, is_entrypoint: bool) -> None:
    candidates = set(PATH_IN_BACKTICKS.findall(text))
    candidates.update(
        link
        for link in MARKDOWN_LINK.findall(text)
        if not link.startswith(("http://", "https://", "#", "mailto:"))
    )

    for candidate in sorted(candidates):
        if "\\" in candidate:
            error(doc, f"{candidate!r} uses Windows-style path separators")
            continue
        if ".." in candidate.split("/"):
            error(doc, f"{candidate!r} escapes the skill directory")
            continue
        if candidate.startswith(("/", "~", ".")):
            # Absolute paths and dot-directories (.cursor/, .reportportal/) describe
            # locations in the user's environment, not files bundled with the skill.
            continue

        target = (doc.parent / candidate).resolve()
        if target.exists():
            if not is_entrypoint and target.suffix == ".md":
                warn(
                    doc,
                    f"links to {candidate!r}: keep file references one level deep "
                    "so the agent does not have to chase nested reads",
                )
            continue

        if (skill_dir / candidate).exists():
            error(
                doc,
                f"{candidate!r} resolves from the skill root, not from this file; "
                "use a path relative to this file",
            )
        elif "/" in candidate:
            error(doc, f"references missing file {candidate!r}")


def validate_skill(skill_dir: Path) -> None:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        error(skill_dir, "skill directory has no SKILL.md")
        return
    if not NAME_PATTERN.match(skill_dir.name):
        error(skill_dir, "directory name must be lowercase kebab-case")

    text = skill_md.read_text(encoding="utf-8")
    fields = parse_frontmatter(skill_md, text)
    if fields is not None:
        check_frontmatter(skill_md, skill_dir, fields)

    line_count = len(text.splitlines())
    if line_count > MAX_SKILL_LINES:
        error(skill_md, f"is {line_count} lines, limit is {MAX_SKILL_LINES}")

    check_references(skill_md, skill_dir, text, is_entrypoint=True)
    for doc in sorted(skill_dir.rglob("*.md")):
        if doc != skill_md:
            check_references(
                doc, skill_dir, doc.read_text(encoding="utf-8"), is_entrypoint=False
            )


def main() -> int:
    root = REPO_ROOT
    skills_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "skills"
    if not skills_dir.is_dir():
        print(f"error: {skills_dir} does not exist")
        return 1

    skill_dirs = sorted(p for p in skills_dir.iterdir() if p.is_dir())
    if not skill_dirs:
        print(f"error: no skills found in {skills_dir}")
        return 1

    readme = root / "README.md"
    readme_text = readme.read_text(encoding="utf-8") if readme.is_file() else ""

    for skill_dir in skill_dirs:
        validate_skill(skill_dir)
        if readme_text and skill_dir.name not in readme_text:
            warn(readme, f"does not list the {skill_dir.name!r} skill")

    for message in warnings:
        print(f"warning: {message}")
    for message in errors:
        print(f"error: {message}")

    print(
        f"\nChecked {len(skill_dirs)} skill(s): "
        f"{len(errors)} error(s), {len(warnings)} warning(s)."
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
