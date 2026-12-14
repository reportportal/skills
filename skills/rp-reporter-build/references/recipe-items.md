# Recipe: item tree and test identity

Implements RPI-ITEM-001 to RPI-ITEM-006 and RPI-ID-001 to RPI-ID-004. Full
text: requirements-item.md, requirements-id.md. Server facts: RPF-ITEM-*,
RPF-ID-*, RPF-LIMIT-007 to RPF-LIMIT-009 in facts.md.

Request shapes: paths are relative to the endpoint (`https://rp.example.com`)
and `{project}` is the project setting, URL-encoded; times are ISO-8601 UTC
with milliseconds, as the reportportal/skills probes send (keep your client's
format; precision: the divergence note of RPI-ASYNC-004); fields not shown
are optional or outside the catalog.

## Start an item

```
POST /api/v2/{project}/item                 (a root item)
POST /api/v2/{project}/item/{parentUuid}    (a child)
{
  "name": "<non-blank; cut to the limit>",
  "startTime": "2026-12-14T10:00:01.000Z",
  "type": "STEP",
  "launchUuid": "<launch UUID>",
  "hasStats": true,
  "codeRef": "<stable location, e.g. path/to/file.ext:Class.test_name>",
  "testCaseId": "<derived or explicit, stable>",
  "uniqueId": "<optional; stable for all attempts>",
  "parameters": [{"key": "browser", "value": "firefox"}],
  "attributes": [{"key": "tag", "value": "smoke"}],
  "description": "<optional>",
  "uuid": "<optional client-generated UUID>"
}
→ 2xx {"id": "<item UUID>"}
```

- Name, startTime, launchUuid and type are always set; type is one of the
  fifteen values in RPI-ITEM-001 (RPF-ITEM-001). A blank name from the
  framework (an unnamed test, a stream without a package name) gets a
  fallback name (RPI-ITEM-001).
- A child is started under its parent's UUID only after the parent's start
  was sent (RPI-ITEM-002); its startTime is not before the parent's
  (RPI-ASYNC-004).
- The tree depth is limited (RPF-LIMIT-009); a framework with deep nesting
  (nested describes, subtests of subtests) needs a plan for it.

## Finish an item

```
PUT /api/v2/{project}/item/{itemUuid}
{
  "endTime": "2026-12-14T10:00:02.000Z",
  "status": "PASSED",
  "launchUuid": "<launch UUID>",
  "issue": {"issueType": "NOT_ISSUE"}      (only when the skipped-issue setting says so)
}
```

- `launchUuid` is required on `/api/v2` (RPI-ASYNC-003, RPF-ASYNC-003).
- Status by type (RPF-STATUS-002, RPF-STATUS-005):
  - SUITE, STORY, TEST, SCENARIO, BEFORE_SUITE, AFTER_SUITE: omit it; the
    server computes FAILED when any direct child is not PASSED, INFO or
    WARN, else PASSED (also PASSED with no children, such as a suite whose
    tests were all filtered out). Send one only when the user forces it
    (RPI-STATUS-008).
  - Except an item of these types that stands for an outcome of its own: a
    BEFORE_SUITE / AFTER_SUITE hook reported as its own item, a unit that
    could not run. Send that status, with or without children (a failed
    hook FAILED, also over passing nested steps): the server computes only
    from the children and the failure would disappear (RPF-STATUS-005,
    RPI-STATUS-008, RPI-ITEM-005, RPI-ITEM-006).
  - STEP and the method/class/group/test hooks: always send one, also for a
    STEP that holds STEPs (a test with subtests). For such a parent derive it
    from its children with the server's rule above; never PASSED by default.
  - Statuses of tests: recipe-status-retry.md.
- Every started item is finished, children before their parent, on every path
  including failure, skip and the end of input (RPI-ITEM-002).

## Shape of the tree

| What | Type | hasStats | Requirement |
|---|---|---|---|
| file, class, describe, package, feature | SUITE or TEST | true | RPI-ITEM-003 |
| one test (the unit the framework counts) | STEP | true | RPI-ITEM-003 |
| a test that contains tests (subtests) | STEP holding STEPs; only leaves count | true | RPI-ITEM-003 |
| a named step inside a test | STEP (child of the test) | false | RPI-ITEM-004 |
| setup / teardown reported as an item | BEFORE_* / AFTER_* | (not counted) | RPI-ITEM-005 |
| a unit that could not run (build error, failed global setup) | a FAILED item with the error output as its log | - | RPI-ITEM-006 |

- From service-api 5.15.2 only leaf STEP items with hasStats true count as
  executions (RPF-ITEM-005); before that TEST and SCENARIO leaves counted too
  (RPF-ITEM-006). A tree of TEST leaves therefore loses its counts on an
  upgrade: report tests as STEP.
- Every child of a nested step must also have hasStats false, otherwise 400
  (RPF-ITEM-007).
- A CLI command that starts one item of any type defaults to STEP and shows
  STEP in its documented example of a test case (RPI-ITEM-003).

**Common mistakes**

- Losing the logs of a sub-unit the framework reports only at its end (a
  subtest that has no start event): buffer the output and, when the end
  arrives, start and finish the item then, with the previous boundary as its
  start time, and send the buffered logs to it (RPI-ASYNC-004 for the times).
- Leaving an item open when its outcome never arrives: `go test -json` emits
  no result for a test cut off by `-timeout` or a panic elsewhere, nor for a
  benchmark (goRP: RPI-ITEM-002, confirmed). Finish such items yourself when
  their unit ends, INTERRUPTED (RPI-STATUS-005), never PASSED by assumption.
- Finishing a parent before a child: the server closes the open child with
  the parent's status and end time; a late child finish is then applied but
  the parent's status is not recomputed, so a PASSED parent can sit over a
  FAILED child (RPF-ITEM-002, RPF-ITEM-003, RPF-ITEM-004).
- Retrying a finish on 406 as an ordering guard: the 406 does not mean
  "children open" (client-java divergence of RPI-ITEM-002).
- Reporting steps as ordinary STEP items with statistics, which inflates the
  totals (RPI-ITEM-004).
- A failed hook or a compile error that leaves no FAILED item, so the launch
  looks green (RPI-ITEM-005, RPI-ITEM-006; see goRP's empty-package and
  agent-go-ginkgo's not-run suite divergences).

## Identity

| Field | Rule | Requirement |
|---|---|---|
| codeRef | the test's location from names or repository-relative paths plus the test name; the same on every machine; also on containers that map to code. No fact gives a length limit for codeRef (or says there is none): check or probe it before you bound it, and say that any bound you pick is your choice | RPI-ID-001 |
| testCaseId | stable across runs, different for different tests; derived from codeRef plus parameter values by default; an explicit ID from the user replaces it as is; nothing run-specific | RPI-ID-002 |
| uniqueId | optional (the server generates one, RPF-ID-001); when sent, identical for all attempts of a test under the same parent and free of anything run-specific; at most 1024, shortened with a hash | RPI-ID-003, RPI-LIMIT-007, RPI-LIMIT-006 |
| parameters | one item per instance, each argument as `{key, value}`; key = argument name or position; value = string form | RPI-ID-004 |

- When testCaseId is absent the server derives it from codeRef and the
  parameter values (not keys), or keeps only a hash without codeRef
  (RPF-ID-001). Deriving it yourself the same way keeps it predictable.
- A parameter without a key is a 400 for the whole start; a missing value is
  stored as "NULL" (RPF-ID-002).
- A testCaseId over 1024 is shortened by the server in its own format
  (RPF-LIMIT-008); shorten it yourself with prefix + hash (RPI-LIMIT-006).

**Common mistakes**

- `<file>:<line>` as codeRef with no test name: changes when the file is
  edited (agent-go-ginkgo, RPI-ID-001 partial).
- Absolute paths, temp directories, worker numbers or timestamps in any ID
  (RPI-ID-001, RPI-ID-002, RPI-ID-003).
- A parameter or subtest value put into an ID through the language's default
  string form, which can carry a memory address (Python's
  `<object at 0x7f...>`, Java's `Object@1b6d3586`): run-specific
  (RPI-ID-002).
- A uniqueId that differs between attempts (a counter, a random UUID): the
  server cannot group retries (RPI-ID-003, RPF-RETRY-004).
- No way for the user to give an explicit test case ID when the framework
  has a place for it (agent-go-ginkgo sends it as an attribute instead:
  RPI-ID-002).
- Arguments only in the item name (RPI-ID-004). A stream that carries no
  parameter data may parse `key=value` subtest names (goRP's approach).

## Verify

Fake-server unit tests: every start has the four required fields and a known
type; an unnamed test gets the fallback name; child starts follow parent
starts; finishes are innermost first and every start has a finish, also for
the abnormal streams captured in recon; nested steps and all their children
carry hasStats false; codeRef, testCaseId and uniqueId of the same test are
equal across two runs and across attempts; parameters have keys.

Showcase: see "What is compared" in showcase.md; whatever is not listed there needs the unit tests and the audit. At spec 0.1.0 it compares `item.type`, `item.hasStats`
(RPI-ITEM-003) and `item.missing` (RPI-STATUS-002).
