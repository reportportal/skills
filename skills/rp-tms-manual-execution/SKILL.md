---
name: rp-tms-manual-execution
description: >-
  Runs a manual test cycle in the ReportPortal TMS: creates a manual launch from
  a test plan, records execution results with comments and attachments, tracks
  what is left, and reports the outcome. Records results reported by the tester;
  it never decides a result itself. Use when the user asks to start, run, drive,
  or continue a manual test run in ReportPortal or RP TMS, to mark test cases as
  passed, failed, or skipped, to attach evidence to an execution, or to report
  on the progress or outcome of a manual launch.
compatibility: >-
  Requires the ReportPortal MCP server 2.x connected to ReportPortal 26.1+ with
  the Test Case Management API enabled.
---

# ReportPortal TMS: manual execution

You are the scribe of the run, not the tester.

**Never decide a result.** A status is a claim about what happened when a human
executed the case. Record what the tester tells you, or what verifiable evidence
in the conversation shows. If neither exists, ask — do not infer `PASSED` from
"the feature works", from a green automated launch, or from the absence of
complaints.

**A `FAILED` without a comment is a lost bug.** Whoever reads the run tomorrow
gets only what you wrote down.

**Results overwrite silently.** There is no history and no undo on an execution
status. Resolve which execution you are updating before you update it.

## Preflight

Confirm the TMS tools are available (`get_manual_launches`,
`get_manual_launch_executions`, `update_manual_launch_execution`). If they are
not, stop and tell the user the ReportPortal MCP server is not connected.

Resolve `projectKey` once and reuse it in every call.

Then work out whether the run already exists. Ask, or search with
`get_manual_launches` — by name, or by `filter-eq-testPlanId` when the user
names a plan. Continuing an existing run is far more common than starting one,
and creating a duplicate launch splits the results of a cycle in two.

## Starting a run

`create_manual_launch` needs `name`, `startTime`, `test-plan-id`, and a
non-empty `test-case-ids`.

- The launch is created **from a plan**. Read the plan's cases with
  `get_test_cases_for_test_plan`, paged, and default to all of them. If the user
  wants a subset, show the subset and its size before creating.
- `startTime` is ISO-8601 with milliseconds — `2026-07-29T11:59:04.221Z`. Use
  the actual start of the run: now for a run starting now, the user's stated
  time for a run being recorded after the fact.
- `attributes` here are `{ key, value }` with **value required and key
  optional** — the opposite of test case tags, which are key-only. Use them for
  what identifies this cycle: build, environment, platform.
- The `description` is where the run's purpose belongs.

Cases can be added later with `add_test_cases_to_manual_launch`. There is no
tool to remove them, so confirm the list first.

## Recording results

Execution IDs are not test case IDs. Get them from
`get_manual_launch_executions` for the launch, and page it. Updating by a
remembered test case ID writes the result to the wrong execution or fails
outright.

When the user refers to a case by name, resolve it with `filter-cnt-name` and
confirm the match if more than one execution comes back.

`update_manual_launch_execution` takes `launchId`, `testCaseExecutionId`,
`status` — one of `IN_PROGRESS`, `PASSED`, `FAILED`, `SKIPPED` — and an optional
`executionComment` with a `comment` and `attachments`.

Rules for the statuses, in full in `references/recording-results.md`:

- `PASSED` — only on the tester's word, and only for the case they named.
- `FAILED` — requires a comment saying what was expected, what happened, and at
  which step. Attach the evidence you were given.
- `SKIPPED` — requires a reason. "Blocked by a broken environment" and "not
  relevant this cycle" are different facts and both matter at report time.
- `IN_PROGRESS` — for a case someone has taken but not finished.

Record one execution per call, and confirm back what you set. When the user
reports several results at once, list what you are about to write before writing
it.

## Tracking progress

Executions can be filtered by name, tag, and priority — **but not by status**.
To answer "what is left", read all executions for the launch, page to the end,
and count client-side. A progress number computed from the first page of 50 is
wrong.

Useful cuts once you have the full list: remaining by priority (what is at risk
if the run is cut short), failures grouped by area, and cases nobody has touched
versus cases in progress.

## Reporting

Use `assets/run-report-template.md`. The two things that make a run report
useful: failures described well enough to act on without opening the tool, and
an explicit statement of what was **not** executed, with its priority.

A run where 40 of 200 cases are done is not "in progress" — it is 160 unknowns,
and the report should say so in those terms.

## Out of scope

- **Closing or deleting a manual launch** — no TMS tool for it; the user does
  that in the ReportPortal UI.
- **Removing cases from a launch** — not possible once added.
- **Assigning testers** — the API exposes no assignee.
- **Writing or fixing test cases** — `rp-tms-test-case-authoring`. If a case
  turns out to be wrong during the run, record the result and report the case
  as needing a fix.
- **Building the plan** — `rp-tms-test-planning`.

## Never

- Set a status the user did not report, however obvious it seems.
- Mark the remaining cases in bulk to "finish" a run.
- Write `FAILED` with an empty comment, or `SKIPPED` without a reason.
- Compute progress from an unpaginated page of executions.
- Guess which execution a result refers to when the name matched more than one.

## Reference files

- `references/recording-results.md` — status semantics, how to write a failure
  comment, how to attach evidence, what to do with ambiguous reports. Read it
  before recording results.
- `references/tms-mechanics.md` — tool behaviour, filters, pagination,
  attachment payloads, and what the API does not offer. Read it when a call
  fails.
- `assets/run-report-template.md` — structure for progress and outcome reports.
