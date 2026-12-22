# Recipe: logs and attachments

Implements RPI-LOG-001 to RPI-LOG-011. Full text: requirements-log.md.
Server facts: RPF-LOG-*, RPF-HTTP-003, RPF-ASYNC-008 in facts.md.

Request shapes: paths are relative to the endpoint (`https://rp.example.com`)
and `{project}` is the project setting, URL-encoded; times are ISO-8601 UTC
with milliseconds, as the reportportal/skills probes send (keep your client's
format; precision: the divergence note of RPI-ASYNC-004); fields not shown
are optional or outside the catalog.

## A log entry

```
{
  "launchUuid": "<launch UUID>",
  "itemUuid": "<item UUID; absent for a log of the launch itself>",
  "time": "2026-12-14T10:00:01.250Z",
  "level": "error",
  "message": "AssertionError: expected 1, got 2\n<stack trace>",
  "file": {"name": "screenshot-1.png"}        (only with an attachment)
}
```

- `time` and `launchUuid` always (RPI-LOG-001, RPF-LOG-001). `time` is when
  the message was produced, not when the batch is sent. Keeping it inside the
  item's time window is advice, not a catalog rule (RPI-ASYNC-004 covers item
  and launch times only).
- `level` is a name: trace, debug, info, warn, error, fatal (RPI-LOG-002).
  Map every framework or logger level explicitly (WARNING → warn, CRITICAL
  → fatal) and state the default for unknown ones. A library offers all six
  as constants (RPI-LOG-007).

**Why names:** from service-api 5.15.0 unknown names and numbers are stored
as UNKNOWN, ranked above FATAL (RPF-LOG-002, RPF-LOG-004); on the 5.14 line
numbers were taken as levels (RPF-LOG-003), so numeric levels break on
upgrade. The name also has a length and character rule, confirmed for
5.15.7 and 6.0.0 (RPF-LOG-002); the six built-in names meet it.

## Sending: batches and multipart

A client library sends logs in batches: flush at a count, at a payload size,
and at the latest when the item or launch is finished (RPI-LOG-003). The
batch request is multipart:

```
POST /api/v2/{project}/log
Content-Type: multipart/form-data; boundary=B

--B
Content-Disposition: form-data; name="json_request_part"
Content-Type: application/json

[ {entry 1}, {entry 2 with "file": {"name": "screenshot-1.png"}} ]
--B
Content-Disposition: form-data; name="file"; filename="screenshot-1.png"
Content-Type: image/png

<bytes>
--B--

→ 201 with one result per entry: an id, or an error message
```

The facts establish one result per entry, an id or an error (RPF-LOG-005);
take the exact field names from your client's model or a recorded response.
The envelope recorded so far and what it does not show: verification.md,
the fake server's answers.

- `json_request_part` holds a JSON **array**, also for one entry
  (RPI-LOG-004, RPF-LOG-005).
- Each attachment part's file name equals its entry's `file.name`
  (RPI-LOG-004); take both from one variable. The part name is not checked by
  the server (RPF-LOG-006); `file` and an `application/json` json part are
  what all clients send (recorded, not judged).
- An entry whose file part is missing is not saved while the batch still
  answers 201 (RPF-LOG-007). Read the per-entry results and surface every
  entry without an id to the caller or the user (RPI-LOG-008). On `/api/v1`
  an id does not prove the log was stored: it is written after the answer
  (RPF-ASYNC-008).
- Never replay a log or batch request automatically: the server does not
  de-duplicate logs, also with a client uuid (RPI-HTTP-004, RPF-HTTP-003).
- Before the finish-launch request, flush every buffered log and wait for the
  answers; a library that buffers offers a flush or close that returns only
  after sending (RPI-LOG-005).

**Common mistakes**

- One request per log line (client-javascript, RPI-LOG-003).
- A single JSON object instead of an array in `json_request_part`
  (RPI-LOG-004; the server does not convert it, RPF-LOG-005).
- Two attachments with the same file name in one batch (recorded for goRP in
  the divergence of RPI-LOG-004): make names unique per batch.
- Too many parts: with Tomcat's limit of 50 parts, goRP saw a 500 on 6.0.0
  for 50 attachments in one request (divergence of RPI-LOG-003, confirmed);
  bound attachments per batch below that, or send them in their own
  requests.
- A size limit that counts message bytes only and ignores attachments
  (agent-go-ginkgo, recorded in RPI-LOG-003).
- Only the HTTP status checked, so lost entries go unnoticed (RPI-LOG-008).
- TRACE or WARNING silently sent as INFO or as an unknown name
  (agent-go-ginkgo, RPI-LOG-002); a CLI level flag sent unvalidated (goRP).

## Markdown messages

The server stores a message as it arrives: no trimming, escaping or markdown
handling, line breaks and `<` `>` kept (RPF-LOG-008). Send every message
unchanged (RPI-LOG-010).

Markdown needs no marker. The log view renders every message as markdown
when the user turns on its markdown mode (the "M" button), and as plain text
otherwise. `!!!MARKDOWN_MODE!!!` is a legacy prefix that has switched nothing
since 2018 and is being retired; the UI and the auto-analyzer only remove it
from logs stored with it. Don't add it (RPI-LOG-011). If your reporter offers
a markdown helper, it returns the caller's text as given:

```
as_code("java", script)    -> "```java\n" + script + "\n```"
```

- Name the language in the fence whenever the caller gives it or you can
  determine it (a keyword, a content type, text that starts with `<` or `{`):
  newer UIs highlight a fenced block by its language; a bare fence is shown as
  plain code. Leave the fence bare only when the language is unknown.
- Write a table (test parameters, data tables) from a new helper as a GFM
  markdown table padded with spaces to the column widths. With the log view's
  "M" button off it reads as aligned text, with it on it renders as a table:

  ```
  | a   | bb |
  |-----|----|
  | ccc | d  |
  ```

  An unpadded table is ragged as plain text. The existing client-java
  `formatDataTable` and client-Python `format_data_table` keep their aligned
  text, so Cucumber and pytest parameters keep their look; don't change them.
- A reporter needs no markdown helper at all: markdown is plain message text
  (client-javascript and the .NET clients have none).
- Don't offer an `as_markdown` that only prefixes the marker; if a message
  already contains the marker (an old helper, the caller's own text), send it
  unchanged like any other text (RPI-LOG-010).
- In markdown mode, the UI may show raw HTML in a message as text, not as
  markup (service-ui pull request 6179, not merged yet). Don't build
  formatting on HTML tags.

**Common mistakes**

- Escaping `<` and `>` (or HTML-encoding the whole message) "for safety":
  `expected: <true> but was: <false>` then reads `&lt;true&gt;`.
- Trimming a message or joining its lines; the stack trace loses its shape.
- Adding the legacy marker, or stripping it from a message that contains it.

## The failure log

When a test fails, send the failure message, and the stack trace when the
framework records one, as an `error` log on the failed item, or on the
innermost open step (RPI-LOG-006). Send it before the item's finish.

**Common mistakes**

- Only message and location, without the stack trace or panic value the
  framework records (agent-go-ginkgo, RPI-LOG-006 partial).
- The error level only for some failure kinds or input formats: goRP raises
  `t.Error` output to ERROR only with Go 1.27's OutputType, and a panic line
  stays INFO (RPI-LOG-006, confirmed).

## Verify

Fake-server unit tests: every entry has `time` and `launchUuid`; levels on
the wire are names, with a test per framework level; 25 logs give the
expected number of batches; the json part is an array also for one entry;
attachment file names equal `file.name`; a message with `<`, `>`, line
breaks and a legacy markdown marker reaches the fake server byte for byte; a fake 201 with one entry lacking an
id makes the reporter surface that entry; a 500 or a dropped connection on a
log request is not replayed; no log request follows the finish-launch
request; a failing test produces an error-level log with message and trace on
that item.

Showcase: see "What is compared" in showcase.md; whatever is not listed there needs the unit tests and the audit. At spec 0.1.0 the `failed` scenario checks the error log
(RPI-LOG-006, `item.logs.error`) and `item.logs` is informational; from spec 0.3.0
`markdown-log` checks that a markdown message arrives unchanged (RPI-LOG-010).
