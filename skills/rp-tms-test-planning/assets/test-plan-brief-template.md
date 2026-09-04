# Test plan brief — [plan name]

Shown to the user for approval **before** the plan is created or populated.
Nothing has been created at this point.

## Purpose

[What this run is meant to prove, in one or two sentences. This also becomes the
plan's description in ReportPortal.]

## Milestone

- **Milestone**: [name and ID — existing, or "to be created"]
- **Type / dates**: [type, start and end in UTC, and the local dates they came
  from]

## Selection

| # | Group | Criterion | Cases |
|---|---|---|---|
| 1 | [e.g. Checkout regression] | [folder 42 + subfolders, HIGH and above] | [n] |
| 2 | [e.g. Sprint 14 features] | [tag `sprint-14`] | [n] |
| | | **Total** | **[n]** |

## Budget check

- **Capacity**: [testers × time × throughput, and where the throughput figure
  came from]
- **Selection**: [n cases]
- **Verdict**: [fits / needs trimming by n cases]

## Deliberately excluded

- [Group, criterion, and why — e.g. "LOW priority outside changed areas, 84
  cases, to fit the budget"]

## Coverage gaps

- [Feature or requirement with no matching case in the library. Belongs to
  `rp-tms-test-case-authoring`; not created as part of this plan.]

## Not verifiable here

- [Anything taken on the user's word: what changed since the last release, what
  failed last cycle, execution throughput.]

---

**On approval**: the milestone is created if needed, then the plan, then the
cases are added in bulk. This skill cannot remove cases from a plan afterwards.
