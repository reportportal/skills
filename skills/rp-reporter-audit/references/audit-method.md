# Audit method: where to look

Use this when orienting in an unfamiliar reporter. Paths are typical, not
guaranteed; confirm with a search before citing.

## Evidence format

Each evidence item has a `kind`, a `role` (`supports` or `gap`) and:

- **code**: `location` = `path:line` or `path:start-end` at the pinned commit,
  `quote` = the verbatim decisive text there (at most five lines), `detail` = what it
  shows. The checker verifies that the quote is in the cited lines.
- **search**: `detail` = the exact command, the directory and the hit count,
  for example `rg -n "NOT_ISSUE" src/ → 0 hits`. This is the only valid
  evidence for "missing". Report every hit, not only the ones you expected.
- **doc**: a README or docs passage, when the requirement is about
  documentation or naming.
- **inherited** / **dependency**: the client and version the behaviour comes
  from; `location` = `<module>@<version> <path>:<line>`, for example
  `github.com/reportportal/goRP/v5@v5.3.0 pkg/gorp/client.go:35`.
- **probe**: an offline run on a scratch copy; `detail` = the command and the
  relevant output.

When the commit is published, a GitHub link is
`https://github.com/<owner>/<repo>/blob/<sha>/<path>#L<a>-L<b>`; for a local,
unpublished commit, keep plain paths and set `commit_published: false`.

## Per language

### Java (client-java, agent-java-*)

- Configuration: `ListenerParameters`, `ListenerProperty`,
  `PropertiesLoader` in client-java; agents read `reportportal.properties`
  through it. Env variables map `RP_X_Y` → `rp.x.y`.
- Lifecycle: `ReportPortal.newLaunch`, `LaunchImpl` (`start`, `finish`,
  `startTestItem`, `finishTestItem`).
- Agents: the framework listener class (`*Listener`, `*Extension`,
  `*Reporter`), usually one large file; tree mapping in `ItemTreeUtils` or
  the listener itself.
- HTTP: `ReportPortalClient` (Retrofit), `RetryWithDelay`, `ClientUtils`.

### JavaScript / TypeScript (client-javascript, agent-js-*)

- Configuration: `src/commons/config.ts`, `src/models` in the client; agents
  receive a config object from the framework config file.
- Lifecycle: `report-portal-client.ts` (`startLaunch`, `finishLaunch`,
  `startTestItem`, `finishTestItem`, `sendLog`).
- Agents: `src/reporter.ts` or `src/index.ts`; the framework's reporter hooks.
- HTTP: `src/rest.ts` (axios, axios-retry).

### Python (client-Python, agent-python-*)

- Configuration: agents read `pytest.ini` / `behave.ini` / Robot variables
  (`rp_*` names); the `config` module of `pytest_reportportal`.
- Lifecycle: the `client` module of `reportportal_client` (`RPClient`, `start_launch`,
  `start_test_item`, ...), async variants under `aio/`.
- HTTP: `requests` session with urllib3 `Retry`, `aiohttp` for async.
- An agent without client-Python (standard library only): HTTP in
  `urllib.request` or `http.client`; read its `logging` setup (see the
  warnings probe above). For unittest, the hooks are `TestResult` methods
  (`startTestRun`/`stopTestRun`, `startTest`/`stopTest`, `addSuccess`,
  `addFailure`, `addError`, `addSkip`, `addSubTest`, `addExpectedFailure`,
  `addUnexpectedSuccess`); class and module fixture errors arrive as
  `addError` on an `_ErrorHolder` without `startTest`.

### .NET (client-dotnet / commons-net, agent-net-*)

- Configuration: `ReportPortal.json` + env `ReportPortal_*`; `Shared` library
  `Configuration`.
- Lifecycle: `LaunchReporter`, `TestReporter`.

### Go (goRP, agent-go-*)

- The files depend on the client version: list the directory first and cite
  only what is there at the pinned commit. In goRP `pkg/gorp/`, the v2
  reporting calls are in `reporting_client.go`; log batching, retries,
  limits and typed errors arrive with newer releases and may be absent.
- goRP CLI: `main.go` (global flags, `GORP_*`, `~/.gorp`), and in
  `internal/commands/`: `report.go` and `reporter.go` (the `test2json`
  stream → item mapping), `report_steps.go` (the atomic commands), the append
  command, `util.go` (attribute parsing). Judge every command family.
- Agents (agent-go-ginkgo): settings from `reportportal.properties` and
  `RP_*`; in-process framework hooks plus, often, a wrapper binary under
  `cmd/` that runs the test runner — the wrapper owns signals, finalization
  and the launch.
- Client source of an agent: `$(go env GOMODCACHE)/github.com/reportportal/goRP/v5@<version>`
  after `go mod download`.
- `go test -json` emits no per-test event for a timeout or a panic: only the
  package `fail`. To check how a stream reporter handles timeouts, panics,
  packages without tests and build failures, capture real streams with toy
  packages on a scratch copy (an offline probe).

## Standard offline fault probes

Run these when you probe (SKILL.md, "Offline probes"), against a loopback
mock server, on each entry point. They are the ones `rp-reporter-build`
asks a reporter's own unit tests to cover; a probe that contradicts the code
reading is evidence of kind `probe` with `role: gap`.

| Fault the mock answers with | What to look for | Requirement |
|---|---|---|
| no answer at all (accepts the connection, never replies) | the call ends within the HTTP timeout; the end of run within the finalization deadline | RPI-HTTP-002, RPI-FIN-002 |
| 5xx, a dropped connection, 429 with `Retry-After` | retries within a bound, only for safe requests | RPI-HTTP-003, RPI-HTTP-004 |
| 404 on the lookup of a given launch, or LAUNCH_NOT_FOUND on a rerun start | fails at once naming the launch; no new launch | RPI-LAUNCH-004, RPI-RERUN-002 |
| a 2xx answer that is not JSON (HTML with status 200) on start launch, start item, log batch | an agent's tests keep running and keep their exit code (RPI-FIN-006, judged); whether it is the reporter's own error type: record in the note, not a verdict | RPI-FIN-006 |
| a 201 log batch with one entry without id | the entry is reported | RPI-LOG-008 |
| connection refused from the start | an agent's tests run and keep their exit code | RPI-FIN-006 |

**Do the warnings reach the console?** Run one of these probes with the
reporter's default logging, as a user would (no test harness capturing the
output), and check that its warning or error appears on stderr. RPI-FIN-002
says in its statement that the reporter "says so in its output": a warning
that never appears is a gap in that clause (the statement ranks above
how_to_check). RPI-FIN-006 ("caught and logged") and RPI-LOG-008 (a returned
error or a callback also passes) are judged by their how_to_check; for them
record what the probe showed in the note, not as a verdict. In Python, a handler that the reporter puts on the root logger turns
off `logging.lastResort`, so its own records can vanish.

## Searches that pay off

| Topic | Search for |
|---|---|
| analytics | `google-analytics`, `mp/collect`, `NO_ANALYTICS`, `measurement_id` |
| system attributes | `system: true`, `isSystem`, `"agent"` |
| retries of tests | `retry`, `retryOf`, `retry_of` |
| skipped issue | `NOT_ISSUE`, `skipped`, `noDefect`, `ND001` |
| limits | `1024`, `256`, `65536`, `truncat` |
| log batching | `batch`, `multipart`, `json_request_part` |
| HTTP retries | `retry`, `backoff`, `429`, `503` |
| signals | `SIGINT`, `SIGTERM`, `shutdown hook`, `process.on(` |
| append to launch | `LAUNCH_UUID`, `launch.uuid`, `launchId` |
| rerun | `rerun`, `rerunOf` |
| timestamps | `/api/info`, `microsecond`, `startTime` |

## Judging common cases

- **Behaviour behind an option that is off by default**: `pass` if the
  requirement only asks for support; `partial` if it asks for a default.
- **Behaviour in a dependency you cannot read**: `unknown`, naming the
  dependency and version.
- **Tests exist but code does not match them**: judge the code; mention the
  tests.
- **A deliberate deviation documented by the maintainers**: still the verdict
  the catalog implies, plus `catalog_feedback` quoting their reason.
