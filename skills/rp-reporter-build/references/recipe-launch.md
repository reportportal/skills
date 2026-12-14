# Recipe: settings, launch, append, rerun

Implements RPI-CFG-001 to RPI-CFG-006, RPI-LAUNCH-001 to RPI-LAUNCH-006 and
RPI-RERUN-001 to RPI-RERUN-003. Full text: requirements-cfg.md,
requirements-launch.md, requirements-rerun.md. Server facts: RPF-CFG-*,
RPF-LAUNCH-*, RPF-RERUN-* in facts.md.

The request shapes in all recipes are language-neutral. Paths are relative
to the endpoint (`https://rp.example.com`); `{project}` is the project
setting, URL-encoded. Times are shown as ISO-8601 UTC with milliseconds, the
form the reportportal/skills probes send; keep the format your client already
uses (precision: the divergence note of RPI-ASYNC-004). Fields not shown are
optional or outside the catalog.

## Settings

1. Load the sources you have in the order file < environment < explicit
   argument (RPI-CFG-002); give every connection setting an environment
   source.
2. Before the first request, check endpoint, project and credential; when
   one is missing send nothing and name the missing one in the message
   (RPI-CFG-001).
3. Normalise the endpoint: strip a trailing slash, append `/api/v1` or
   `/api/v2` yourself (RPI-CFG-003). Do not ask the user for the API path.
4. Put the project into the path exactly as given, URL-encoded (RPI-CFG-005).
   Document it as the project key from 26.1 and where to find it: the API
   returns it as `projectKey`, for example in `GET /api/v1/users` (RPI-CFG-006,
   RPF-CFG-002).
5. When you rename an option, keep the old name as an alias that warns in
   every spelling your parser accepts and names the new one (RPI-CFG-004).

**Common mistakes**

- Requiring `/api/v1` in the endpoint (client-javascript, RPI-CFG-003) or
  stripping it inconsistently.
- Slugifying or rewriting the project (RPI-CFG-005). Case does not matter:
  the server lower-cases it (RPF-CFG-001).
- Help text that says "project name" (goRP, agent-go-ginkgo,
  agent-python-pytest: RPI-CFG-006); on 26.1 only the key works
  (RPF-CFG-002).
- Reading 404 as "wrong project": a normal user gets 403 for an unknown or
  foreign project, only an administrator 404 (RPF-CFG-003); a bad key gets
  401 with a different body (RPF-HTTP-001).
- A missing-setting message that lists all settings without naming the
  missing one (agent-go-ginkgo's environment path: partial on RPI-CFG-001).
- A deprecated flag that warns in the `--x` spelling and not in `-x`
  (goRP: RPI-CFG-004).

## Start the launch

```
POST /api/v2/{project}/launch          (or /api/v1)
{
  "name": "<non-blank; cut to the limit, recipe-attributes-limits.md>",
  "startTime": "2026-12-14T10:00:00.000Z",
  "description": "<optional>",
  "attributes": [
    {"key": "agent", "value": "<reporter name>|<version>", "system": true},
    {"key": "build", "value": "1234"}
  ],
  "uuid": "<optional client-generated UUID>"
}
→ 2xx {"id": "<launch UUID>", ...}
```

- Name and start time are always set; a blank name from the user or a
  setting (including one of spaces only) is replaced by a default or refused
  (RPI-LAUNCH-001, RPF-LAUNCH-001).
- Use the `id` of the response as the launch UUID in every later request
  (RPI-LAUNCH-001, RPF-LAUNCH-002), also when you sent a `uuid`.
- System attributes and the usage event: recipe-attributes-limits.md and
  recipe-finalization.md.
- A CLI or agent makes the UUID available to the next pipeline step as a
  documented line or file (RPI-LAUNCH-005), for example the bare UUID as the
  only line on stdout of a start command.

## Finish the launch

```
PUT /api/v2/{project}/launch/{launchUuid}/finish
{"endTime": "2026-12-14T10:05:00.000Z"}
```

Leave `status` out: the server then computes it, FAILED as soon as a root
item is anything but PASSED, INFO or WARN (RPF-STATUS-005). Send one only
when the user sets it explicitly, or STOPPED on the give-up path
(RPI-STATUS-008, RPI-FIN-004); a status in the request replaces the computed
one.

Exactly one finish, with `endTime`, after the finishes of all items and after
the logs were delivered (RPI-LAUNCH-002, RPI-LOG-005). The end time is not
earlier than the start (RPI-ASYNC-004).

**Common mistakes**

- Sending PASSED, or a status the reporter computed, by default: a run whose
  only non-pass is a skipped test then shows PASSED where the server would
  compute FAILED (goRP, RPI-STATUS-008, confirmed).
- Finishing with items still open: the server closes them with the launch's
  end time and its own status choice (RPF-LAUNCH-004), so their real results
  are lost.
- A second finish: refused with 406 on `/api/v1`, answered 2xx and discarded
  on `/api/v2` (RPF-LAUNCH-003).
- An end time before the start: 406 on v1; on v2 the finish is parked and the
  launch stays IN_PROGRESS (RPF-ASYNC-005).

## Report into an existing launch (append)

A CLI or agent SHOULD offer a setting that takes a launch UUID
(RPI-LAUNCH-006). With it set:

```
GET /api/v1/{project}/launch/uuid/{launchUuid}
→ 200: go on, send items with this launchUuid
→ 404: stop with an error that names the UUID; send nothing
```

- Look the launch up exactly once, before the first item, in every command or
  hook that reports a whole run or a stream; no polling, no retry on 404
  (RPI-LAUNCH-004). A single-request CLI command does not look up; offer the
  lookup as its own command or flag.
- Never start and never finish or stop that launch: not at the end, not in
  the interrupt handler, not on the give-up path (RPI-LAUNCH-003). Finish
  only the items you started.

**Common mistakes**

- Sending items blindly: on `/api/v2` items of an unknown launch are answered
  2xx and dropped later without any error (RPF-ASYNC-007).
- The interrupt or STOPPED path still finishing the given launch
  (RPI-LAUNCH-003; check the FIN paths too).
- Sending the usage event when appending (RPI-STAT-001 says none).

## Rerun (optional)

Offering rerun is optional (RPI-RERUN-003). When you do:

```
POST /api/v2/{project}/launch
{"name": "<same name>", "startTime": "...", "rerun": true, "rerunOf": "<launch UUID, optional>"}
→ 2xx {"id": "<UUID to use for this run>"}
→ 404 LAUNCH_NOT_FOUND: report the error, report nothing
```

- Use the `id` of the response (RPI-RERUN-001). Which UUID it is depends on
  the API and on whether you sent a `uuid` (RPF-RERUN-002): never assume the
  one you generated.
- On 404, surface the error and do not fall back to a plain start
  (RPI-RERUN-002). Up to service-api 5.15.7 a `/api/v2` rerun with an unknown
  `rerunOf` is not answered 404 at all and fails later (RPF-RERUN-003): there
  is no client-side way to detect it on those versions except a lookup by
  UUID before the start, which you may add as an explicit option.
- Items of a rerun are matched to the old ones by test case hash
  (RPF-RERUN-004), so stable identity (recipe-items.md) is what makes rerun
  useful. A rerun start is not safe to replay automatically (RPI-HTTP-004).

## Verify

Fake-server unit tests (verification.md):

- each of endpoint, project, key missing → zero requests, the message names
  it; precedence of the sources you have;
- an endpoint with and without a trailing slash → the same request URLs; a
  project with upper case and a character that needs encoding → the path
  carries it unchanged, encoded;
- in one dedicated test the fake answers start-launch with an `id` different
  from the `uuid` sent (as a rerun does, RPF-RERUN-002) → every later request
  uses that `id`;
- exactly one finish-launch, after the last item finish and the last log;
- append: one GET, no start, no finish on normal end, interrupt and give-up;
  404 → error naming the UUID and no further request;
- rerun: `rerun` and `rerunOf` on the wire, the response `id` used, 404 →
  error and no second start.

Showcase: see "What is compared" in showcase.md; whatever is not listed there needs the unit tests and the audit. At spec 0.1.0 every scenario checks `launch.finished`
(RPI-LAUNCH-002).
