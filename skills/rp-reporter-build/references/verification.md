# Verification: fake server, showcase, audit

Three stages. Each catches what the one before cannot, and none replaces
another.

| Stage | Proves | Cannot prove |
|---|---|---|
| Unit tests with a fake server | what the reporter sends: fields, order, times, limits, retries, error handling, abnormal runs | what a real server stores |
| Showcase on a sandbox | what the server stored, for the compared fields, per server version | anything not in "What is compared" (showcase.md) |
| `rp-reporter-audit` | every requirement, from the code, with evidence | behaviour on a live server (its verdicts are claims) |

## 1. Unit tests against a fake HTTP server

Use the language's in-process HTTP test server (`httptest`, a local
`http.server`, WireMock, nock or similar) on the loopback interface. Never
point unit tests at a real server, and run them with a clean environment: no
inherited ReportPortal settings or config files, `AGENT_NO_ANALYTICS=1`
unless the test is about statistics.

**The fake** records every request (method, path, headers, parsed body,
multipart parts, arrival order and time) and answers like a server that
accepts the request:

- start launch and start item → 2xx with `{"id": ...}`: the `uuid` of the
  request when it has one (RPF-LAUNCH-002), a fresh UUID otherwise;
- in one dedicated test, a start-launch `id` that differs from the `uuid`
  sent, as a rerun can answer (RPF-RERUN-002), so a reporter that ignores the
  response is caught (RPI-LAUNCH-001, RPI-RERUN-001);
- finish requests → 2xx;
- multipart log → 201 with one result per entry;
- `GET .../launch/uuid/{uuid}` → 200 or 404 as the test needs.

It also offers faults: a 5xx, a 429 with `Retry-After`, a dropped connection,
a request that never gets an answer, a 404 LAUNCH_NOT_FOUND on a rerun start,
a 201 batch in which one entry has no id, a 401 with the `invalid_token` body
(RPF-HTTP-001), an HTML error page.

**The checker** runs over the recording of every test, not only the tests
written for a requirement. On `/api/v2` a real server answers 2xx to most
mistakes and drops the data later (RPF-ASYNC-002, RPF-ASYNC-007), so these
checks are the only place they are caught:

| Invariant | Requirement |
|---|---|
| no request at all when endpoint, project or key is missing | RPI-CFG-001 |
| the project in every path equals the setting, URL-encoded | RPI-CFG-005 |
| bearer header on every request | RPI-HTTP-001 |
| start launch: non-blank name, startTime; later requests use the response `id` | RPI-LAUNCH-001 |
| exactly one finish-launch, after every item finish and every log; none when appending | RPI-LAUNCH-002, RPI-LAUNCH-003, RPI-LOG-005 |
| start item: non-blank name, startTime, launchUuid, a known type | RPI-ITEM-001 |
| a child starts after its parent's start; every start has a finish; parents finish after children | RPI-ITEM-002 |
| times: child start ≥ parent (or launch) start; end ≥ start | RPI-ASYNC-004 |
| launchUuid in every finish-item and every log entry; log time present | RPI-ASYNC-003, RPI-LOG-001 |
| statuses from the list; levels are names | RPI-STATUS-001, RPI-LOG-002 |
| SKIPPED finishes follow the skipped-issue setting | RPI-STATUS-003 |
| finish-launch and finishes of containers with children carry no status unless the user set one; a childless suite hook or unit carries its own (a failed one FAILED); STEP parents carry a derived one | RPI-STATUS-008, RPI-ITEM-005 |
| retries: retry on attempts 2+, retryOf = the previous attempt's UUID, same parent and name, start not earlier than the previous attempt's (strictly later when 5.14 is supported, RPF-RETRY-005), never on a root item | RPI-RETRY-001 to RPI-RETRY-004 |
| uniqueId stable across attempts and runs, ≤ 1024 | RPI-ID-003, RPI-LIMIT-007 |
| no empty attribute value; ≤ 256 attributes; names within limits in UTF-16 | RPI-ATTR-001, RPI-LIMIT-003, RPI-LIMIT-001 |
| `agent` system attribute on every launch start | RPI-ATTR-002 |
| multipart: `json_request_part` is an array; file names equal `file.name` | RPI-LOG-004 |
| no log or batch request repeated; no start without uuid repeated | RPI-HTTP-004 |

**Scenario tests** on top of the checker, one per abnormal case from recon:
a timeout, a crash in a test, a failing global setup, a compile error, an
interrupt, a stream that ends mid-test, an outcome the reporter does not
know, two workers. Replay the streams captured in recon as fixtures where the
reporter reads a stream. The recipes' "Verify" sections list the cases per
area.

## 2. The showcase

Follow the "The showcase" section of SKILL.md. Practical points:

- Run it on each server version the user supports that has expected trees
  (showcase.md lists them). Exit code 2 means there is no expected tree for
  that version: report it, do not count it as a pass.
- Use a fresh run id per attempt (letters and digits only; the checker
  refuses anything else), and `--sandbox --cleanup` once the report
  is read, so the sandbox does not fill up.
- A difference names its requirement and level. MUST differences are bugs to
  fix and re-run; SHOULD differences go to the user. `INFO` differences never
  fail.
- When a difference looks like a server problem rather than the reporter's,
  record the server version, the scenario and the stored values, and say so;
  do not change the reporter to match an unexplained tree.

## 3. The audit

Run `rp-reporter-audit` on the finished code at a fixed commit. It needs a
clean checkout and produces `<repo>.conformance.json` and `.md`. Pass the
showcase report along: it is evidence of kind `tree` for the requirements its
compared fields check.

Fix every MUST that is `fail`, `partial` or `unknown`, then audit again.
`catalog_feedback` entries from the audit go to the user as they are.

## Done

The definition is in SKILL.md, step 6. In short: applicable MUSTs pass in the
audit or are accepted exceptions; the showcase exits 0 on every supported
version with expected trees; the invariants above run in CI; the user has the
list of unmet SHOULD and proposed entries with reasons.
