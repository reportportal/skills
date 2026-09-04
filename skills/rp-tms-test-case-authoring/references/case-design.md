# Manual test case design

Defaults for how a case should look and how a requirement becomes a set of
cases. Everything here yields to the project's own conventions when the library
or the conventions file says otherwise.

Examples use a generic sign-in flow purely to show structure. Never carry their
wording into a real test case.

## Anatomy of one case

**One case verifies one thing.** If the name needs "and", or the case would
report a single PASSED/FAILED for two independent behaviours, split it. A failed
case must point at one suspect.

**Name states the behaviour and its outcome**, not the mechanics of clicking.
The reader should be able to skip the steps and still know what broke. Common
patterns, in decreasing order of prevalence — follow whichever the project
already uses:

- `Login with valid credentials succeeds`
- `Login — invalid password — error message is shown`
- `Verify that a locked account cannot sign in`

**Preconditions hold the setup, steps hold the behaviour.** Everything that must
be true before the test starts — existing data, permissions, feature flags,
starting screen — belongs in `preconditions`. A case that spends four steps
getting into position buries what it actually tests.

**Every step is an imperative action, and its expected result is observable.**
"Click Sign in" → "The dashboard is displayed and the user's name appears in the
header." Not "It works", not "Check the result is correct". If you cannot state
what the tester should see, you do not yet know the expected behaviour — ask.

**Cases are independent and re-runnable.** No relying on the state a previous
case left behind, and no ordering assumptions: manual launches execute in
arbitrary order and often across several testers.

**Test data is explicit or explicitly parameterised.** Either give the value or
name it in preconditions ("a user with no active subscription"). Never leave the
tester guessing which account to use.

## `text` or `steps`

Use `steps` when the tester needs a checkpoint at more than one point in the
flow, or when the sequence itself is what is being verified. Use `text` for
short, single-assertion checks where a numbered list adds ceremony and no
information.

Consistency inside a folder matters more than the choice itself. If the
surrounding cases all use one type, follow them.

## From requirement to a set of cases

Do not start writing cases. Start by listing what needs coverage, show that list
to the user, and write cases only for what survives that review.

Work through these lenses; each tends to surface a different class of bug:

- **The happy path**, once per user-visible outcome.
- **Equivalence classes** — one representative per class of input that the
  system treats identically. More than one is waste.
- **Boundaries** — at, just below, and just above every stated limit: lengths,
  amounts, counts, dates, quotas. Off-by-one lives here.
- **Negative and error handling** — invalid input, missing required data,
  rejected operations. Verify the specific message or state, not merely
  "an error appears".
- **State transitions** — entities with a lifecycle: which transitions are
  allowed, which must be blocked, what happens on repeat.
- **Permissions** — the same action performed by each role that matters,
  including the role that must be refused.
- **Interruption and recovery** — cancel, back, refresh, timeout, retry,
  double submit, where the requirement implies they are meaningful.

Two rules on scope. Cover a lens only when the requirement gives you something
concrete to assert — an empty "check error handling" case is noise. And when the
requirement is silent on something a lens surfaces, that is a finding: report the
gap to the user instead of inventing the answer.

## Priority

`priority` drives what gets executed when a regression run is cut short, so
assign it on impact, not on effort:

- `BLOCKER` — a failure stops the release or blocks other testing entirely.
- `CRITICAL` — core business flow, money, data loss, security, or access.
- `HIGH` — main functionality of a feature that most users will hit.
- `MEDIUM` — secondary paths, common error handling.
- `LOW` — cosmetic, rare configurations, minor edge cases.
- `UNSPECIFIED` — only when the project deliberately triages priority later.

If the project's existing distribution disagrees with these labels, match the
project. A library where everything is `CRITICAL` carries no information; when
you notice that pattern, say so rather than adding to it.

## Traceability

Put the source of truth into `requirements`: the link to external system, the ticket key, the acceptance criterion, the spec section. It is what lets anyone answer "why does this case
exist" and "what do we re-test when this changes" a year later.

Use `attributes` for how the case is selected into runs — suite membership,
platform, feature area. Reuse the keys already present in the project.

## Anti-patterns

| Pattern | Why it fails |
|---|---|
| "Verify the page works correctly" | Nothing to observe; passes even when broken |
| One case with 30 steps | A failure at step 7 hides steps 8–30 |
| UI-scripted steps ("click the third icon") | Breaks on every redesign, tests nothing |
| Case depending on the previous case's data | Fails in parallel or partial runs |
| A single case per acceptance criterion, mechanically | Misses boundaries and negatives |
| Expected result restating the action | "Click Save" → "Save is clicked" asserts nothing |

## Review checklist

Before creating, check each drafted case:

```
- [ ] Verifies exactly one behaviour
- [ ] Name conveys the behaviour and its outcome
- [ ] Setup is in preconditions, not in the steps
- [ ] Every expected result is observable and specific
- [ ] Test data is given or named
- [ ] Runs standalone, in any order
- [ ] Priority reflects impact
- [ ] Traceability recorded in requirements
- [ ] Nothing in it was invented rather than sourced
```
