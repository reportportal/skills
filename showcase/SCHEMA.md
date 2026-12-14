# Showcase schema

The showcase is a set of small scenarios (a test passes, fails, is skipped,
is retried, ...) that every reporter must reflect the same way in
ReportPortal. Version: see `VERSION` (0.1.0). Bump the minor version when a
scenario is added or its reference changes, the patch version for wording.

| Path | Role |
|---|---|
| `scenarios/<id>.yaml` | One scenario, edited by hand. |
| `compare.yaml` | Which requirement a difference in each compared field breaks. |
| `golden/<service-api>.json` | The expected trees per service-api version, captured from a real server by `scripts/capture_showcase.py --write` and reviewed before they are committed. Never edited by hand. |

`scripts/render_showcase.py` validates all of it against the catalog and the
facts and renders it into `skills/rp-reporter-build/` (`assets/showcase/`,
`references/showcase.md`), where `scripts/check_showcase.py` reads it. Run it
after every change; CI runs it with `--check`.

## A scenario

```yaml
id: failed                     # kebab-case, equal to the file name, never renamed
title: A test fails an assertion
needs: []                      # what the framework must provide (see below); [] = every framework
intent: >-                     # what the test does, for whoever writes it in a framework
  One test logs "showcase: before failure" at level info, then fails ...
reference:                     # what a reporter that follows the catalog sends
  items:
    - key: suite               # unique within the scenario
      name: failed suite
      type: SUITE
      wrapper: true            # a container: not compared, reporters may have more or fewer levels
      children:
        - key: test
          name: failed         # matched without regard to case, spaces, '_', '-' and a leading "test"
          type: STEP
          status: FAILED       # or attempts: [FAILED, FAILED, PASSED] for retries (needs a parent)
          logs:
            - {level: info, message: "showcase: before failure"}
covers: [RPI-STATUS-002]       # requirements this scenario checks; each must have tree in its verify
facts: [RPF-STATUS-003]        # server facts the expected tree depends on
```

`needs` takes: `retries`, `parameters`, `nested-steps`, `hooks`, `parallel`,
`timeouts`, `attachments`, `item-attributes`.

## How the expected trees are made

The reference driver (`scripts/capture_showcase.py`) sends each scenario's
`reference` over `/api/v1` the way the catalog says a reporter should
(retries with `retry` and `retryOf` naming the latest attempt, a status on
every test, no status on containers, ...) and reads back what the server
stored. So the requests come from the catalog and the tree from the server,
not from any existing reporter. The live-probes workflow repeats the capture
on every supported release and fails when a tree changes.

A tree keeps, per scenario: the launch status, execution counters and defect
groups; per compared item its type, hasStats, status, issue group, the number
of visible items with its name, the statuses of all attempts, and its logs.
IDs, times, paths and identity values (codeRef, testCaseId, uniqueId) are not
kept.

## Where the tests live

Not here. The test code of each framework lives in its reporter's repository,
in `conformance/`, with a `showcase.json` manifest (format in
`skills/rp-reporter-build/references/showcase.md`).
