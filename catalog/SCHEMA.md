# Requirement catalog schema

Catalog version: see `VERSION` (0.8.1, draft); bump it with every change to the requirements. v0.2 and v0.3 apply the feedback of two rounds of calibration
audits (goRP as client + CLI, agent-go-ginkgo as agent + wrapper CLI).

The catalog is the single source of truth for what a ReportPortal reporter
(client library, CLI or test-framework agent) must do. `rp-reporter-build` reads
it as "what to implement", `rp-reporter-audit` reads it as "what to check".
The YAML files are edited by hand. The markdown inside the skills is generated from them by
`scripts/render_catalog.py`; never edit the generated files.

One YAML file per area in `catalog/requirements/<area>.yaml`, each a list of entries:

```yaml
- id: RPI-LIMIT-001            # RPI-<AREA>-NNN, stable forever (see "Ids")
  title: Truncate item names to the server limit before sending
  level: MUST                  # MUST | SHOULD | MAY  (RFC 2119 meaning)
  class: server-enforced       # server-enforced | uniform-convention | proposed
  target_level: null           # only for class=proposed: the level it will get once signed off
  applies_to: [client, cli, agent]   # the kinds that are judged (see "Kinds")
  capability: null             # null, or the capability it depends on (see "Capabilities")
  server: all                  # all | ">=26.1" | "<26.1"  (see "Server ranges")
  verify: [static, tree]       # static | wire | tree | manual (how a conformance check proves it)
  statement: >-                # the normative sentence(s)
    ...
  rationale: >-                # why; what breaks without it
    ...
  how_to_check: >-             # for the auditor: where to look, what counts as pass / partial / fail
    ...
  evidence:                    # sources that establish the requirement
    - ref: service-api ValidationConstraints.java
      url: https://github.com/reportportal/service-api/blob/<sha-or-branch>/...
  divergences:                 # known places where existing reporters differ today
    - repo: client-javascript
      note: ...
      confidence: confirmed | read-in-source | unverified
  facts: [RPF-LIMIT-002, RPF-ASYNC-001]   # optional: server facts the entry relies on (see "Server facts")
  issue: null                  # upstream issue URL when one exists
  status: draft                # draft | reviewed | retired
```

## Ids

- An id never changes and is never reused. Entries are not renumbered, also when the order in a
  file no longer follows the numbers.
- A new entry gets the next free number of its area.
- An entry that is removed stays in the file with `status: retired` and all its fields, and its
  `rationale` says which entry replaces it. Retired entries are not rendered.
- When one entry is split, the original keeps its id and the narrower meaning; the part that
  moved gets a new id and says in its `rationale` where it came from.

## Levels and classes

- `class: proposed` (reporters disagree today) may not be `MUST`: give it `level: SHOULD`
  and the intended level in `target_level`, until a maintainer of each language signs off.
- `server-enforced` = the server rejects, drops or mis-stores data otherwise. These may be MUST now.
- `uniform-convention` = every maintained reporter already does it the same way.
- One id, one level. A statement uses only the keyword of its own level (plus MAY for a
  permission). A MUST and a SHOULD about the same subject are two entries; a recommendation that
  is not worth an entry is written as a plain sentence ("recommended; recorded, not judged").
- Every MUST needs at least one `evidence` entry. Unverified claims stay in `divergences`
  with `confidence: unverified`, never in `statement`.

## Statement and how_to_check

- Precedence, the same as in the audit skill: the statement; then a Pass / Partial / Fail clause
  of `how_to_check` that names the case; then the general rules of this file and of the skill.
  A clause may not lower a verdict for something the statement does not ask, nor allow what the
  statement forbids: when the two disagree, the statement wins and the mismatch is a catalog bug
  to report.
- Verdicts: `pass`, `partial`, `fail`, `not_applicable`, `inherited`.
  - `partial`: the statement is met on some entry points, paths or platforms and not on others.
    Where `how_to_check` names a Partial case, that definition is used; elsewhere partial needs a
    note that says which side passes and which fails. Partial on a MUST is still a finding.
    A path that works on some platforms only (a Windows fallback that cannot forward a signal)
    is partial, also when the limitation is documented.
  - `not_applicable`: the subject's kind is not in `applies_to`, it lacks the capability, or
    `how_to_check` says so. The absence of an optional feature is never a failure by itself;
    where the catalog expects the feature, exactly one entry says so (for example
    RPI-LAUNCH-006) and the entries about its behaviour are not applicable.
  - `inherited`: see "Kinds", the layer rule.

## Kinds (`applies_to`)

- `client`: a library that sends the requests and knows no test framework.
- `agent`: an integration with one test framework (hooks, listeners, plugins).
- `cli`: a binary the user or a pipeline runs. Three shapes of command occur, and
  `how_to_check` names them where they are judged differently:
  - a *single-request command* sends one request per process (start one item, send one log);
  - a *stream command* turns a stream of test events (`go test -json`, a result file) into a
    whole run;
  - a *wrapper command* runs the test command as a child process and reports around it.
- A repository can have several kinds and is judged for each: goRP is `client` + `cli`; an agent
  repository that ships a launcher binary (agent-go-ginkgo with `ginkgo-rp`) is `agent` + `cli`,
  and the cli-only entries (RPI-FIN-005, RPI-ASYNC-002, RPI-ASYNC-005) are judged for that binary.
- **Several entry points, one verdict.** An entry point is a command family of a CLI, the hooks
  of an agent, a wrapper binary or the API of a library. A requirement is judged on every entry
  point it covers, and the entry gets one verdict, never one per kind: pass when every entry point
  passes, fail when every one fails, partial otherwise, with a note that names each side.
  - An entry point that never sends what the requirement is about (a command that sends no
    uniqueId) is out of scope for it, not a passing side. When no entry point sends it, the
    requirement is not applicable.
  - A library that offers a function (a truncation, a parser) passes its own side and does not
    cover the CLI of the same repository: a CLI that does not call it fails its side, and the two
    give partial.
  - Several input sources of one setting (file, environment, flags) are combined the same way.
  - A requirement that applies to `cli` only is judged, in an agent repository, on the wrapper
    binary alone.
  - A `how_to_check` clause that names a mixed case decides it (RPI-ATTR-001: one source that lets
    an empty value through is a Fail whatever the other sources do).
- **Layer rule.** `applies_to` names the layer that normally owns a mechanism. A client library is
  never failed for agent behaviour (framework hooks, tree mapping, signals). For a client-only
  entry, an agent or CLI gets `inherited` when it relies on its client library (judge it in that
  library's audit). When it implements the mechanism itself (its own retry loop, batcher,
  truncation or HTTP timeout, because its client has none), that implementation is judged and
  gets a normal verdict. When both layers have code for it, the code that runs on the reporting
  path is judged.

## Capabilities

A subject declares its capabilities. For an agent a capability is a property of the test
framework, or of an API the agent itself offers to the tests (a step or attach helper: an agent
that adds named steps to a framework without them has `nested-steps`). For a client library or CLI it is the tool's own: what its calls, commands and flags
can report. A CLI command that replays the event stream of a framework (`go test -json`) also has
the capabilities of that framework, as far as the stream shows them. A requirement whose
capability the subject lacks is `not_applicable`, not failed.

| Value | The subject has it when | Used by |
|---|---|---|
| `retries` | the framework can run a failed test again inside one run (client/CLI: it can start an item as a retry) | RPI-RETRY-001..004 |
| `parameters` | tests can be parametrized or table-driven, each instance with its own arguments (client/CLI: it can send parameters on a start-item request, or it replays a stream in which test instances carry arguments) | RPI-ID-004 |
| `nested-steps` | a test can contain named steps that are not counted as tests (client/CLI: it can start an item with hasStats false) | RPI-ITEM-004 |
| `hooks` | the framework has setup/teardown hooks or fixtures that the agent can observe | RPI-ITEM-005 |
| `parallel` | the framework runs tests in several worker processes of one run | RPI-PAR-001, RPI-PAR-002 |
| `timeouts` | the framework can stop a test, or a unit with tests still open, because of a time limit (CLI: it replays the stream of such a framework; a client library, and a CLI with single-request commands only, do not have it) | RPI-STATUS-005 |
| `append` | the reporter has a setting or call that reports into an existing launch by UUID. A CLI or agent SHOULD have it (RPI-LAUNCH-006); a client library with separate start-launch and start-item calls always has it | RPI-LAUNCH-003, RPI-LAUNCH-004 |
| `rerun` | the reporter has rerun / rerunOf settings. Optional (RPI-RERUN-003); a client library has it when its start-launch request carries both fields | RPI-RERUN-001, RPI-RERUN-002 |

Removed in v0.2, because no requirement used them: `bdd` (the BDD mapping is not compared yet,
see the divergence of RPI-ITEM-003), `attachments` (RPI-LOG-004 and RPI-LOG-008 apply to every client),
`data-driven` (the same thing as `parameters`) and `skip` (the skip requirements apply to every
reporter; `how_to_check` says when an outcome does not exist). A value comes back together with
the first requirement that needs it.

## Server ranges (`server`)

- One numbering: **product releases** of ReportPortal (5.x, 23.x, 24.x, 25.x, 26.x), never the
  version of the service-api image. Known pairs, from `docker-compose.yml` of
  reportportal/reportportal at the release tags: 25.1 ships service-api 5.14.0, 26.0.9 ships
  5.15.7, 26.1 ships 6.0.0.
- The field is coarse: `all`, or one bound such as `">=26.1"` or `"<26.1"`. Server behaviour that
  differs by version ("from service-api 5.15.2") goes into a cited fact and the text (see "Server
  facts"); what a reporter was seen doing goes into a divergence note.
- A static audit judges a requirement whatever its range: reporters seldom state which servers
  they support and have no version switch. A wire or tree audit against a server outside the
  range records `not_applicable`.

## Server facts (`facts`)

- Optional: a list of fact IDs (`RPF-<AREA>-NNN`) from `facts/server/*.yaml` (format:
  `facts/SCHEMA.md`). Every cited ID must exist and not be retired; `render_catalog.py` checks it.
- The facts are the source of truth for what the server does. A `statement`, `rationale` or
  `how_to_check` that says what the server does (a limit, an error code, what is stored or
  dropped) cites the fact it relies on here, and when a fact changes the requirements that cite it
  are re-read.
- A `server-enforced` MUST may not rest on `unverified` facts only.
- Facts give their range in service-api versions, requirements in product releases: translate
  with `facts/versions.yaml` (5.14.x is the 25.1 line, 5.15.x the 25.2 and 26.0 lines, 6.0.0 is
  26.1), or keep `server: all` and say in the text where the behaviour differs by version.
- The rendered entry lists the cited facts with their titles; the facts themselves are rendered
  into `references/facts.md` of the reporter skills.

## Divergences and confidence

- `confirmed`: observed by running it: a recorded request, a launch read back from a server, or
  the output of a probe (the event stream a framework really emits, what the reporter's binary
  does with an input). A probe confirms only what it showed; the note says what was run.
- `read-in-source`: read in the code or documentation at a pinned commit; the note names it,
  with path:line where an audit established it.
- `unverified`: assumed, reported by someone else or not checked. An audit that settles such a
  note reports it back, and the note is replaced.
- A divergence is not a verdict. It records what an existing reporter does, also when that
  passes the requirement in its own way.
- When an audit answers an `unverified` note about "all" or "other" reporters, the audited
  reporter gets its own note and the rest stays as an `unverified` note about the others.
- Commits in goRP notes. The calibration audits read goRP master `071f451` with the open pull
  requests #33, #43, #48, #49 and #50 applied. A note cites path:line at the published commit the
  file comes from ("PR #43 head dbf5974", "master 071f451"); for a file that several of those
  pull requests change it names them, without a line. agent-go-ginkgo notes cite the published
  commit `41651e9`. Notes that cite an open pull request are refreshed when it is merged.
