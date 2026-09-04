# ReportPortal TMS mechanics for manual runs

Behaviour the input schemas do not tell you. Tool names are as exposed by the
ReportPortal MCP server 2.x; some clients prefix them with a server namespace.

## Object model

```
milestone → test plan → manual launch → executions
test folder (tree) → test case
```

A manual launch is created from a test plan and holds one **execution** per
included case. The execution is what carries the status, the comment, and the
attachments; the test case in the library is untouched by the run.

## Finding runs

`get_manual_launches` filters:

| Filter | Use |
|---|---|
| `filter-cnt-name` | Name substring |
| `filter-eq-testPlanId` | All runs of one plan |
| `filter-eq-completion` | Finished vs unfinished; omit for all |
| `filter-in-itemStatus` | Runs containing executions in given statuses |
| `filter-gt-startTime` / `filter-lt-endTime` | RFC3339 or Unix epoch |
| `filter-has-compositeAttribute` | `key1:value1,key2:value2` |

Plus `limit` (default 50) and `offset`.

## Creating a launch

`create_manual_launch` requires `name`, `startTime`, `test-plan-id`, and a
non-empty `test-case-ids`.

- `startTime` is ISO-8601 with milliseconds: `2026-07-29T11:59:04.221Z`.
- `attributes` are `{ key, value }` objects where **`value` is required and
  `key` is optional** — a tag-style attribute is a value with an empty key. This
  is the opposite of test case attributes, which are key-only with no value.
- The case IDs come from the plan; nothing stops you passing IDs that are not in
  it, which would make the run's scope diverge from the plan it claims to
  execute.

`add_test_cases_to_manual_launch` takes `launchId` and `test-case-ids` and adds
executions to a running launch. There is no counterpart that removes them.

## Executions

`get_manual_launch_executions` requires `launchId` and offers `filter-cnt-name`
(test case name substring), `filter-in-attributeKey` (tags, comma-separated),
`filter-in-priority`, `limit` (default 50), and `offset`.

**There is no status filter.** Everything about progress — how many are left,
what failed, what nobody has touched — comes from reading the whole list and
counting client-side. Page until a page comes back shorter than the limit.

The response carries the execution ID. It is not the test case ID, and passing
one where the other belongs either fails or writes to the wrong execution.

## Updating an execution

`update_manual_launch_execution` requires `launchId`, `testCaseExecutionId`, and
`status` (`IN_PROGRESS`, `PASSED`, `FAILED`, `SKIPPED`). `executionComment` is
optional and holds `comment` and `attachments`.

Each attachment item requires `fileName`, and carries either:

- `id` of a previously uploaded attachment, with `fileType` and `fileSize`; or
- `content` — base64 file bytes, uploaded automatically; type and size inferred.

Never both in one item.

A status update overwrites the previous one with no history and no undo. There
is no bulk update: one call per execution.

## What the API does not offer

- Closing, finishing, or deleting a manual launch — done in the UI.
- Removing an execution from a launch.
- Assigning an execution to a tester.
- Filtering executions by status.
- Linking a failed execution to a bug tracker ticket — put the ticket key in the
  comment.
- Execution history: the previous status of an execution is gone once
  overwritten.

## Failure handling

Common causes: a test case ID passed where `testCaseExecutionId` was expected, a
`startTime` without milliseconds or timezone, an attachment item carrying both
`id` and `content`, an attribute without a `value`, and an empty
`test-case-ids`.

When a sequence of updates fails partway, say which executions were already
written. Re-running the whole sequence is safe only if every intended status is
still correct.
