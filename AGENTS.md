# Agent guide: ReportPortal skills

Canonical guide for people and AI agents changing this repository.
`CLAUDE.md` is a symlink to this file.

## Layout

| Path | Role |
|---|---|
| `skills/<name>/` | One skill: `SKILL.md`, plus optional `references/`, `assets/`, `scripts/`. Installed by copying the folder, so a skill must not reference files outside it. |
| `catalog/requirements/*.yaml` | The reporter requirement catalog, one file per area. Source of truth for `rp-reporter-build` and `rp-reporter-audit`. |
| `catalog/SCHEMA.md`, `catalog/areas.yaml` | Fields and rules of the catalog; the list of areas. |
| `scripts/render_catalog.py` | Validates the catalog and renders it into `skills/rp-reporter-*/references/requirements*.md`. |
| `scripts/validate_skills.py` | Checks every skill against the Agent Skills format. |
| `evals/` | Scenario lists per skill, run by hand after a change. |
| `.claude-plugin/` | Claude Code marketplace and plugin manifests (`reportportal`). |
| `.codex-plugin/` | Codex plugin manifest. |

## Naming

- Skills are prefixed `rp-` and named by area: `rp-reporter-*` (agents,
  clients, CLIs that send results), `rp-tms-*` (test management).
- "Reporter", not "integration": in ReportPortal, integrations are Jira,
  Slack and other server plugins.

## The requirement catalog

- Edit only `catalog/requirements/*.yaml`. Never edit the rendered
  `requirements*.md` files; run `python3 scripts/render_catalog.py` and commit
  both.
- IDs (`RPI-<AREA>-NNN`) are stable: never renumber or reuse one. To drop a
  requirement, set `status: retired`.
- A `MUST` needs evidence from ReportPortal sources (server code, model,
  documentation) pinned to a commit or release.
- A `proposed` requirement records a convention the reporters do not share
  yet. It cannot be `MUST` and carries the `target_level` it will get once the
  maintainers of each language agree.
- Known differences between reporters go into `divergences`, with a
  confidence: `confirmed`, `read-in-source` or `unverified`.

## Rules for skills

- `SKILL.md` under 500 lines; detail goes into `references/`.
- The `description` says what the skill does and when to use it: agents pick
  skills from it.
- Skills that read code or servers are read-only unless the user asks for a
  change, and never publish anything (issues, pull requests, messages) on
  their own: they draft the text and leave publishing to the user.
- No secrets, internal URLs or personal data in examples; use
  `https://rp.example.com` and placeholders.

## Checks

```bash
python3 -m pip install pyyaml jsonschema
python3 scripts/validate_skills.py
python3 scripts/render_catalog.py --check
python3 -m unittest discover -s tests
```

All three run in CI on every pull request. After changing a skill, run its
scenarios in `evals/` and add a line to the results table there.
