# Plan: foundation, mapping, requirements, settings

Write the plan as a short document in the conversation (or a file the user
asks for) and get the user's agreement before writing code. It has four
parts.

## 1. Foundation: an existing client or your own HTTP layer

The catalog's layer rule decides how the result is
judged: an agent or CLI that relies on its client library for a client-level
mechanism (HTTP retries, timeouts, log batching, multipart building,
truncation) is `inherited` and judged in the client's own audit; one that
implements the mechanism itself is judged on its own code. So:

- **Use the client of the language when there is one**, at a pinned version,
  and read what that version really offers before relying on it.
- **Re-implement a mechanism only when the client lacks it**, and then
  implement it to the full requirement; your code is what the audit reads.
- **Write your own HTTP layer** only when there is no client for the
  language. Then every `client` requirement applies to you as well
  (RPI-HTTP-001, -002, -003, -005, -006, RPI-LOG-003, -004, -007, -008,
  RPI-LIMIT-002; RPI-HTTP-004 applies to agents anyway).

What the catalog records about the existing clients (from the divergence
notes, with their confidence; check the version you pin, the notes cite
commits and pull requests):

| Client | Recorded strengths | Recorded gaps to cover in your layer |
|---|---|---|
| client-java | Truncation of names with options (RPI-LIMIT-001); launch UUID option with creation skip (RPI-LAUNCH-003); a join mechanism for parallel processes and its timeout (RPI-PAR-001, RPI-PAR-002); a reporting timeout (RPI-FIN-002); sends the usage event itself (RPI-STAT-001) | Retries a finish 10 times on 406 and reads `/api/info` at start: hidden waits (RPI-ASYNC-002, RPI-ITEM-002); `substring` can split a surrogate pair (RPI-LIMIT-002); item descriptions up to 65536 pass (RPI-LIMIT-005) |
| client-Python | `truncate_fields` on by default (RPI-LIMIT-001); log batches of 20 (RPI-LOG-003); sends the usage event itself | `len()` counts code points (RPI-LIMIT-002, unverified); sync client does not retry unless configured, async retry wraps every request (RPI-HTTP-003, RPI-HTTP-004, the latter unverified); no interpreter attribute (RPI-ATTR-003) |
| client-javascript | Request timeout 30 s; axios-retry with backoff (RPI-HTTP-002, RPI-HTTP-003) | Endpoint must contain `/api/v1` (RPI-CFG-003); no log batching (RPI-LOG-003); no name or attribute truncation in the sources read (RPI-LIMIT-001, RPI-LIMIT-004); retries every method, log POSTs included (RPI-HTTP-004); sends `retry_of` (RPI-RETRY-002); inverted `skippedIsNotIssue` (RPI-STATUS-004); its own analytics switch and the server's instance ID in the event (RPI-STAT-002, RPI-STAT-003) |
| client-dotnet | Not compared in the catalog | Audit it with `rp-reporter-audit` before you rely on it |
| goRP `pkg/gorp` | Truncation, attribute cap and hashed IDs as functions (RPI-LIMIT-001, -003, -006); opt-in retries limited to safe requests (RPI-HTTP-003, RPI-HTTP-004); log batching with per-entry results (RPI-LOG-003, RPI-LOG-008); one error type (RPI-HTTP-005); a status parser (RPI-STATUS-006); a usage-event call the caller makes (RPI-STAT-001) | Several of these arrived in pull requests after release v5.3.0 (the divergences of RPI-LIMIT-001, RPI-LOG-007, RPI-LOG-003 say which); the timeout can be changed only by injecting an HTTP client (RPI-HTTP-002); the CLI of the same repository does not call the limit functions (RPI-LIMIT-001, RPI-LIMIT-007) |

Do not copy a client's behaviour from this table into a different design
without reading the requirement: the table is a starting point for reading
the client's code, not a verdict.

## 2. The mapping table

One row per framework event from the recon inventory. Fill every column; a
blank cell is an open question.

| Framework event | Request | Parent | Item type | hasStats | Status at finish | Issue | Identity | Logs |
|---|---|---|---|---|---|---|---|---|
| run start | start launch (or lookup when appending) | - | - | - | - | - | - | - |
| file / class / describe start | start item | launch or container | SUITE or TEST | true | omitted: the server computes it (RPI-STATUS-008) | - | codeRef | - |
| test start | start item | its container | STEP | true | from the outcome; a STEP with subtests: derived from its children, never PASSED by default | see skipped | codeRef, testCaseId, optional uniqueId, parameters | output |
| test passed / failed / skipped | finish item | - | - | - | PASSED / FAILED / SKIPPED | none / To Investigate by default / per skipped-issue setting | - | failure message and trace at error level before the finish |
| test timed out | finish item | - | - | - | INTERRUPTED | - | - | the timeout message |
| expected failure / unexpected success | finish item | - | - | - | decide with the user; the catalog leaves it open (recipe-status-retry.md) | - | - | the reason |
| teardown failure after the test's outcome | finish item once, after the last event; or an AFTER_* item | - | AFTER_* if separate | - | the test keeps FAILED (RPI-STATUS-002); a failure after PASSED stays visible (RPI-ITEM-005) | - | - | the teardown error |
| test that never gets an outcome event (not an interrupt) | finish item | - | - | - | with children: derived (RPI-STATUS-008); else INTERRUPTED when its unit ended, otherwise FAILED; never PASSED | - | - | what is known |
| container without an end event | finish item when the next event leaves it, or at run end | - | - | - | omitted (RPI-STATUS-008) | - | - | - |
| retry attempt start | start item with retry, retryOf | same parent | STEP | true | from the outcome | - | same name and uniqueId as the attempt before | - |
| named step | start and finish item | the test | STEP | false | from the step | - | - | step output |
| setup / teardown hook | start and finish item (if reported) | its scope | BEFORE_* / AFTER_* | (not counted) | from the hook; a BEFORE_SUITE / AFTER_SUITE too, with or without children, never omitted (RPI-STATUS-008) | - | - | hook output |
| compile or setup failure | start and finish item | the unit it broke | not fixed by the catalog (the unit's suite, or an item under it) | - | FAILED, sent also when it is a suite (RPI-STATUS-008) | - | - | the error output |
| run end | flush logs, finish open items, finish launch | - | - | - | omitted unless the user sets one (RPI-STATUS-008) | - | - | - |
| interrupt | finish open items innermost first, finish launch | - | - | - | INTERRUPTED | - | - | - |

The defaults in the table come from RPI-ITEM-003, -004, -005, -006,
RPI-STATUS-002, -003, -005, -008, RPI-RETRY-001, -002, RPI-LOG-006 and
RPI-FIN-003; the recipes give the request shapes. Which status a container
gets when you omit it is RPF-STATUS-002 (allowed for containers only).

## 3. The requirement list

Start from the index (requirements.md). Keep the rows whose `Applies to`
contains one of your kinds and whose capability you have, then sort them:
MUST first, then proposed (at their target level), then SHOULD and MAY.

At catalog 0.9.0 the MUSTs are as follows; re-derive the list from the index
when the catalog version there differs.

- **client** (13 always, 16 with every capability): RPI-ASYNC-001, -003; RPI-CFG-005; RPI-HTTP-001;
  RPI-ITEM-001; RPI-LAUNCH-001; RPI-LIMIT-001, -003; RPI-LOG-001, -002, -004,
  -005; RPI-STATUS-001; with a capability: RPI-LAUNCH-003 (append),
  RPI-RERUN-001 (rerun), RPI-RETRY-002 (retries).
- **cli** and **agent** (the same list: 22 always, 28 with every capability): RPI-ASYNC-001, -003, -004;
  RPI-ATTR-001, -002; RPI-CFG-001, -005; RPI-FIN-001; RPI-ID-003;
  RPI-ITEM-001, -002; RPI-LAUNCH-001, -002; RPI-LIMIT-001, -003, -007;
  RPI-LOG-001, -002, -005; RPI-STATUS-001, -002, -003; with a capability:
  RPI-LAUNCH-003 (append), RPI-RERUN-001 (rerun), RPI-RETRY-001, -002, -003,
  -004 (retries).
- An agent or CLI with its own HTTP layer or multipart builder adds the client
  requirements of section 1 (RPI-HTTP-001, -002, -003, -005, -006,
  RPI-LOG-003, -004, -007, -008, RPI-LIMIT-002) at their own levels; of these, RPI-HTTP-001 and RPI-LOG-004
  are MUSTs.

For every proposed or SHOULD entry you will not meet, write one line with the
reason, for the hand-over.

## 4. Settings

The catalog fixes the meaning of these settings and, for a few, the name.
Where no name is fixed, follow the convention of the language's client and
document it; names are not unified across reporters today (the divergences of
RPI-CFG-002 and RPI-LAUNCH-003 list them).

| Setting | Rule | Requirement |
|---|---|---|
| endpoint | the server base URL (`https://rp.example.com`); the reporter adds `/api/v1` or `/api/v2`; a trailing slash is accepted | RPI-CFG-003 |
| project | sent unchanged, URL-encoded; documented as the project key from 26.1 and where to find it | RPI-CFG-005, RPI-CFG-006 |
| API key | sent as a bearer token; never printed | RPI-HTTP-001 |
| all three | refused before any request when missing, naming the missing one | RPI-CFG-001 |
| precedence | explicit argument > environment variable > config file; every connection setting has an environment source | RPI-CFG-002 |
| launch name, description, attributes | non-blank name with a default; attributes without empty values | RPI-LAUNCH-001, RPI-ATTR-001 |
| existing launch UUID | reports into that launch, never starts or finishes it | RPI-LAUNCH-006, RPI-LAUNCH-003, RPI-LAUNCH-004 |
| print launch UUID | a documented line or file | RPI-LAUNCH-005 |
| rerun, rerunOf | optional feature | RPI-RERUN-003, RPI-RERUN-001 |
| skipped issue | named "skipped issue" in your style, true = a skip is an issue, default true | RPI-STATUS-003, RPI-STATUS-004 |
| HTTP timeout, retries | finite, documented, changeable | RPI-HTTP-002, RPI-HTTP-003 |
| finalization deadline | finite default, configurable | RPI-FIN-002 |
| usage statistics | off when `AGENT_NO_ANALYTICS` is set | RPI-STAT-002 |
| renamed options | old name kept as a warning alias for one major version | RPI-CFG-004 |

Names the catalog has recorded, from the divergence notes of the
requirements named in each cell (read in source at the commits they cite;
"not recorded" means the catalog has no note, not that the name is free).
Read the client you pin, when you can, before copying a name:

| Language | Connection settings | Existing launch | Skipped issue | Other |
|---|---|---|---|---|
| Java (client-java) | `rp.*` properties; environment = the property in upper case with underscores, `RP_API_KEY` for `rp.api.key` (RPI-CFG-002) | `rp.launch.uuid` (RPI-LAUNCH-003) | `rp.skipped.issue` (RPI-STATUS-004) | `rp.reporting.timeout` (RPI-FIN-002) |
| Python (client-Python, agent-python-pytest) | not recorded | `launch_uuid` / `rp_launch_id` (RPI-LAUNCH-003) | `is_skipped_an_issue` / `rp_is_skipped_an_issue` (RPI-STATUS-004) | not recorded |
| JavaScript (client-javascript, agent-js-playwright) | a config object; the client reads no environment for them (RPI-CFG-002) | `launchId` / `RP_LAUNCH_ID` (RPI-LAUNCH-003) | `skippedIssue` (agent), `skippedIsNotIssue` (client, inverted: RPI-STATUS-004) | `REPORTPORTAL_CLIENT_JS_NO_ANALYTICS` (RPI-STAT-002) |
| Go (goRP CLI) | `GORP_API_KEY`, `GORP_HOST`, `GORP_PROJECT` (RPI-CFG-002) | `--launch-uuid` / `LAUNCH_UUID` (RPI-LAUNCH-003) | `--skipped-issue` (RPI-STATUS-003) | - |
| Go (agent-go-ginkgo) | `RP_API_KEY`, `RP_ENDPOINT` (RPI-CFG-002) | not recorded | `rp.skipped.issue` / `RP_SKIPPED_ISSUE` (RPI-STATUS-003) | `RP_FINALIZE_TIMEOUT` (RPI-FIN-002) |

Where the language's column says "not recorded" and you cannot read the
client, pick names in its style, document them and say in the hand-over that
they were not checked against the client. `AGENT_NO_ANALYTICS` (RPI-STAT-002)
and the skipped-issue family (RPI-STATUS-004) are the only names the catalog
asks for across languages.

Anything else (launch mode, extra log options) is outside the catalog: choose
it with the user and say that no requirement covers it.
