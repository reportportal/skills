# ReportPortal TMS mechanics for auditing

Behaviour the input schemas do not tell you. Tool names are as exposed by the
ReportPortal MCP server 2.x; some clients prefix them with a server namespace.

Everything in this file concerns reading. This skill does not call the mutating
tools at all.

## Object model

```
milestone → test plan → manual launch → executions
test folder (tree) → test case
```

Test cases live in the folder tree. Test plans and manual launches reference
cases by ID, so a case can be in use far from the folder it sits in.

## Reading the library

| Need | Call | Notes |
|---|---|---|
| Root folders | `get_test_folders_by_filter` | No parent filter |
| Child folders | `get_test_folders_by_filter` + `filter-eq-parentId` | One level per call |
| Folder by name | `get_test_folders_by_filter` + `filter-cnt-name` | Substring, name only |
| Cases in a folder | `get_test_cases_by_filter` + `filter-eq-testFolderId` | The backbone of an audit |
| Cases by tag | `get_test_cases_by_filter` + `filter-has-attributeKey` | Comma-separated keys |
| Cases by priority | `get_test_cases_by_filter` + `filter-in-priority` | Array of enum values |
| Case by name | `get_test_cases_by_filter` + `filter-cnt-name` | Substring, name only |
| Case by ID | `get_test_cases_by_filter` + `filter-eq-id` | |
| Milestones and their plans | `get_milestones_by_filter` | Plans arrive nested, see below |
| Cases in a plan | `get_test_cases_for_test_plan` | Requires the plan ID |
| Launches for a plan | `get_manual_launches` + `filter-eq-testPlanId` | Whether a plan was run |

`priority` values: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`, `BLOCKER`,
`UNSPECIFIED`. `attributes` are key-only tags, with no value half.

## Pagination is where audits go wrong

Every list endpoint defaults to `limit` 50 and `offset` 0. A full page means
more data probably exists; keep paging until a page comes back shorter than the
limit.

Counts, distributions, and duplicate reports computed from a single page are
wrong in a way the reader cannot detect. When you did stop early on purpose,
say so in the report.

## Search covers names only

Descriptions, preconditions, steps, and expected results are not searchable.
Anything that depends on case content — duplicate confirmation, quality review,
coverage questions — means paging through the folder and reading the cases.

## Milestones carry their test plans

`get_milestones_by_filter` returns each milestone with a nested `testPlans`
array: plan `id`, `name`, `displayId`, and `executionStatistic` with the number
of cases in the plan. That is the only route to a list of test plans, and it
makes the case → plans index buildable. Plans with a zero count can be skipped.

## What the API cannot answer

- Which cases changed recently, or who changed them.
- Whether anything outside TMS — a bookmark, a script, a dashboard — points at a
  folder or case ID.
- Whether a case still matches how the product behaves today.

Say so explicitly rather than leaving the reader to assume the audit covered it.

## Failure handling

Read calls fail mostly on a `filter-eq-testFolderId` or plan ID that does not
exist or belongs to another project, and on a priority value outside the enum.
Report a partial inventory as partial; never fill the gap with an estimate.
