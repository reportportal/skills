# Showcase schema

The showcase is a set of small scenarios (a test passes, fails, is skipped,
is retried, ...) that every reporter must reflect the same way in
ReportPortal. Version: see `VERSION` (0.3.0). Bump the minor version when a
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
covers: [RPI-STATUS-002]       # requirements this scenario checks; each must have tree in its verify;
                               # [] keeps a scenario that judges nothing yet out of the summary
facts: [RPF-STATUS-003]        # server facts the expected tree depends on
compare:                       # optional: this scenario's own rules on top of compare.yaml
  items.test.status: RPI-STATUS-005   # items.<key>.<field> for one item, item.<field> or launch.<field> for all
  launch.executions: null             # null: reported, never fails (the catalog leaves the outcome open)
  launch.status: {requirement: RPI-STATUS-005, except: [PASSED]}   # for these observed values the
                                      # rule of compare.yaml applies (a PASSED is a plain wrong status)
```

`needs` takes: `retries`, `parameters`, `nested-steps`, `hooks`, `parallel`,
`timeouts`, `attachments`, `item-attributes`. A reporter's manifest says which
of these it `provides`: what its framework can do, or what the reporter itself
offers to the tests (an agent's step or attach helper), since the reporter is
what the scenario checks.

More fields of a reference item, each compared only where a scenario uses it:

| Field | Meaning |
|---|---|
| `type: BEFORE_METHOD` (any `BEFORE_*`/`AFTER_*`) | A hook. Found among the hooks of its family (`BEFORE_` or `AFTER_`) that have the reference status: the exact type, else the reference name, else any; then among hooks of the exact type or name whatever their status; else by name among all items (a hook sent as a STEP). A passing hook of another type (a `BEFORE_SUITE`) is never taken for the failed one. A different hook type of the family is reported, not judged. |
| `hasStats: false` | A nested step (RPI-ITEM-004); its children are sent with `hasStats: false` too (RPF-ITEM-007). |
| `parameters: [{key, value}]` | An instance of a parametrized test. Found by its parameter values (the reference values among the stored ones; quotes around a value are ignored), else by its name followed by the values, else as the n-th item with the test's name (the order of the reference instances). The tree keeps the parameters sorted (the server does not keep their order); the values are compared, the keys only reported. |
| `length: 2000` | The test name is `name`, a space and `x` up to this many characters, over the item name limit (RPF-LIMIT-002). The driver cuts it to 1024 with a trailing `...` (RPI-LIMIT-001); the tree keeps `nameLength`, the stored length in UTF-16 units. Found by the slug of `name` (anything may come before it, such as `tests/test_x.py::`) followed by at least 64 `x` and at most 16 more letters or digits (a hash marker; punctuation such as `...` or brackets is ignored). A test named just `name` does not match. |
| `logs: [{level, message, file: {name, content}}]` | A log with a text attachment, sent as a multipart log (RPI-LOG-004). The tree keeps the stored file's name, content type, size and sha256, read from `/api/v1/data/<project>/<id>`. |

And of the scenario's `reference`:

| Field | Meaning |
|---|---|
| `launch: {attributes: {count: 300, long: 600}}` | The run starts the launch with the attributes `showcase-1` ... `showcase-<count>`, value `value-<n>`, except `showcase-1` whose value is `long` times `x`. The tree keeps how many of them the server returns and the length of the longest value; the check compares bounds (1 to 256 kept, no value over 512), not the driver's count. |
| `either: [hook, test]` | The outcome may show on any of these items (RPI-ITEM-005: on the failed hook or on the test it broke). The tree keeps `either.failed` (one of them is FAILED) and `either.logs` (their error logs); the check needs one FAILED and the expected error logged on one of them. |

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
launch. Observed on service-api 6.0.0, no fact yet: the launch read-back
(list, by id, by UUID) does not return system attributes, so no tree shows it.

Every compared field is mapped to a requirement whose `verify` includes `tree`,
or to null. When the server refuses what a reporter sent, the item or the
launch is missing (`item.missing`, `launch.missing`); long-names maps that to
RPI-LIMIT-001 and many-attributes to RPI-LIMIT-003. The stored name length and
the number of kept attributes stay informational, because reporters may cut
shorter than the server.

Observed on service-api 5.15.7 and 5.14.0: the attachment read-back has no
file name (6.0.0 returns it), so on those versions the trees keep
`file.name: null` and only size, sha256 and content type are compared.

## New scenarios and older servers

`golden/<service-api>.json` of a version that cannot be captured locally may
lack the newest scenarios. The checker reports such a scenario `no_expected`
(exit 2) and `capture_showcase.py` without `--write` lists it and exits 2,
which the live-probes workflow treats as a warning, but only when no other
scenario differs (a difference exits 1); store the capture of that
version with `--write`, which keeps the scenarios it already has. The newest
golden covers every scenario (a unit test checks it), and
`tests/fixtures/showcase-readback-<service-api>.json` (`--record`) holds the
read-backs it was made from, which the unit tests replay and mutate.
The live-probes workflow keeps both for every release in its artifact
(`showcase-<release>.json`, `showcase-readback-<release>.json`), so a new
scenario's trees can be taken from the run of its pull request when no
server of that release is at hand: add only the new scenario to the golden
and the fixture, unchanged.

## Where the tests live

Not here. The test code of each framework lives in its reporter's repository,
in `conformance/`, with a `showcase.json` manifest (format in
`skills/rp-reporter-build/references/showcase.md`).
