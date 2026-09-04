# Agent skills

[Agent Skills](https://agentskills.io/home) for working with ReportPortal.

A skill is a folder with a `SKILL.md` file that teaches an AI coding agent how
to perform a task. These skills sit on top of the
[ReportPortal MCP server](https://github.com/reportportal/reportportal-mcp-server):
the MCP server provides the tools, the skills provide the workflow, the domain
rules, and the guardrails for using them well.

**Status**: Draft.

## Available skills

| Skill | What it does |
|---|---|
| [`rp-tms-test-case-authoring`](skills/rp-tms-test-case-authoring) | Writes and updates manual test cases in the ReportPortal Test Case Library. Derives naming, language, priority, and tagging conventions from the project's own library rather than imposing its own. |
| [`rp-tms-test-planning`](skills/rp-tms-test-planning) | Creates milestones and test plans and populates plans with existing cases. Picks the scope by folder, tag, priority, and risk, sizes it to the execution budget, and confirms the selection before adding. |
| [`rp-tms-manual-execution`](skills/rp-tms-manual-execution) | Runs a manual cycle: creates a manual launch from a plan, records results with comments and attachments, tracks what is left, and reports the outcome. Records what the tester reports; never decides a result itself. |
| [`rp-tms-library-audit`](skills/rp-tms-library-audit) | Read-only audit of an existing Test Case Library: duplicates, folder structure, tag vocabulary, priorities, case quality, and which test plans use which cases. Produces a report; changes nothing. |

## Requirements

- ReportPortal **26.1+** with the Test Case Management API enabled.
- [ReportPortal MCP server](https://github.com/reportportal/reportportal-mcp-server)
  **2.x**, connected and authenticated in your agent.
- An agent that supports the Agent Skills format — Cursor, Claude Code, Codex,
  and others.

## Installation

Copy the skill folder into the directory your agent watches:

| Agent | Project-level | User-level |
|---|---|---|
| Cursor | `.cursor/skills/` | `~/.cursor/skills/` |
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| Codex | `.codex/skills/` | `~/.codex/skills/` |

```bash
git clone https://github.com/reportportal/agent-skills.git
cp -r agent-skills/skills/rp-tms-test-case-authoring .cursor/skills/
```

Each skill is self-contained, so copying its directory is all that is needed.

## Usage

Skills activate from the description in their `SKILL.md`, so you do not need to
name them. Just describe the task:

> Create test cases in ReportPortal for the acceptance criteria in this ticket,
> put them in the Checkout folder.

> Review the test cases in folder 42 and tell me which ones are duplicates.

## Design principles

These skills carry **mechanics** (how ReportPortal TMS behaves) and
**methodology** (how a good test case is built). They deliberately carry **no
domain knowledge** — your naming conventions, tag vocabulary, and priority
policy differ from everyone else's. Instead, a skill derives them from your
existing test library, or reads them from a `.reportportal/test-conventions.md`
file in your repository if you keep one.

## Contributing

Issues and pull requests are welcome. When proposing a new skill, keep
`SKILL.md` under 500 lines, move detailed material into `references/`, and keep
the skill directory self-contained.

Structure is checked on every pull request, and locally with:

```bash
python3 scripts/validate_skills.py
```

Behaviour is checked by hand against a throwaway ReportPortal project, using the
scenario checklists in [`evals/`](evals). Run the checklist for a skill after
changing its `SKILL.md`.
