# Recipe: async (v2) semantics and HTTP transport

Implements RPI-ASYNC-001 to RPI-ASYNC-005 and RPI-HTTP-001 to RPI-HTTP-006.
Full text: requirements-async.md, requirements-http.md. Server facts:
RPF-ASYNC-*, RPF-HTTP-* in facts.md.

Request shapes: paths are relative to the endpoint (`https://rp.example.com`)
and `{project}` is the project setting, URL-encoded; times are ISO-8601 UTC
with milliseconds, as the reportportal/skills probes send (keep your client's
format; precision: the divergence note of RPI-ASYNC-004); fields not shown
are optional or outside the catalog.

## v1 and v2: what a 2xx means

The reporting calls exist under `/api/v1` and `/api/v2`. The catalog does
not prescribe one; it requires the reporter to work correctly on what it
uses. The difference that matters:

| | `/api/v1` | `/api/v2` |
|---|---|---|
| start response | after the entity was saved (RPF-ASYNC-001) | after the request was validated and queued; nothing stored yet (RPF-ASYNC-001) |
| request-model errors (missing fields, lengths, statuses, blank attribute values) | 400 | 400 as well, before queueing |
| handler errors (time order, unknown parent or launch, finish not allowed, retry rules) | 4xx to the client | 2xx to the client, then retried or parked and not applied (RPF-ASYNC-002, RPF-ASYNC-004, RPF-ASYNC-005, RPF-ASYNC-007) |
| `launchUuid` on finish-item and logs | ignored on finish-item (RPF-ASYNC-003) | required, 400 without it (RPF-ASYNC-003) |

Consequences for the design:

- On `/api/v2` the client never learns about ordering, time or parent
  mistakes: the data is silently lost. The invariants below must hold by
  construction and be proved by unit tests against a fake server.
- A debugging aid, not a requirement: running a scenario once against
  `/api/v1` on a sandbox turns those silent drops into visible 4xx answers
  (RPF-ASYNC-004, RPF-ASYNC-005).

**Which one for a new reporter.** A suggestion of this skill, not a catalog
rule, and only as far as the facts reach:

- Building on a client: use what that client uses; the choice is the
  client's, and so is its audit.
- Writing your own HTTP layer: prefer `/api/v1` unless the user has a
  reason for `/api/v2`. On v1 a time-order mistake comes back as a 406 that
  the reporter can show to the user (RPF-ASYNC-004, RPF-ASYNC-005); on v2 it
  is answered 2xx and parked, and so is a request for an unknown launch or
  parent (RPF-ASYNC-002, RPF-ASYNC-007), so the unit-test invariants are the
  only protection there. On v1 a log for an unknown launch gets 404
  (RPF-LOG-001); what v1 answers for a start or finish under an unknown
  launch or parent is not a fact yet (verification.md, gaps).
- What v1 does not give either: a log's 2xx does not prove the log was
  stored (RPF-ASYNC-008), and a start answers only after the entity was saved
  (RPF-ASYNC-001), so each request waits for the database.
- The request bodies in these recipes are the same under both prefixes
  (the examples show `/api/v2`); what the server requires differs for
  `launchUuid` on finish-item and on log entries (required on v2, optional on
  v1: RPF-ASYNC-003, RPF-LOG-001). Send it always, with the item's own launch
  (from 6.0.0 a different one is refused on v1, RPF-LOG-001).
- The facts say nothing about throughput or server load on either path. If
  the user picks v2 for speed, that is their decision; record it in the plan
  and make the invariants below part of the unit tests from the start.

## Invariants

- Reference launches, parents and items by UUID only: the `id` of a start
  response or a `uuid` you generated and sent. Never resolve a numeric
  database ID during reporting; on v2 it does not exist yet (RPI-ASYNC-001).
- `launchUuid` in every finish-item request (RPI-ASYNC-003) and every log
  entry (RPI-LOG-001).
- Times (RPI-ASYNC-004): an item does not start before its parent or, for a
  root item, before the launch; an end is not before its own start; equal
  times are allowed (RPF-ASYNC-004). Take all times from one clock, or clamp
  times from framework events into the parent's window. A reporter that
  replays recorded times knows the earliest time before it starts the launch
  (or raises earlier item times to the launch start) and ends the launch at
  the latest time seen in the input. An item end before its start is not
  checked by the server and stores a negative duration (RPF-ASYNC-006).
- A 2xx is acceptance only: no reading back, polling or sleeping inside a
  reporting call of a client or CLI (RPI-ASYNC-002). A wait a feature needs
  is an explicit option of the caller.
- A CLI that converts an event stream sends the requests in input order and
  returns only after every one was answered, with every error reaching the
  exit code; no background queue that outlives the command (RPI-ASYNC-005).

**Common mistakes**

- Child times computed from a duration, or rounded to seconds while the
  parent has milliseconds (RPI-ASYNC-004 Fail clause).
- Replaying `go test -json` times unclamped: parallel packages interleave out
  of time order (goRP, RPI-ASYNC-004).
- Reading `/api/info` or retrying a finish in a loop as a hidden wait
  (client-java, client-javascript: RPI-ASYNC-002).
- Fire-and-forget goroutines, promises or threads not joined before exit
  (RPI-ASYNC-005).

## HTTP layer (client kind, or an agent or CLI that has its own)

- **Auth:** `Authorization: Bearer <API key or access token>` on every
  request, set in one place (RPI-HTTP-001, RPF-HTTP-001). A failed token gets
  401 with an `{"error": "invalid_token", ...}` body, not the usual error JSON
  (RPF-HTTP-001).
- **Timeout:** finite by default and changeable through a documented option
  (RPI-HTTP-002). Recorded defaults of other clients: 30 s (client-javascript,
  goRP), 10 s connect and read (client-Python).
- **Retries** (RPI-HTTP-003): on a network error, a timeout, 429 or 5xx; a
  bounded number of attempts with growing pauses and jitter; honour
  `Retry-After`; stop when the caller cancels. Never on any other 4xx.
- **What may be retried** (RPI-HTTP-004): GET, PUT, DELETE, and a start of a
  launch or item that carries a client-generated `uuid` (the server's unique
  constraint stops a second entity, RPF-HTTP-004). Not a start without
  `uuid`, not a start with `rerun`, never a log, batch or attachment request,
  also when the log entries carry a uuid (RPF-HTTP-003). Generate the uuid
  once and reuse it across attempts; use a standard UUID string
  (RPF-LIMIT-010). Note that a replayed start whose first copy was stored
  does not return the existing entity: it fails in the database, with a
  status the facts have not traced on v1 and a parked message on v2
  (RPF-HTTP-004). Decide with the user how to treat an error on a replayed
  start (for example, go on with the uuid you sent), and check or probe it
  before relying on it.
- **Errors:** one error type with the HTTP status, the server's `errorCode`
  and `message` when the body has them, and the request; 401 bodies and
  non-JSON answers (a proxy's HTML page) use the same type (RPI-HTTP-005,
  RPF-HTTP-002). Callers can then tell 404 LAUNCH_NOT_FOUND from a
  server outage without parsing text. A proxy or login page can also answer
  200 with HTML: a success answer whose body is not the expected JSON is the
  same error, not a parse exception that escapes into the framework
  (RPI-FIN-006).
- **Generated clients:** keep the upstream OpenAPI document unchanged and
  make generator workarounds in a scripted, documented preprocessing step;
  report API description bugs upstream (RPI-HTTP-006).

**Common mistakes**

- Retrying every method, log POSTs included (client-javascript,
  RPI-HTTP-004), or replaying log batches with a uuid per entry
  (agent-go-ginkgo): logs are stored twice.
- A fixed-delay loop on every error, 4xx included (RPI-HTTP-003 Fail).
- `Retry-After` ignored or a wait that cannot be cancelled (agent-go-ginkgo,
  RPI-HTTP-003 partial).
- A timeout that can be changed only by injecting an HTTP client
  (goRP, RPI-HTTP-002 partial).
- A bare status code or a generic exception that drops the body
  (RPI-HTTP-005).

## Verify

Fake-server unit tests: every request has the bearer header; a server that
accepts the connection and never answers fails the call within the
configured timeout; 503, 429 with `Retry-After`, and a dropped connection are
retried within the bound, 400, 401, 403 and 404 are not; a start with a
client uuid is replayed with the same uuid, a start without uuid, a rerun
start and a log batch are not; a canceled context stops the wait; the error
value carries status, errorCode and message for a JSON error and for an HTML
body (also one with status 200); the recorder checks the order and time invariants above for every
recorded run, including the abnormal streams from recon.

Showcase: see "What is compared" in showcase.md; whatever is not listed there needs the unit tests and the audit. A broken invariant often shows up there only indirectly,
as a `missing` item or an unfinished launch.
