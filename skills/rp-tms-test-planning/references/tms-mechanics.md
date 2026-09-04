# ReportPortal TMS mechanics for planning

Behaviour the input schemas do not tell you. Tool names are as exposed by the
ReportPortal MCP server 2.x; some clients prefix them with a server namespace.

## Object model

```
milestone → test plan → manual launch → executions
test folder (tree) → test case
```

A plan belongs to exactly one milestone and cannot exist without it. Cases are
referenced by ID, so a case can sit in any number of plans, and adding it to one
plan changes nothing about the library or the other plans.

## Milestones

`create_milestone` requires `name`, `type`, `start-date`, `end-date`.

- `type`: `RELEASE`, `SPRINT`, `PLAN`, `FEATURE`, `OTHER`.
- `status` (optional): `SCHEDULED`, `TESTING`, `COMPLETED`.
- Dates are RFC3339 — `2026-01-01T00:00:00Z` — and `end-date` must not precede
  `start-date`. Convert local dates to UTC and show the conversion; an off-by-one
  day on a sprint boundary is easy to make and hard to spot afterwards.

`get_milestones_by_filter` takes `filter-cnt-name` (name substring),
`filter-id`, `limit` (default 50) and `offset`. Each milestone comes back with a
nested `testPlans` array: plan `id`, `name`, `displayId`, and
`executionStatistic` with `total` (cases in the plan) and `covered`. This is the
only way to list test plans, and it is also the cheapest way to see whether a
suitable plan already exists.

There is no tool to update or delete a milestone.

## Test plans

`create_test_plan` requires `name` and `milestone-id`; `description` is
optional but worth filling — it is where the selection criteria survive.

`get_test_plan_by_id` fetches one plan by ID.

`get_test_cases_for_test_plan` lists the cases in a plan with `limit` (default
50) and `offset`. Page it when verifying, or the verification is as truncated as
the mistake it is meant to catch.

There is no tool to update or delete a test plan, and no way to duplicate one.

## Adding cases

`add_test_cases_to_test_plan` takes `test-plan-id` and a non-empty
`test-case-ids` array. Unlike test case creation, this is a real bulk call: one
request adds the whole list.

Practical notes:

- Split very large selections into batches of roughly 100 IDs so a failure costs
  one batch rather than the whole set.
- Adding a case that is already in the plan is not a way to reorder or refresh
  anything; check membership first with `get_test_cases_for_test_plan`.
- The reverse operation, `delete_test_cases_from_test_plan`, exists in the API
  but is deliberately outside this skill.

## Selecting cases

| Need | Call | Notes |
|---|---|---|
| Cases in a folder | `get_test_cases_by_filter` + `filter-eq-testFolderId` | One folder, not its subtree |
| Cases by tag | `get_test_cases_by_filter` + `filter-has-attributeKey` | Comma-separated keys |
| Cases by priority | `get_test_cases_by_filter` + `filter-in-priority` | Array of enum values |
| Cases by name | `get_test_cases_by_filter` + `filter-cnt-name` | Substring, name only |
| Folder tree | `get_test_folders_by_filter` + `filter-eq-parentId` | One level per call |

`filter-eq-testFolderId` matches one folder only. Selecting a whole feature area
means walking its subfolders with `get_test_folders_by_filter` and querying each
— forgetting this is the most common way to under-select.

Priority values: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`, `BLOCKER`, `UNSPECIFIED`.
Note that `UNSPECIFIED` is not included by "HIGH and above" and will be silently
missing from a priority-band selection; say so when the project has many
unprioritised cases.

Every list endpoint defaults to 50 results. Page until a page comes back shorter
than the limit.

## What the API cannot answer

- Which cases changed recently, or which areas the last release touched.
- Which cases failed in a previous cycle, without going through the launches.
- How long a case takes to execute.

Ask the user for these rather than substituting a proxy.

## Failure handling

Common causes: `milestone-id` that does not exist, `end-date` before
`start-date`, a non-RFC3339 date, an empty `test-case-ids` array, and a case ID
from another project.

A failed `add_test_cases_to_test_plan` batch leaves earlier batches in place.
Report which batches landed before reporting the error.
