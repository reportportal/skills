# Reviewing an existing test case

Judging a case that already exists is a different job from designing a new one.
Someone wrote it for a reason, a tester may be running it tomorrow, and rewrites
cost review effort. The question is not "is this how I would have written it"
but "can a tester execute this and get a trustworthy result".

## The three verdicts

Sort every reviewed case into one of three buckets and report the counts.

**Keep** — executable and trustworthy, even if the style is not yours.

**Fix** — the intent is clear but something blocks reliable execution, and an
edit would resolve it. Typical causes, roughly in order of how often they
matter:

- The expected result is not observable: "works correctly", "as expected",
  "no errors". The tester cannot decide PASSED or FAILED.
- Setup is buried in the steps, so the case takes ten steps to reach the thing
  it verifies.
- Test data is unnamed: "log in as a user" when the outcome depends on which.
- The case depends on state left by another case, so it fails in a partial or
  parallel run.
- Several unrelated assertions in one case, so one FAILED hides the rest.
- No traceability: nothing in `requirements` and nothing in the description
  saying why the case exists.

**Retire** — the case no longer earns its place: it tests removed
functionality, duplicates another case entirely, or is so vague that nobody can
say what it was meant to check. Always report the case's test plan usage
alongside this verdict, and prefer recommending an archive folder over deletion:
archiving is reversible and does not touch plan membership.

## What is not a defect

Do not raise these:

- A style that differs from yours but is consistent inside the folder.
- `text` scenarios where you would have used `steps`, or the reverse, when the
  surrounding cases do the same.
- Terse wording, when the team's cases are terse throughout.
- A language other than English.
- Missing tags, when the project barely uses tags anywhere.

Consistency with the project beats consistency with any external ideal. If you
think the project-wide convention itself is the problem, say that once, as a
single observation — not as a finding repeated across two hundred cases.

## Recommending fixes

The reader will carry out the fix, so write the recommendation as a brief they
can hand to a person or an agent:

- Name what specifically blocks execution, not "improve this case".
- Scope it to what makes the case executable. A review is not a licence for a
  rewrite, and a rewritten case needs re-reviewing by its author.
- Never supply the missing part yourself. If the expected result is absent
  because nobody knows what the correct behaviour is, that is a question for the
  team — say that instead of proposing wording.
- Where you do suggest wording, mark it as a suggestion to be confirmed.

Aggregate before recommending. "47 cases have non-observable expected results,
examples: 1021, 1044, 1103; the pattern is a missing assertion in the final
step" gives one decision to make. Forty-seven findings give none.
