# ReportPortal skills

These skills teach AI coding agents (Claude Code, Codex, Cursor and others
that read [Agent Skills](https://agentskills.io/home)) how to work with
[ReportPortal](https://reportportal.io). There are two sets, and a pricing
advisor:

- **Test management.** Write test cases, plan a regression and record a
  manual run in your ReportPortal project. A fourth skill reviews the test
  case library without changing it.
- **Reporters.** Audit an existing agent or client library, or build a new
  one.
- **Pricing.** Choose a ReportPortal plan and get a list-price estimate.

They are early. The audit was calibrated on our own reporters; the TMS
skills and the build skill have had less mileage.

## What you can ask

You don't need to name a skill. Describe the task and the agent picks the
skill from its description.

### Test cases, plans and manual runs

> Write test cases for the acceptance criteria below (pasted from PAY-412) and
> put them in the Checkout folder.

> Plan the 4.2 regression: high-priority cases from Payments and Checkout,
> about two days of manual testing.

> Start a manual run from the 4.2 regression plan. I'll tell you the results
> as I go.

> Go through our test case library. Where are the duplicates, and which tags
> are used once or spelled three different ways?

The agent follows the naming, language and tagging your library already uses.
It shows you the drafted cases or the plan selection before writing them,
asks before any deletion or bulk change, and never decides a test result for
you.

You need ReportPortal **26.1 or newer** with Test Case Management enabled, and
the [ReportPortal MCP server](https://github.com/reportportal/reportportal-mcp-server)
**2.x** connected to your agent (its README explains the setup).

### Reporters

> Audit agent-python-pytest against the ReportPortal reporter requirements.

> Check that our agent reports retries the way ReportPortal expects.

> We're writing a ReportPortal agent for our in-house test runner. Look at
> how it reports results and plan the agent.

The audit reads code and changes nothing; it needs no ReportPortal server.
For every requirement it gives a verdict with a file and line as evidence.
The build skill works from the same requirements: it studies the framework,
shows you a plan before writing code, and finishes by checking what your
reporter stored on a sandbox project against results recorded from real
servers.

### Pricing

> We're a bank in Germany with about 3 million test results a month and no ops
> team. Which ReportPortal plan do we need, and what does it cost?

> Does the ReportPortal.io plan include SSO?

The advisor asks a few questions, names a plan with its services and add-ons,
and computes a list-price estimate with a bundled script. It is an estimate,
not a quote: discounts and contract terms are for sales.

## What the agent can touch

The TMS skills act through the MCP server with the permissions of your API
key. Deleting a test case can't be undone, and the planning skill can add
cases to a plan but not take them out again. Try them on a sandbox project
first.

The reporter skills don't need write access anywhere, except the showcase
check: it reads launches on a sandbox project and deletes only the launches
it is meant to check (named `skills-showcase-*`), and only when you pass
`--sandbox`.

## The skills

| Skill | For |
|---|---|
| [`rp-tms-test-case-authoring`](skills/rp-tms-test-case-authoring) | Writing and updating manual test cases from tickets, specs or acceptance criteria. |
| [`rp-tms-test-planning`](skills/rp-tms-test-planning) | Milestones and test plans: choosing the scope by folder, tag, priority and risk, and sizing it to the time you have. |
| [`rp-tms-manual-execution`](skills/rp-tms-manual-execution) | Running a manual cycle: results, comments, attachments, what is left. |
| [`rp-tms-library-audit`](skills/rp-tms-library-audit) | A read-only review of the test case library. |
| [`rp-reporter-audit`](skills/rp-reporter-audit) | Checking an existing agent, client or CLI against the reporter requirements. Read-only, needs no server. |
| [`rp-reporter-build`](skills/rp-reporter-build) | Building or extending a reporter, and checking its results on a sandbox project. |
| [`rp-pricing-advisor`](skills/rp-pricing-advisor) | Choosing a ReportPortal plan, services and add-ons, with a list-price estimate. Needs no server. |

## Where the reporter rules come from

Every reporter we maintain grew up separately, and they disagree in small
ways that users notice: retries counted twice, skipped tests that are or
aren't defects, names cut at different lengths. The reporter skills share
one list of rules, so a new agent doesn't have to rediscover them.

The [requirement catalog](catalog) has 81 rules, each with an ID such as
`RPI-RETRY-002`, a level (MUST, SHOULD, MAY) and, where we know them, the
places where today's reporters still differ. A rule is MUST only if the
server enforces it or every maintained reporter already does it. Where
reporters disagree, the rule is marked `proposed` and keeps its level until
a maintainer of each language signs off. The catalog is at version 0.9:
every rule is still a draft, and 40 of the 81 are proposals.

The [server facts](facts) record what ReportPortal itself does: its limits,
its error codes, and what each version keeps or drops. Each fact is read in
the service-api source at a release tag, and 24 of the 63 are also observed
on a running server. Every Monday CI starts ReportPortal 26.1, 26.0 and 25.1
from their official docker-compose files, repeats those observations and
fails when one changes. A second weekly job opens a pull request when a new
ReportPortal or client release changes the source files behind a fact. It
lists those facts for a person to review and never edits one itself.

The [showcase](showcase) has 15 small scenarios: a test that passes, fails,
is skipped, is retried, times out, is interrupted, has parameters, nested
steps, a failing hook, a very long name, an attachment, non-Latin text, a
message written in markdown.
Their expected results are recorded from the same three servers. The tests themselves belong in each reporter's
repository, under `conformance/`.

## Install

### Claude Code

```text
/plugin marketplace add reportportal/skills
/plugin install reportportal@reportportal
```

### Codex

The root of this repository is a Codex plugin (`.codex-plugin/plugin.json`).
Install it the way your Codex version installs plugins from a Git repository.

### Other agents

Each skill is a self-contained folder. Copy the ones you want to where your
agent looks for skills:

```bash
git clone https://github.com/reportportal/skills.git reportportal-skills
cp -r reportportal-skills/skills/rp-reporter-audit ~/.claude/skills/
```

| Agent | Project | User |
|---|---|---|
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| Codex | `.codex/skills/` | `~/.codex/skills/` |
| Cursor | `.cursor/skills/` | `~/.cursor/skills/` |

The reporter skills run small Python 3 scripts. The audit report checker
needs `jsonschema`; the showcase checker uses only the standard library.

## Feedback and contributing

Tell us when a skill gets something wrong: which prompt you used, what the
agent did, and what you expected. An issue with those three things is the
most useful thing you can send us.

If you maintain a ReportPortal agent or client, please look at the rules
marked `proposed`. They describe what we think all reporters should do, and
they keep their current level until you agree.

For changes, read [AGENTS.md](AGENTS.md) first. It explains the layout, the
rules for the catalog and the checks that CI runs.

## License

[Apache License 2.0](LICENSE).
