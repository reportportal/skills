---
name: rp-reporter-build
description: >-
  Draft. Provides the ReportPortal reporter requirement catalog (launch
  lifecycle, item tree, test identity, retries, logs and attachments, server
  limits, HTTP behaviour, shutdown, usage statistics) as the contract for
  writing a new ReportPortal agent, client library or CLI for a language or
  test framework, and the showcase: reference scenarios with expected trees
  captured from real servers, and a script that checks what a reporter stored
  against them. Use when the user starts a new ReportPortal reporter, ports one
  to another framework, or wants to check that a reporter's results look right
  in ReportPortal.
compatibility: >-
  Works on any language. The showcase check needs Python 3 and a ReportPortal
  sandbox project with an API key; the rest needs no server.
---

# Building a ReportPortal reporter

**Status: draft.** This skill provides the requirement catalog and the
showcase; the build workflow and recipes come next.

## The contract

The contract is [references/requirements.md](references/requirements.md).
Implement every MUST that applies to the kind of reporter you are building
(`client`, `cli` or `agent`) and to the capabilities of the framework. Treat
`proposed` requirements as the intended convention and mention to the user
where you deviate. The server behaviour behind the requirements (limits,
error codes, what each version stores or drops) is in
[references/facts.md](references/facts.md).

## The showcase

[references/showcase.md](references/showcase.md) lists the scenarios, what is
compared and the manifest format. To check a reporter:

1. Write one test per scenario in the reporter's framework, in the reporter's
   repository under `conformance/`, from each scenario's intent, with a
   `showcase.json` manifest that says what the framework provides and why a
   scenario is skipped.
2. Run each scenario as its own launch named
   `skills-showcase-<run id>-<scenario id>` on a **sandbox** project (never
   one with real data), with the reporter's default settings.
3. Check the launches:

   ```bash
   RP_ENDPOINT=https://rp.example.com RP_PROJECT=<sandbox project key> RP_API_KEY_FILE=<file> \
     python3 scripts/check_showcase.py --run <run id> --manifest conformance/showcase.json --out showcase-report.json
   ```

   Add `--sandbox --cleanup` to delete the run's launches afterwards. The
   script never prints the API key and deletes only `skills-showcase-*`
   launches, and only with `--sandbox` (or `RP_SHOWCASE_SANDBOX=1`).
4. Read the report: each difference names the requirement it breaks and its
   level. Fix MUST-level differences in the reporter; report SHOULD-level
   ones to the user. Exit code 2 means there are no expected trees for that
   server version yet: say so instead of guessing.

Before finishing, audit the code with `rp-reporter-audit`. The report's
`requirements` section is evidence of kind `tree` for the requirements a
compared field checks; the other requirements a scenario mentions still need
the audit's static or wire checks.
