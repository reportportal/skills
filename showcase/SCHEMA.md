# Showcase schema

The showcase is a set of small scenarios (a test passes, fails, is skipped,
is retried, ...) that every reporter must reflect the same way in
ReportPortal. Version: see `VERSION` (0.2.0). Bump the minor version when a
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
compare:                       # optional: this scenario's own rules on top of compare.yaml
  items.test.status: RPI-STATUS-005   # items.<key>.<field> for one item, item.<field> or launch.<field> for all
  launch.executions: null             # null: reported, never fails (the catalog leaves the outcome open)
```

`needs` takes: `retries`, `parameters`, `nested-steps`, `hooks`, `parallel`,
`timeouts`, `attachments`, `item-attributes`.

More fields of a reference item, each compared only where a scenario uses it:

| Field | Meaning |
|---|---|
| `type: BEFORE_METHOD` (any `BEFORE_*`/`AFTER_*`) | A hook. Found by its type: the exact one, else the same family (a different hook type of the family is reported, not judged), else by name (a hook sent as a STEP). |
| `hasStats: false` | A nested step (RPI-ITEM-004); its children are sent with `hasStats: false` too (RPF-ITEM-007). |
| `parameters: [{key, value}]` | An instance of a parametrized test. Found by its parameter values, else by its name followed by the values. The tree keeps the parameters sorted (the server does not keep their order); the values are compared, the keys only reported. |
| `length: 2000` | The test name is `name`, a space and `x` up to this many characters, over the item name limit (RPF-LIMIT-002). The driver cuts it to 1024 with a trailing `...` (RPI-LIMIT-001); the tree keeps `nameLength`, the stored length in UTF-16 units. Found by the start of its name followed only by `x` (punctuation is ignored, so a `...` marker matches; a marker with letters or digits does not). |
| `logs: [{level, message, file: {name, content}}]` | A log with a text attachment, sent as a multipart log (RPI-LOG-004). The tree keeps the stored file's name, content type, size and sha256, read from `/api/v1/data/<project>/<id>`. |

And of the scenario's `reference`:

| Field | Meaning |
|---|---|
| `launch: {attributes: {count: 300, long: 600}}` | The run starts the launch with the attributes `showcase-1` ... `showcase-<count>`, value `value-<n>`, except `showcase-1` whose value is `long` times `x`. The tree keeps how many of them the server returns and the length of the longest value. |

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
kept. Parameters, name length, attachments and launch attributes are kept only
in the scenarios that ask for them, so the trees of the other scenarios did not
change when they were added.

The driver also sends the system attribute `agent` (RPI-ATTR-002) on every
launch. On service-api 6.0.0 the launch read-back (list, by id, by UUID) does
not return system attributes, so no tree shows it there.

Every compared field is mapped to a requirement whose `verify` includes `tree`,
or to null. Requirements checked only on the wire (RPI-LIMIT-001, RPI-LIMIT-003,
RPI-LIMIT-004, RPI-LOG-004) leave their fields informational; when the server
refuses what a reporter sent, the item or the launch is missing, and that fails.

## New scenarios and older servers

`golden/<service-api>.json` of a version that cannot be captured locally may
lack the newest scenarios. The checker reports such a scenario `no_expected`
(exit 2) and `capture_showcase.py` without `--write` lists it and exits 2,
which the live-probes workflow treats as a warning; store the capture of that
version with `--write`, which keeps the scenarios it already has. The newest
golden covers every scenario (a unit test checks it), and
`tests/fixtures/showcase-readback-<service-api>.json` (`--record`) holds the
read-backs it was made from, which the unit tests replay and mutate.

## Where the tests live

Not here. The test code of each framework lives in its reporter's repository,
in `conformance/`, with a `showcase.json` manifest (format in
`skills/rp-reporter-build/references/showcase.md`).
