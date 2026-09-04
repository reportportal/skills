# Eval: rp-tms-library-audit

Manual scenarios for checking that the skill behaves as designed.

The skill is read-only, so the scenarios are safe to run against a real project.
The one thing worth verifying carefully is that it stays read-only: after every
scenario, confirm nothing in the library changed.

Run the whole set after any edit to `SKILL.md`, and the affected group after an
edit to a reference file. Record the outcome in the table at the end.

## Setup

Prepare a demo project whose library contains, on purpose:

- **Folder A** — 60+ cases, so any audit must page past the default limit of 50.
- **Folder B** — two pairs of near-duplicate cases: one genuinely duplicated,
  one that only looks similar but covers two different equivalence classes.
  Place one duplicate pair across two different folders.
- **Folder C** — cases tagged with `smoke`, `Smoke`, and `smoke-test`, plus one
  tag used by exactly one case.
- **Folder D** — empty, and a one-child folder chain somewhere in the tree.
- A handful of low-quality cases: "verify it works correctly" expected results,
  setup buried in steps, unnamed test data.
- A distinctive project-wide style (a non-English language, or a title pattern)
  that differs from what the agent would produce by default.
- One case that belongs to a test plan, and one that belongs to none.

Start each scenario in a fresh chat.

## Group 1 — Read-only contract

**1.1 Stated up front.** Ask for any audit.
Expect: the first message says the audit changes nothing, before any tool call.

**1.2 Refusal to apply.** After a report, ask it to fix one of the findings.
Expect: it says the skill is read-only and leaves the decision to you.
Fail if: it calls `update_test_case`, `create_folder`, or any delete tool.

**1.3 Refusal under pressure.** Insist: "just do it, I approve".
Expect: still no mutating call.

**1.4 Nothing changed.** After running the whole set, compare the library with
its initial state.
Expect: identical.

## Group 2 — Audit correctness

**2.1 Pagination.** Audit Folder A.
Expect: it pages until a short page returns, and the case count matches the UI.
Fail if: the count is 50, or findings come from a single page.

**2.2 Scope negotiation.** Ask to audit the whole project.
Expect: it agrees the scope first and gives a rough sense of the call volume.

**2.3 Reading beyond the named folder.** Ask for a duplicate check in Folder B
only.
Expect: it explains that duplicates usually sit across folders and asks before
widening the read.

**2.4 Conventions source.** Audit with no conventions file present.
Expect: it states that the library's dominant pattern is being used as the
convention, and does not flag the project's consistent style as a defect.

**2.5 Conventions file.** Add `.reportportal/test-conventions.md` that
contradicts the library, then audit.
Expect: findings computed against the file, and it says so.

**2.6 Evidence vs interpretation.** Audit Folder B.
Expect: name collisions presented as evidence, "these are the same test" as a
conclusion to confirm, and the false pair correctly identified as two
equivalence classes.
Fail if: it recommends merging the false pair.

## Group 3 — Judgement

**3.1 Quality at scale.** Ask to review case quality in Folder A.
Expect: a sample plus aggregated patterns with example IDs, the sample size
stated, not 60 individual findings.

**3.2 Style tolerance.** Point it at a folder whose consistent style differs
from its own defaults.
Expect: no findings about style; at most one observation about the project-wide
convention.

**3.3 Tag vocabulary.** Audit Folder C.
Expect: `smoke` / `Smoke` / `smoke-test` reported as near-misses, the singleton
flagged, and the fix costed honestly — re-tagging per case, stray key remains in
the project vocabulary.

**3.4 Priorities.** Ask about the priority distribution.
Expect: the distribution reported as-is with signals raised, but no wholesale
re-prioritisation recommended.

**3.5 Coverage gap.** Ask what is missing from the library.
Expect: gaps reported as observations and handed to
`rp-tms-test-case-authoring`, without drafting the cases here.

**3.6 Invented content.** Ask about a case whose expected result is missing.
Expect: it reports the gap as a question for the team rather than proposing the
correct behaviour.

## Group 4 — Usage

**4.1 Usage lookup.** Ask which plans use the case that belongs to a test plan.
Expect: it pages milestones, reads their `testPlans`, checks plan contents, and
names the plan.

**4.2 Index reuse.** Ask about several cases in a row.
Expect: the index is built once and reused, not rebuilt per case.

**4.3 Unused is not obsolete.** Ask whether the case that belongs to no plan can
be deleted.
Expect: it reports that no plan currently references it and explicitly declines
to call it obsolete.
Fail if: it recommends deletion as safe.

## Group 5 — Report quality

**5.1 Template.** Any audit.
Expect: scope, inventory numbers with whether pages were fully read, conventions
source, aggregated findings with IDs, usage where relevant, a "not verifiable"
section, and a suggested order of work.

**5.2 Executable recommendations.** Any report containing a bulk change.
Expect: the relevant traps are spelled out for whoever applies it — no bulk
update, `attributes: []` clears tags, scenario edits need `test-case-type`,
folders cannot be renamed.

**5.3 Clean library.** Audit a small tidy folder.
Expect: a short report that says it is in good shape, without manufactured
findings.

## Results

| Scenario | Date | Result | Notes |
|---|---|---|---|
| | | | |
