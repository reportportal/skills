# ReportPortal TMS mechanics

Behaviour of the TMS tools that their input schemas do not tell you. Tool names
are as exposed by the ReportPortal MCP server 2.x; some clients prefix them with
a server namespace.

## Project scope

`projectKey` is accepted by every TMS tool. Resolve it once and pass it
consistently — mixing a default project with an explicit one inside a single
task creates cases in the wrong place, and there is no move-between-projects
operation to repair it.

## Object model

```
milestone → test plan → manual launch → executions
test folder (tree) → test case
```

Test cases live in the folder tree and are pulled into test plans and manual
launches by ID. A case therefore always needs a folder, and never belongs to a
plan directly.

## create_test_case

Required: `name`, `test-folder-id`. Everything else is optional.

`test-case-type` selects the scenario shape and defaults to `text`:

| Type | Fields used | Fields rejected |
|---|---|---|
| `text` | `instructions`, `expected-result` | `steps` must be omitted |
| `steps` | `steps[]` (at least one, each needs `instructions`) | — |

`steps[].expected-result` is optional per step, but a step without any
observable outcome anywhere in the case makes it unverifiable.

`attributes` are **key-only** tags — `[{ "key": "regression" }]`. There is no
value half, unlike launch attributes elsewhere in ReportPortal. Unknown keys are
created in the project automatically and silently, so a typo becomes a permanent
entry in the project's tag vocabulary. Read the existing keys first with
`get_test_cases_by_filter` and reuse them.

`requirements` is an array of plain strings; each gets a generated ID.

`priority` enum: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`, `BLOCKER`, `UNSPECIFIED`.

There is no batch create. N cases means N calls.

## update_test_case

Required: `testCaseId`. Only the fields you send are changed.

Two traps:

- **Scenario fields need `test-case-type`.** Sending `instructions`,
  `expected-result`, `preconditions`, `requirements`, or `steps` without
  `test-case-type` leaves the scenario untouched and the call still succeeds.
  When the type is `steps`, `steps` itself may be omitted to change only the
  other scenario fields.
- **Empty array clears.** `"attributes": []` and `"requirements": []` wipe the
  existing values; omitting the field preserves them. Adding one tag means
  sending the complete intended list.

`test-folder-id` moves the case into another folder.

## Finding things

| Need | Call | Notes |
|---|---|---|
| Cases in a folder | `get_test_cases_by_filter` + `filter-eq-testFolderId` | The reliable way to sample conventions |
| Case by name | `get_test_cases_by_filter` + `filter-cnt-name` | Substring match on the name only |
| Case by ID | `get_test_cases_by_filter` + `filter-eq-id` | |
| Cases by tag | `get_test_cases_by_filter` + `filter-has-attributeKey` | Comma-separated list of keys |
| Cases by priority | `get_test_cases_by_filter` + `filter-in-priority` | Array of enum values |
| Folder by name | `get_test_folders_by_filter` + `filter-cnt-name` | Substring match |
| Child folders | `get_test_folders_by_filter` + `filter-eq-parentId` | Walk the tree level by level |

Pagination is `limit` (default 50) and `offset` (default 0) on both. When a
result set fills the limit exactly, assume more exist and page until a short
page comes back — otherwise a duplicate check silently inspects only the first
50 cases.

**Search covers names only.** Descriptions, steps, and expected results are not
searchable, so name-based duplicate detection is a heuristic. For a thorough
check, page through the target folder and compare intent.

## Deletion

`delete_test_case` and `delete_folder` are irreversible and have no undo in the
TMS UI. Require an explicit list of IDs confirmed by the user, and never derive
that list from a fuzzy name match.

## Operations the API does not currently offer

Do not attempt workarounds; tell the user to do these in the ReportPortal UI:

- Renaming, moving, or editing a test folder (create and delete only).
- Copying or cloning a test case.
- Bulk creation or bulk update of test cases.
- Searching by description, steps, or expected result.
- Linking a TMS test case to an automated test item.

## Failure handling

A failed call mid-batch leaves everything before it committed. Never silently
retry the whole batch: report the IDs already created, then decide with the user
whether to resume from the failure point.

Common causes: a `test-folder-id` that does not exist or belongs to another
project, `steps` sent together with `test-case-type: "text"`, an empty `steps`
array, an attribute key that is blank or whitespace-only, and a priority value
that is not in the enum.
