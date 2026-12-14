# Recon: what the framework emits

Do this before the plan. The output is an event inventory and a capability
list, each line backed by evidence: a documentation link, a source location
of the framework at the version in scope, or a captured event stream.

## How to find the evidence

1. Read the framework's reporter or listener API (the interface other
   reporters implement: JUnit, TAP, JSON or HTML reporters bundled with it)
   and the existing ReportPortal agent for a sibling framework in the same
   language, if there is one. Read them for event names, not as a model of
   correct behaviour (see the divergences in the requirement files).
2. Capture real events. Write a throwaway test suite in a scratch directory
   that exercises every outcome below, run it with a minimal listener that
   only prints the events with their timestamps, worker or process id and
   payload, and keep the output. A stream format (`go test -json`, a JUnit XML
   file, a TAP stream) is captured as it is. This is the only reliable source
   for what arrives when a run is cut short.
3. Run the throwaway suite also with: a timeout that hits a running test, a
   crash or panic inside a test, a failing global setup, a compile or
   collection error, an interrupt (SIGINT) in the middle, and the parallel
   mode. Record which events stop arriving in each case. When the framework
   has no such feature (no timeout, no parallel mode), record "not
   available" with the evidence (no option in its help or documentation).

Never capture in the user's real project, and never point the throwaway
listener at a ReportPortal server.

## Inventory checklist

For each line write: the event or hook name, when it fires, what data it
carries (name, location, parameters, duration, failure message, stack trace,
attempt number), and whether it fires in every case listed above.

| Topic | Questions | Catalog areas it feeds |
|---|---|---|
| Run lifecycle | Is there a run start and a run end hook? Does the end hook run on failure, on interrupt, on timeout? Can it be async and is it awaited before exit? | LAUNCH, FIN |
| Containers | Which levels exist (file, module, class, describe, package, feature)? Are their start and end events paired? | ITEM |
| Tests | What is one test (the unit the framework counts)? Can a test contain tests (subtests)? | ITEM, STATUS |
| Outcomes | Which outcomes exist: passed, failed, errored, skipped at run time, pending, disabled, filtered out, expected failure, flaky, timed out, interrupted? Is there an outcome nobody documents (an "invalid" state, an unknown action)? | STATUS |
| Never run | Are deselected or pending tests reported at all, and with which event? | STATUS (RPI-STATUS-007) |
| Timeouts | Per test, per suite, per run? Does a timed-out test get its own outcome, or does the unit just end with tests open? | STATUS (RPI-STATUS-005), ITEM (RPI-ITEM-002) |
| Retries | Does the framework re-run failed tests inside one run? What tells attempt 2 from attempt 1 (an attempt index, a second start event with the same id)? Are repetitions that are not retries possible (`-count=N`, repeat-N-times)? | RETRY |
| Parameters | Parametrized or table-driven tests: are argument names and values available, or only a generated name? | ID (RPI-ID-004) |
| Nested steps | Named steps inside a test (step blocks, actions, `By()`)? Do they have their own outcome? | ITEM (RPI-ITEM-004) |
| Hooks and fixtures | Setup and teardown per test, class, suite, session: observable as their own events? What happens to tests when one fails? | ITEM (RPI-ITEM-005, RPI-ITEM-006) |
| Output | How are stdout, stderr and logger output captured, and attributed to which test? Is the failure message separate from the output? Is there a stack trace? Are attachments (screenshots, files) part of the model? | LOG |
| Identity | Is there a stable test location (file, class, function, line)? Is there a place for an explicit test case ID (annotation, tag, label)? | ID |
| Labels | Tags, labels, markers that could become attributes? Can they be empty? | ATTR |
| Times | Which clock do event times come from? Can events arrive out of time order (parallel packages interleaved)? | ASYNC (RPI-ASYNC-004) |
| Parallel | Worker threads or worker processes? Who starts the workers, is there a coordinator process, and can it run code after all workers end? Shards on several machines? | PAR |
| Process model | Does the reporter run inside the test process, as a wrapper around it, or after it on a result file? Who receives SIGINT and SIGTERM? | FIN |

## Capabilities

Decide each one from the inventory, using the definitions in the index
(requirements.md, section "Capabilities"). A capability the subject lacks
makes its requirements not applicable, so write down the evidence either way.

| Capability | Yes when | Typical evidence |
|---|---|---|
| `retries` | the framework re-runs a failed test inside one run (client or CLI: it can start an item as a retry) | a retry option, an attempt index in the test event |
| `parameters` | test instances carry their own arguments | a parametrize API, table entries |
| `nested-steps` | a test can contain named steps that are not counted as tests | a step API |
| `hooks` | setup and teardown are observable | before/after events |
| `parallel` | tests run in several worker processes of one run | a workers option |
| `timeouts` | the framework stops a test, or a unit with tests still open, on a time limit | a timeout option, the captured stream of a timeout |
| `append` | the reporter will have a setting to report into an existing launch (RPI-LAUNCH-006 asks a CLI or agent for it) | your plan |
| `rerun` | the reporter will have rerun settings (optional, RPI-RERUN-003) | your plan |

`append` and `rerun` are properties of the reporter you are going to write,
so they are decisions of the plan; the other six are properties of the
framework, or of an API your agent will offer to the tests (a step helper
gives `nested-steps` to a framework without steps; say so in the plan).

The showcase manifest has its own `provides` list (showcase.md); fill it
from the same inventory, but do not mix the two vocabularies.

## Output of this step

- the event inventory table, with the evidence for each line;
- the captured streams or event logs of the abnormal runs, kept as test
  fixtures for step 5 (a stream CLI replays them in its unit tests);
- the capability list, each with yes or no and the evidence;
- open questions for the user (a framework behaviour you could not
  establish), instead of assumptions.
