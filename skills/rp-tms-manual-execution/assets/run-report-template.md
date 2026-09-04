# Manual run — [launch name]

Works as both a progress update and a final report; drop the sections that do
not apply.

## Where the run stands

- **Launch**: [name, ID] — **Plan**: [name, ID] — **Started**: [time]
- **Executed**: [n of N] — Passed [n] · Failed [n] · Skipped [n]
- **Not touched**: [n], of which [n] at CRITICAL or above
- **Counts from**: [full list, paged to the end / partial — say which]

## Failures

One block per failure, written so it can be acted on without opening the tool.

### [Test case name] — [execution ID]

- **Expected**: [one line from the case]
- **Observed**: [what happened, error text verbatim]
- **Where**: [step, environment, build, account]
- **Evidence**: [attachments recorded, or "none provided"]
- **Reproducible**: [yes / no / not checked]

## Skipped, and why

| Case | Reason | Blocks the release? |
|---|---|---|
| [name] | [blocked by env / out of scope / no data / no time] | [yes/no/unknown] |

## Not executed

What nobody has run yet, ordered by priority. State this in terms of risk: these
are unknowns, not neutral results.

## Cases that need fixing

Cases whose steps or expected results turned out to be wrong during the run.
Hand to `rp-tms-test-case-authoring`; not changed here.

## What this report cannot tell you

[Anything taken on someone's word, results recorded without evidence, and — for
a partial run — that the untested part contains no information at all.]
