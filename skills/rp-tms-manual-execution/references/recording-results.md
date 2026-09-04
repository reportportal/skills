# Recording execution results

The rules that make a run readable a week later, when the person who ran it is
not available.

## What each status means

**`PASSED`** — a human executed the case and observed the expected result. Only
the tester can produce this. Never derive it from a passing automated launch, a
demo, a code review, or an absence of complaints.

**`FAILED`** — the case was executed and the outcome differed from the expected
result. A failure is a report about the product.

**`SKIPPED`** — the case was not executed. The reason decides what it means for
the release, so it always goes in the comment. The common reasons are different
facts: blocked by an environment problem, blocked by an earlier failure, out of
scope this cycle, no test data available, ran out of time.

**`IN_PROGRESS`** — someone has taken the case and not finished it. Useful in a
shared run so two testers do not duplicate work; meaningless as a final state.

A case nobody touched keeps its initial state. That is not the same as
`SKIPPED`: untouched means nobody decided, skipped means someone decided not to.
Keep them apart in reports.

## Writing a failure comment

Three things, in this order:

1. **What was expected** — from the case's expected result, in one line.
2. **What actually happened** — the observed behaviour, including any error
   message verbatim.
3. **Where** — the step number, plus the environment, build, or account when
   the failure depends on them.

Add anything that helps reproduce it: the input data used, whether it reproduces
on a retry, whether it is specific to one browser or one role.

Write what the tester told you. When their report is thin — "doesn't work" —
ask for the missing pieces before recording, or record the failure with the
comment marked explicitly as incomplete. Never invent the error message, the
step number, or the environment.

## Attachments

`executionComment.attachments` accepts either an already-uploaded attachment or
inline content:

- Already uploaded: `id`, `fileName`, `fileType`, `fileSize`.
- Inline: `fileName` plus base64 `content`; the type and size are inferred.

`fileName` is always required, and an item carries either `id` or `content` —
never both.

Attach evidence for every failure you have it for: screenshot, log excerpt, HAR,
response body. A screenshot with no comment is not evidence — it still needs the
three lines above.

## Ambiguous or bulk reports

**Several results at once.** The user says "1, 3 and 5 passed, 4 failed". List
the executions you resolved, with their names, and what you will set for each.
Write only after they confirm — a misresolved ID is invisible afterwards.

**A name that matches several executions.** Ask which one. Do not pick the
closest match.

**"Everything passed."** Ask whether every remaining case was actually executed.
This is the single most common way a run gets falsified, and the cost lands on
whoever trusts the report.

**A result for a case that is not in the launch.** Say so. Adding the case with
`add_test_cases_to_manual_launch` is possible, but it changes the run's scope
and needs the user's decision.

**A retest after a fix.** Overwriting the old status loses the failure. Record
the new status and put the earlier outcome into the comment, so the history that
the API does not keep survives in the text.

## Cases that turn out to be wrong

Sometimes the case, not the product, is broken: outdated steps, an expected
result that no longer reflects the product, missing preconditions.

Record what actually happened — usually `FAILED` or `SKIPPED` with a comment
explaining the case itself is at fault — and list the case in the run report as
needing a fix. Fixing it belongs to `rp-tms-test-case-authoring`, and changing
it mid-run would rewrite what the rest of the cycle was measured against.
