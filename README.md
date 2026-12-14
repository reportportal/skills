# ReportPortal skills

[Agent Skills](https://agentskills.io/home) for working with
[ReportPortal](https://reportportal.io): building and auditing reporters
(test-framework agents, client libraries, CLIs), and managing test cases, test
plans and manual runs in ReportPortal TMS.

A skill is a folder with a `SKILL.md` file that teaches an AI coding agent how
to do a task. This repository is also a plugin marketplace for Claude Code and
a plugin for Codex: both are named `reportportal`.

**Status**: early. Skills marked *draft* are still being built.

## Available skills

### Reporters

| Skill | What it does |
|---|---|
| [`rp-reporter-audit`](skills/rp-reporter-audit) | Audits an existing reporter (an `agent-*`, a `client-*`, a CLI) against the ReportPortal reporter requirement catalog and writes a conformance report with a verdict and code evidence for every requirement. Read-only: changes no code, files nothing, needs no server. |
| [`rp-reporter-build`](skills/rp-reporter-build) | *Draft.* Guides building or extending a reporter so it follows the same catalog, and checks what a reporter stored against the showcase: reference scenarios with expected trees captured from real servers. The build workflow comes next. |

Both skills share one source of truth: the requirement catalog in
[`catalog/`](catalog). Each requirement has a stable ID (`RPI-<AREA>-NNN`), a
level (MUST / SHOULD / MAY), a class that says how settled it is
(`server-enforced`, `uniform-convention`, `proposed`), the reporter kinds it
applies to, how to check it, and evidence from the ReportPortal sources. See
[`catalog/SCHEMA.md`](catalog/SCHEMA.md).

What the server itself does (limits, error codes, what each version stores
or drops) lives in [`facts/`](facts): facts read in the service-api source at
each supported release and, where marked, observed on a running server with
[`scripts/probe_server.py`](scripts/probe_server.py). Requirements cite them
by ID (`RPF-...`).

The [`showcase/`](showcase) holds scenarios every reporter must reflect the
same way (a test passes, fails, is skipped, is retried, ...). Their expected
trees are captured on every supported release by a reference driver that
sends what the catalog prescribes; each reporter keeps the matching tests in
its own repository under `conformance/`.

### Test management (TMS)

These sit on top of the
[ReportPortal MCP server](https://github.com/reportportal/reportportal-mcp-server)
and need ReportPortal **26.1+** with the Test Case Management API enabled, and
the MCP server **2.x** connected in your agent.

| Skill | What it does |
|---|---|
| [`rp-tms-test-case-authoring`](skills/rp-tms-test-case-authoring) | Writes and updates manual test cases in the Test Case Library. Derives naming, language, priority and tagging conventions from the project's own library rather than imposing its own. |
| [`rp-tms-test-planning`](skills/rp-tms-test-planning) | Creates milestones and test plans and populates plans with existing cases. Picks the scope by folder, tag, priority and risk, sizes it to the execution budget, and confirms the selection before adding. |
| [`rp-tms-manual-execution`](skills/rp-tms-manual-execution) | Runs a manual cycle: creates a manual launch from a plan, records results with comments and attachments, tracks what is left, and reports the outcome. Records what the tester reports; never decides a result itself. |
| [`rp-tms-library-audit`](skills/rp-tms-library-audit) | Read-only audit of an existing Test Case Library: duplicates, folder structure, tag vocabulary, priorities, case quality, and which test plans use which cases. |

## Installation

### Claude Code

```text
/plugin marketplace add reportportal/skills
/plugin install reportportal@reportportal
```

### Codex

The repository root is a Codex plugin (`.codex-plugin/plugin.json`); add it
the way your Codex version installs plugins from a Git repository.

### Any other agent

Each skill is self-contained: copy its folder into the directory your agent
watches.

| Agent | Project-level | User-level |
|---|---|---|
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| Codex | `.codex/skills/` | `~/.codex/skills/` |
| Cursor | `.cursor/skills/` | `~/.cursor/skills/` |

```bash
git clone https://github.com/reportportal/skills.git reportportal-skills
cp -r reportportal-skills/skills/rp-reporter-audit .claude/skills/
```

`rp-reporter-audit` runs its report checker with Python 3; install
`jsonschema` (and `pyyaml` to work on the catalog) for full checks.

## Usage

Skills activate from the description in their `SKILL.md`, so you do not need
to name them. Describe the task:

> Audit agent-python-pytest against the ReportPortal reporter requirements.

> Create test cases in ReportPortal for the acceptance criteria in this
> ticket, put them in the Checkout folder.

## Contributing

Issues and pull requests are welcome. Read [AGENTS.md](AGENTS.md) first: it
covers the layout, the catalog rules and the checks.

In short:

- keep `SKILL.md` under 500 lines, put detail into `references/`, and keep
  each skill directory self-contained;
- change requirements in `catalog/requirements/*.yaml` only, then run
  `python3 scripts/render_catalog.py`: the copies in `skills/*/references/`
  are generated;
- run the checks before opening a pull request:

```bash
python3 scripts/validate_skills.py
python3 scripts/render_catalog.py --check
python3 -m unittest discover -s tests
```

Behaviour is checked by hand with the scenario lists in [`evals/`](evals).

## License

[Apache License 2.0](LICENSE).
