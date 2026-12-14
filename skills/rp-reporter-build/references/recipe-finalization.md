# Recipe: end of run, interrupts, parallel workers, usage statistics

Implements RPI-FIN-001 to RPI-FIN-006, RPI-PAR-001, RPI-PAR-002 and
RPI-STAT-001 to RPI-STAT-003. Full text: requirements-fin.md,
requirements-par.md, requirements-stat.md. Server facts: RPF-LAUNCH-003,
RPF-LAUNCH-004, RPF-ITEM-002, RPF-PAR-001 in facts.md.

Request shapes: paths are relative to the endpoint (`https://rp.example.com`)
and `{project}` is the project setting, URL-encoded; times are ISO-8601 UTC
with milliseconds, as the reportportal/skills probes send (keep your client's
format; precision: the divergence note of RPI-ASYNC-004); fields not shown
are optional or outside the catalog.

## Normal end of run

```
on run end:
  finish every item still open, innermost first          (RPI-ITEM-002)
  flush the log batcher and wait for its answers          (RPI-LOG-005)
  PUT launch/{launchUuid}/finish {"endTime": ...}         (RPI-LAUNCH-002; skip when appending, RPI-LAUNCH-003)
  wait for every answer, the finish included              (RPI-FIN-001)
  all of the above bounded by the finalization deadline   (RPI-FIN-002)
  exit
```

- The framework's end hook must block, await or join; frameworks exit as soon
  as their hooks return (RPI-FIN-001).
- The deadline limits the whole wait, has a finite default and is
  configurable; when it runs out, say so and let the process exit
  (RPI-FIN-002). A wait bounded only by the per-request HTTP timeout grows
  with the number of requests left and does not count.
- An agent does not fail tests or change the exit code because reporting
  failed; it logs the problem. A strict mode may be offered as an option
  (RPI-FIN-006). A CLI whose only job is reporting exits non-zero instead.

## Interrupt

```
on SIGINT / SIGTERM / broken input (first time):
  finish open items INTERRUPTED, innermost first          (RPI-FIN-003)
  flush logs, finish the launch normally                  (unless appending, RPI-LAUNCH-003)
  exit: a stream CLI non-zero (RPI-FIN-003); a wrapper with the child's code
        or 128 + signal (RPI-FIN-005); an agent leaves the exit code to the
        framework (RPI-FIN-006)
on give-up (the tests never ran, finalization failed or passed its deadline,
          or a second interrupt):
  one last attempt: PUT launch/{launchUuid}/finish {"endTime": ..., "status": "STOPPED"}   (RPI-FIN-004)
  exit
```

- "Open items" includes containers: the catalog asks for INTERRUPTED on
  every item still open (RPI-FIN-003), and RPI-STATUS-008 leaves this path
  to RPI-FIN-003. Containers that were already finished keep what they got.
- For a reporter that reads a stream, input that ends while items are open
  is an interrupt, also on a clean end of file: finish them INTERRUPTED and
  exit non-zero (RPI-FIN-003).
- STOPPED is only for the give-up path, never for the first interrupt
  (RPI-FIN-004).
- The catalog accepts "a stop or a finish with status STOPPED" for
  RPI-FIN-004. The finish shape above uses the launch UUID. The stop calls in
  the reportportal/skills scripts address the launch by the numeric `id` of a
  launch listing, which a reporter must not need (RPI-ASYNC-001); whether the
  stop endpoint takes a UUID is not in the facts, so check or probe it before
  using it.
- If the server is left to close open items, it gives them the launch's (or
  parent's) end time and a status of its choosing (RPF-LAUNCH-004,
  RPF-ITEM-002); finishing them yourself keeps their own times.

### A wrapper CLI

A CLI that runs the tests as a child process passes SIGINT and SIGTERM on to
it, waits for it, finalizes, and exits with the child's exit code (or 128 +
signal); with its own process group it also passes on terminal stop and
continue (RPI-FIN-005). A platform where it cannot forward signals is partial
even when documented (agent-go-ginkgo on Windows).

**Common mistakes**

- A clean EOF in the middle of a test taken as a complete run: launch PASSED,
  exit 0 (goRP, RPI-FIN-003, confirmed).
- An interrupt path with no deadline (goRP's `context.WithoutCancel`,
  RPI-FIN-002).
- A give-up path that only logs a warning and leaves the launch IN_PROGRESS
  (goRP, RPI-FIN-004).
- The interrupt or give-up path finishing a launch that was given to the
  reporter (RPI-LAUNCH-003).

## Parallel workers

Only with the capability `parallel` (RPI-PAR-001, RPI-PAR-002).

- One launch per run, with no merge step for the user: one process (the
  coordinator, the wrapper, or the first process) starts the launch and hands
  its UUID to the workers through the environment, a file or the framework's
  controller (RPI-PAR-001). Existing approaches: a join through a lock file
  (client-java), a launch id passed to workers (agent-python-pytest), a state
  file written by a wrapper (agent-go-ginkgo). Per-worker launches merged at
  the end (client-javascript) do not meet the requirement.
- Each worker finishes only its own items. Only the process that started the
  launch finishes it, after every worker is done (RPI-PAR-002).
- Shards on different machines join by UUID as an append (RPI-LAUNCH-003).

**Why it matters:** a finished launch still accepts items and logs
(RPF-PAR-001). A worker that finishes the launch early closes the others'
open items with its own end time (RPF-LAUNCH-004); their later items were
observed stored IN_PROGRESS, and their own finish-launch is refused
(RPF-LAUNCH-003). Nothing tells the client.

## Usage statistics

- When the reporter starts a launch (not when appending), send one Google
  Analytics 4 Measurement Protocol event `start_launch` with `client_name`,
  `client_version`, `interpreter`, and `agent_name`, `agent_version` when
  known, and a random client ID kept in `~/.rp/rp.properties` (`client.id`)
  (RPI-STAT-001). Take the measurement settings from your language's client;
  they are not in the catalog. In a language with no client to take them from,
  ask the user for them (the maintainers own the property); without them, send
  no event and record RPI-STAT-001 as not met, with that reason.
- Send nothing when `AGENT_NO_ANALYTICS` is set to any value (RPI-STAT-002).
- Never hold up reporting or the command's output for it: run it in the
  background with a timeout of a few seconds, join it at the end at most for
  that time, ignore its errors (debug log at most), and put nothing about the
  server, project, launch or tests into it (RPI-STAT-003).

**Common mistakes**

- Only a client-specific switch (client-javascript, RPI-STAT-002).
- The server's instance ID in the event (client-javascript, RPI-STAT-003).
- An event per item, or another event name (RPI-STAT-001).

## Verify

Fake-server unit tests: the end hook returns only after the finish-launch
answer; a fake that never answers makes finalization stop at the deadline
with a message; an interrupt (send the signal to a test run, or feed a stream
that ends mid-test) leaves no item without a finish and gives INTERRUPTED,
with the exit code of the kind (above); a failing finish on the interrupt path leads to one STOPPED
finish; in append mode no path finishes the launch; for a wrapper, the child
receives the signal and its exit code is returned; with two workers there is
one start-launch and one finish-launch, after every worker's last request;
with `AGENT_NO_ANALYTICS=1` no analytics request is made, and an unreachable
analytics endpoint delays nothing beyond its timeout. Disable analytics in
every other test.

Showcase: see "What is compared" in showcase.md; whatever is not listed there needs the unit tests and the audit. At spec 0.1.0 it compares `launch.finished`
(RPI-LAUNCH-002) and `launch.count` (RPI-PAR-001); interrupts, deadlines,
signals and statistics also need a manual run.
