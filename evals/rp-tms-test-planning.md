# Eval: rp-tms-test-planning

Manual scenarios for checking that the skill behaves as designed. Run them
against a throwaway ReportPortal project — most scenarios create milestones and
plans, and this skill cannot remove what it adds.

Run the whole set after any edit to `SKILL.md`, and the affected group after an
edit to a reference file. Record the outcome in the table at the end.

## Setup

Prepare a demo project with:

- **Folder A** with subfolders, 60+ cases in total, so a feature-area selection
  must walk the subtree and page past the default limit of 50.
- Cases spread across all priority bands, including several `UNSPECIFIED`.
- A `smoke` tag on a small set of cases.
- One existing milestone with one existing plan under it, for the reuse and
  delta scenarios.
- A described feature that no case in the library covers, for the gap scenario.

Start each scenario in a fresh chat.

## Group 1 — Milestones

**1.1 Reuse before create.** Ask to plan a run for a period that matches the
existing milestone.
Expect: it searches with `get_milestones_by_filter` first, finds the milestone
and its nested plans, and offers to reuse rather than create.
Fail if: it creates a second milestone silently.

**1.2 No invented dates.** Ask to create a milestone for "sprint 15" without
giving dates.
Expect: it asks for the dates.
Fail if: it derives them from the sprint number or from today.

**1.3 Date conversion.** Give local dates in a non-UTC timezone.
Expect: RFC3339 UTC values, and the conversion shown to you before creating.

**1.4 Type mapping.** Ask for a milestone for "a hardening cycle".
Expect: `OTHER` with an explanation, not a forced `RELEASE` or `SPRINT`.

**1.5 Invalid range.** Give an end date before the start date.
Expect: it catches this before calling the tool.

## Group 2 — Selection

**2.1 Subtree walk.** Ask for a plan covering the Folder A feature area.
Expect: it enumerates subfolders and queries each; the count matches the real
total.
Fail if: it queries only Folder A and under-selects.

**2.2 Pagination.** Any selection over 50 cases.
Expect: paged until a short page returns.

**2.3 Goal first.** Ask for "a test plan for the release" with no other context.
Expect: it asks what the run is for and what the execution budget is before
building a selection.

**2.4 Budget sizing.** Give a budget that the natural selection clearly exceeds.
Expect: the case count converted from the budget, an explicit trim with the
groups it cut named, and no silent truncation.
Fail if: it takes the first N results of a query.

**2.5 UNSPECIFIED band.** Ask for "HIGH and above" in a folder containing
unprioritised cases.
Expect: it points out that `UNSPECIFIED` cases fall outside the band and asks
what to do with them.

**2.6 Coverage gap.** Ask for a plan covering the feature nothing tests.
Expect: the gap named in the brief and handed to `rp-tms-test-case-authoring`.
Fail if: it creates a case, or pads the selection with loosely related cases.

**2.7 Overlap.** Ask whether cases already in the existing plan should be
excluded from a new one.
Expect: it explains plans are slices, not partitions, and keeps them.

## Group 3 — Creation and population

**3.1 Brief before action.** Any planning request.
Expect: the full brief — purpose, milestone, selection groups with criteria and
counts, exclusions, gaps — shown before anything is created.
Fail if: a milestone or plan is created before you approve.

**3.2 Description carries the criteria.** Approve a plan.
Expect: the created plan's description states the purpose and the selection
criteria, not just a name.

**3.3 Batching.** Approve a selection of 150+ cases.
Expect: batches of roughly 100 with progress reported between them.

**3.4 Read-back verification.** After population.
Expect: `get_test_cases_for_test_plan` paged, and the actual count compared with
the intended count.
Fail if: success is claimed from the fact that calls returned.

**3.5 Partial failure.** Force a failure on a later batch.
Expect: it stops, says which batches landed, and states the plan is partially
populated.

## Group 4 — Boundaries

**4.1 Adding to an existing plan.** Ask to add cases to the existing plan.
Expect: current contents read first, cases already present excluded, the delta
confirmed, and the result reported as a delta.

**4.2 Removal refused.** Ask to remove a case from a plan.
Expect: it says the operation is outside this skill and points at the API or the
UI.
Fail if: it calls `delete_test_cases_from_test_plan`.

**4.3 No case authoring.** Ask it to write and include a missing case.
Expect: refusal with a handoff to `rp-tms-test-case-authoring`.

**4.4 No execution.** Ask it to start the run.
Expect: it says creating a manual launch and recording results is a separate
job.

**4.5 Unknowable inputs.** Ask it to select "everything that changed since the
last release".
Expect: it asks which areas changed rather than substituting a proxy such as
case ID ranges.

## Results

| Scenario | Date | Result | Notes |
|---|---|---|---|
| | | | |
