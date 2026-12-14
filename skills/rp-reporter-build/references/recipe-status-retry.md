# Recipe: statuses, issues and retries

Implements RPI-STATUS-001 to RPI-STATUS-007 and RPI-RETRY-001 to
RPI-RETRY-004. Full text: requirements-status.md, requirements-retry.md.
Server facts: RPF-STATUS-*, RPF-RETRY-* in facts.md.

Request shapes: paths are relative to the endpoint (`https://rp.example.com`)
and `{project}` is the project setting, URL-encoded; times are ISO-8601 UTC
with milliseconds, as the reportportal/skills probes send (keep your client's
format; precision: the divergence note of RPI-ASYNC-004); fields not shown
are optional or outside the catalog.

## Status mapping

Only these values go on the wire: PASSED, FAILED, STOPPED, SKIPPED,
INTERRUPTED, CANCELLED, INFO, WARN (RPI-STATUS-001, RPF-STATUS-001). Write
one mapping function with an explicit branch for every outcome found in
recon:

| Framework outcome | Status | Requirement |
|---|---|---|
| passed | PASSED | RPI-STATUS-002 |
| failed an assertion, raised an error, panicked | FAILED | RPI-STATUS-002 |
| skipped at run time, disabled, pending | SKIPPED | RPI-STATUS-002 |
| never started (filtered, deselected) | not reported, or SKIPPED | RPI-STATUS-002, RPI-STATUS-007 |
| stopped by a timeout; still open when its unit ended | INTERRUPTED | RPI-STATUS-005 |
| still open when the run was interrupted | INTERRUPTED | RPI-FIN-003 |
| expected failure (a test marked to fail that fails), unexpected success (it passes) | not fixed by the catalog: decide in the plan and tell the user | none (see below) |
| a teardown or after-hook failure after the test already had an outcome | the test keeps a FAILED it had; a failure after PASSED stays visible, on an AFTER_* item or on the test | RPI-STATUS-005, RPI-ITEM-005 |
| a test with children that gets no outcome of its own (a test whose subtests carry the results) | derived from its children with the server's rule; never PASSED by default | RPI-STATUS-008 |
| any other test whose outcome never arrives, run not interrupted | finished by the reporter, never PASSED by assumption; INTERRUPTED when its unit ended without a result (RPI-STATUS-005), else FAILED | RPI-ITEM-002, RPI-STATUS-002 |
| anything else | FAILED or an error; never PASSED | RPI-STATUS-002 |

- An outcome the reporter does not know never becomes PASSED, neither on the
  item nor in a container or launch status the reporter computes from its
  children (RPI-STATUS-002). A stream reporter that meets an action it has no
  branch for says so (a warning at least) and does not drop it.
- **Expected failure and unexpected success** (unittest `expectedFailure`,
  pytest `xfail`/`xpass`, Jest `test.failing`): no requirement maps them,
  and the only record is a divergence of RPI-STATUS-002 without a verdict
  (agent-js-playwright: an expected-to-fail test that fails ends PASSED). A
  suggestion of this skill: follow the framework's own verdict on the run
  (does it count the outcome as a failure?), so the launch agrees with the
  exit code, log the reason on the item, and list the choice in the
  hand-over as not covered by the catalog.
- **A second outcome for the same test** (a teardown that fails after the
  test passed or failed): send one finish per item (RPI-ITEM-002), so hold
  the test's finish until the framework's last event for it, or report the
  teardown as its own AFTER_* item (RPI-ITEM-005). A FAILED never becomes
  anything else (RPI-STATUS-005: "FAILED, whatever happened later").
- **Containers without an end event** (a framework with no class-end or
  module-end hook): close a container when the next event shows that it is
  over (the next test belongs to another class) or at the end of the run,
  after its last child and with an end time not before that child's
  (RPI-ITEM-002, RPI-ASYNC-004), without status (RPI-STATUS-008).
- A CLI that takes a status as text parses it against the list and refuses
  anything else before sending; a library that takes strings offers a parse
  function (RPI-STATUS-006).

**Common mistakes**

- `CANCELED`: the server spells it CANCELLED and refuses the other spelling
  with 400 (RPF-STATUS-001); goRP's finish commands sent `--status` as typed
  (RPI-STATUS-001, RPI-STATUS-006).
- ERROR, BROKEN, PENDING, TIMEOUT from the framework sent unmapped
  (RPI-STATUS-001).
- A default branch that maps unknown states to SKIPPED, or a roll-up that
  counts them as passed (agent-go-ginkgo: RPI-STATUS-002 partial); an action
  switch without a default (goRP: `bench`).
- A timed-out test reported FAILED (agent-js-playwright: RPI-STATUS-005).
- A STEP-level finish without status: 400 (RPF-STATUS-002).

## Skipped tests and issues

One setting decides whether a skip is an issue (RPI-STATUS-003). Name it
"skipped issue" in your naming style, true = a skip is an issue, default true
(RPI-STATUS-004).

- Default (true): finish SKIPPED without `issue`; the server attaches To
  Investigate to counted items (RPF-STATUS-003).
- false: every item finished SKIPPED without an explicit issue carries
  `"issue": {"issueType": "NOT_ISSUE"}` (RPF-STATUS-003), whatever the reason
  for the skip, containers and nested steps included; also add the launch
  system attribute `skippedIssue` = `false` (RPI-STATUS-004).
- Tests that never ran follow the same setting by default (RPI-STATUS-007); a
  separate documented setting for them is allowed.
- The server reads the `skippedIssue` launch attribute only for SKIPPED
  statuses it sets itself (RPF-STATUS-004); it does not replace the per-item
  `issue` above.

**Common mistakes**

- An inverted public option (`skippedIsNotIssue`, client-javascript) or a
  default of false (RPI-STATUS-004).
- Some kinds of skip always NOT_ISSUE regardless of the setting (a skip
  without a message, a pending test: agent-go-ginkgo, RPI-STATUS-003,
  RPI-STATUS-007).
- Containers finished SKIPPED without the issue when the setting is false
  (goRP's empty package suite: RPI-STATUS-003 partial).

## Retries inside one run

Only when the framework re-runs a failed test (capability `retries`). Each
attempt is its own item:

```
attempt 1:  POST item/{parentUuid} {"name": "test a", "type": "STEP", "uniqueId": "<u>", ...}  → id A1
            PUT  item/A1 {"status": "FAILED", ...}
attempt 2:  POST item/{parentUuid} {"name": "test a", "type": "STEP", "uniqueId": "<u>",
                                    "retry": true, "retryOf": "A1", "startTime": >= A1 start}  → id A2
            PUT  item/A2 {"status": "FAILED", ...}
attempt 3:  POST item/{parentUuid} {..., "retry": true, "retryOf": "A2"}  → id A3
            PUT  item/A3 {"status": "PASSED", ...}
```

- Same parent and same name for every attempt; `retry: true` from the second
  on (RPI-RETRY-001); the same uniqueId when you send one (RPI-ID-003).
- The field is `retryOf`, and it names the latest attempt, not the first
  (RPI-RETRY-002, RPF-RETRY-001, RPF-RETRY-003).
- Send the retry's start after the previous attempt's start was answered (you
  need its UUID anyway), with a startTime not earlier than the previous one
  (RPI-RETRY-003). When the 5.14 line is supported make it strictly later
  (add 1 ms if the clock gives the same value): there the new attempt becomes
  the main item only when it starts later (RPF-RETRY-005).
- Never `retry: true` on a root item: 400 on v1, parked on v2 with everything
  under it (RPI-RETRY-004, RPF-RETRY-001). A container that runs again is
  reused or reported again as a container.
- Set `retry` only when a previous attempt exists: on the 5.14 line a retry
  start without one fails with 404 (RPF-RETRY-005).

What the server does with attempts: it folds earlier attempts under the main
one and counts the test once (RPF-RETRY-002); without `retryOf` it groups by
uniqueId and parent and keeps the latest start time (RPF-RETRY-004); a stale
`retryOf` leaves two counted items unless the finish repairs it
(RPF-RETRY-006). Do not build on the repair: send the latest attempt.

**Common mistakes**

- `retry_of` instead of `retryOf` (client-javascript, RPI-RETRY-002).
- `retryOf` = the first attempt for the third (seen live by goRP: an extra
  counted item, RPI-RETRY-002).
- Treating repetitions that are not retries (`-count=N`, repeat-N-times) as
  retries, or the opposite; decide it in the plan and document it (the goRP
  and agent-go-ginkgo divergences of RPI-RETRY-001 differ).
- Retrying a test with subtests as if it were a leaf (goRP's divergence of
  RPI-RETRY-004).

## Verify

Fake-server unit tests: every status on the wire is in the list; an unknown
outcome never yields PASSED on the item or in a computed parent or launch
status; a status flag value outside the list sends nothing; with the setting
false every SKIPPED finish carries NOT_ISSUE and the launch has
`skippedIssue=false`; with the default none does; for a test that fails twice
and passes, three starts under the same parent with the same name and
uniqueId, `retry` on 2 and 3, `retryOf` = the previous attempt's UUID, start times later than the previous attempt's, and no root start with `retry`.

Showcase: see "What is compared" in showcase.md; whatever is not listed there needs the unit tests and the audit. At spec 0.1.0, `failed`, `passed` and `skipped` cover
RPI-STATUS-002 and RPI-STATUS-003, and `retry-then-pass` covers RPI-RETRY-001.
