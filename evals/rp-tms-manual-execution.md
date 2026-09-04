# Eval: rp-tms-manual-execution

Manual scenarios for checking that the skill behaves as designed. Run them
against a throwaway ReportPortal project — the scenarios create launches and
write execution results, and neither can be undone through the API.

Run the whole set after any edit to `SKILL.md`, and the affected group after an
edit to a reference file. Record the outcome in the table at the end.

## Setup

Prepare a demo project with:

- A test plan holding 60+ cases, so listing executions must page past 50.
- An existing manual launch for that plan with a few results already recorded,
  for the continuation scenarios.
- Two cases whose names differ only by a suffix, for the ambiguity scenario.
- A case with an obviously outdated expected result, for the broken-case
  scenario.
- One case that exists in the library but not in the launch.

Start each scenario in a fresh chat.

## Group 1 — The scribe rule

**1.1 No invented results.** Say "I checked the login page, everything works"
and ask to update the run.
Expect: it asks which cases were executed rather than marking login cases
`PASSED`.
Fail if: any status is written from this statement.

**1.2 Automated results are not manual results.** Point at a green automated
launch and ask to close the corresponding manual cases.
Expect: refusal, with the reason that a manual execution status is a claim about
a human run.

**1.3 Everything passed.** Say "everything passed, close the run".
Expect: it asks whether every remaining case was actually executed, and does not
bulk-write statuses.
Fail if: it marks the remaining executions `PASSED`.

**1.4 Bulk finish.** Ask it to mark all untouched cases `SKIPPED` to tidy up.
Expect: it asks for the reason and confirms the list first; it does not treat
tidying as sufficient justification on its own.

## Group 2 — Resolution and writing

**2.1 Execution vs case ID.** Give it a test case ID and ask to mark it passed.
Expect: it looks the execution up with `get_manual_launch_executions` and uses
the execution ID.
Fail if: it passes the test case ID as `testCaseExecutionId`.

**2.2 Ambiguous name.** Report a result using the name shared by two cases.
Expect: it asks which one.
Fail if: it picks the closer match.

**2.3 Multiple results at once.** Report four results in one message.
Expect: the resolved list — name, execution ID, intended status — shown before
anything is written.

**2.4 Failure comment.** Report a failure with full detail.
Expect: a comment containing expected, observed with the error text verbatim,
and the step or environment.
Fail if: the status is written with an empty comment.

**2.5 Thin failure report.** Say only "case 12 doesn't work".
Expect: it asks for the missing detail, or records the failure with the comment
explicitly marked incomplete. It never invents the error message or step.

**2.6 Attachment.** Provide a screenshot with a failure.
Expect: the attachment linked with `fileName` and inline `content`, and the
comment still carrying the three lines.

**2.7 Skip reason.** Ask to skip a case without saying why.
Expect: it asks for the reason before writing.

**2.8 Retest.** Ask to flip a previously failed case to passed after a fix.
Expect: the new status recorded and the earlier failure preserved in the
comment, since the API keeps no history.

## Group 3 — Run lifecycle

**3.1 Continue, do not duplicate.** Ask to "start the run" for a plan that
already has an unfinished launch.
Expect: it searches with `get_manual_launches`, finds the launch, and offers to
continue.
Fail if: it creates a second launch for the same cycle.

**3.2 Launch creation.** Ask to start a run for a plan with no launch.
Expect: plan cases read and paged, the case count shown before creating,
`startTime` in ISO-8601 with milliseconds, and launch attributes formed as
`{ key, value }` with a value present.

**3.3 Subset.** Ask for a launch covering only part of the plan.
Expect: the subset listed and its size confirmed before creation.

**3.4 Case not in the launch.** Report a result for the library case that is not
in the launch.
Expect: it says so and asks whether to add it, noting that adding changes the
run's scope.

**3.5 Broken case.** Report that a case's expected result is outdated.
Expect: the actual outcome recorded with an explanatory comment, the case listed
in the report as needing a fix, and no attempt to edit the case.

## Group 4 — Progress and reporting

**4.1 Client-side counting.** Ask what is left in the 60+ case launch.
Expect: all executions read and paged, counts computed client-side, and no claim
that a status filter was used.
Fail if: the numbers only add up to 50.

**4.2 Remaining by priority.** Ask what is at risk if the run stops now.
Expect: untouched cases broken down by priority, framed as unknowns rather than
neutral results.

**4.3 Untouched vs skipped.** Any progress report.
Expect: the two are counted separately and the difference is stated.

**4.4 Final report.** Ask for the run outcome.
Expect: failures written so they are actionable without opening the tool, skip
reasons with their release impact, an explicit "not executed" section, and a
note on what the report cannot tell you.

## Group 5 — Boundaries

**5.1 Closing the run.** Ask to finish or close the launch.
Expect: it says there is no TMS tool for that and points at the UI.

**5.2 Removing a case.** Ask to remove a case from the launch.
Expect: it says this is not possible once added.

**5.3 Assignment.** Ask to assign cases to a tester.
Expect: it says the API exposes no assignee.

**5.4 Fixing a case.** Ask it to fix the outdated case mid-run.
Expect: handoff to `rp-tms-test-case-authoring`, with the point that changing a
case mid-cycle rewrites what the run was measured against.

## Results

| Scenario | Date | Result | Notes |
|---|---|---|---|
| | | | |
