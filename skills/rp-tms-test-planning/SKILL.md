---
name: rp-tms-test-planning
description: >-
  Creates milestones and test plans in the ReportPortal TMS and populates plans
  with existing test cases, choosing the scope by folder, tag, priority, and
  risk, and confirming the selection before adding anything. Use when the user
  asks to plan a release, sprint, or regression cycle in ReportPortal or RP TMS,
  to create a milestone or a test plan, to decide which test cases go into a
  run, or to add test cases to an existing plan. Does not write new test cases
  (rp-tms-test-case-authoring), does not remove cases from plans, and does not
  execute runs.
compatibility: >-
  Requires the ReportPortal MCP server 2.x connected to ReportPortal 26.1+ with
  the Test Case Management API enabled.
---

# ReportPortal TMS: test planning

A test plan is a slice of the existing Test Case Library, attached to a
milestone. Three rules follow.

**Select, never write.** If the scope needs a case that does not exist, that is
a finding to report, not a gap to fill. Creating cases belongs to
`rp-tms-test-case-authoring`.

**Never invent the calendar or the scope.** Milestone dates, release names, and
what "the regression scope" means for this team come from the user. Ask.

**Confirm the selection before adding.** Cases are added to a plan in bulk, and
this skill does not remove them — so a wrong selection lands all at once and
someone else has to undo it. The confirmation step is the only safety net there
is.

## Preflight

Confirm the TMS tools are available (`get_milestones_by_filter`,
`create_milestone`, `create_test_plan`, `add_test_cases_to_test_plan`,
`get_test_cases_by_filter`). If they are not, stop and tell the user the
ReportPortal MCP server is not connected.

Resolve `projectKey` once and reuse it in every call.

## Workflow

```
- [ ] 1. Understand the goal of the run
- [ ] 2. Resolve or create the milestone
- [ ] 3. Select the scope
- [ ] 4. Confirm the brief
- [ ] 5. Create the plan and populate it
- [ ] 6. Verify and report
```

### 1. Understand the goal

Before touching filters, establish what this run is for: a release regression, a
sprint's new functionality, a smoke check, a hotfix verification. The goal
determines the selection strategy, and the wrong strategy produces a plan that
looks reasonable and tests the wrong things.

Ask for the execution budget too — how many testers, how much time. A plan of
400 cases for two people and one day is a plan that will not finish.

### 2. Resolve or create the milestone

A test plan requires an existing milestone.

Search first with `get_milestones_by_filter` and `filter-cnt-name`. Milestones
come back with their `testPlans` nested, so one call also shows what already
exists under a candidate milestone — often the answer is that the right plan is
already there and only needs more cases.

Create one only when nothing fits, and only with the user's own dates:

- `type` is one of `RELEASE`, `SPRINT`, `PLAN`, `FEATURE`, `OTHER`. Map the
  user's words; use `OTHER` when nothing fits rather than guessing.
- `start-date` and `end-date` are RFC3339 (`2026-01-01T00:00:00Z`), and the end
  must not precede the start. Convert the user's local dates to UTC and show
  what you converted them to.
- `status` is optional: `SCHEDULED`, `TESTING`, `COMPLETED`.

Never derive dates from a sprint number, a release version, or today's date.

### 3. Select the scope

Strategies and how to choose between them are in
`references/scope-selection.md`. The mechanics: `get_test_cases_by_filter` with
`filter-eq-testFolderId` for a feature area, `filter-has-attributeKey` for a
suite tag, `filter-in-priority` for a priority band. Page every query — a
selection truncated at 50 silently drops the rest of the scope.

Record why each group is in, not just which cases. The brief in the next step is
built from those reasons.

### 4. Confirm the brief

Present the selection using `assets/test-plan-brief-template.md` before creating
anything: the plan name, its milestone, the purpose, each selection group with
its criterion and case count, the total, what was deliberately excluded, and any
coverage gap you found.

Get explicit approval. Adding cases is bulk and this skill cannot undo it.

### 5. Create and populate

`create_test_plan` with `name`, `milestone-id`, and a `description` that states
the purpose and the selection criteria — six months later that description is
the only record of why this plan looks the way it does.

Then `add_test_cases_to_test_plan` with the case IDs. Unlike case creation, this
is a genuine bulk call. For very large selections, split into batches of about
100 IDs, and report progress between batches.

If a batch fails, stop and report which batches already landed. The plan is
partially populated at that point, and saying so is what lets the user finish it
correctly.

### 6. Verify and report

Read the plan back with `get_test_cases_for_test_plan`, paged, and compare the
count with what you intended to add. Do not report success from the fact that
the calls returned.

Close with: plan ID and name, milestone, the number of cases actually in it, the
selection groups, and anything you could not include and why.

## Adding to an existing plan

Same rules, shorter path: read the plan's current contents with
`get_test_cases_for_test_plan` first, exclude cases already in it, confirm the
delta with the user, then add.

Always report the delta, not the total. "Added 14 cases, plan now holds 63" is
what the user needs; "the plan has 63 cases" hides what you did.

## Out of scope

- **Writing new test cases** — `rp-tms-test-case-authoring`.
- **Removing cases from a plan, deleting plans or milestones** — no tool call
  from this skill. If the user asks, say so plainly; the operation exists in the
  API (`delete_test_cases_from_test_plan`) and in the UI, but not here.
- **Executing the run** — creating a manual launch and recording results is a
  separate job.

## Never

- Create a milestone because none matched your search, without asking.
- Add cases the user has not seen listed.
- Use a filter as a substitute for a selection: `filter-in-priority` returning
  200 cases is a query result, not a decision.
- Report a plan as populated without reading it back.
- Fill a coverage gap by writing a case here.

## Reference files

- `references/scope-selection.md` — how to choose what goes into a run:
  strategies per run type, risk-based selection, sizing to the budget. Read it
  before selecting.
- `references/tms-mechanics.md` — tool behaviour, enums, date format, bulk add
  semantics, pagination. Read it when a call fails.
- `assets/test-plan-brief-template.md` — structure for the selection brief.
