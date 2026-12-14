# Recipe: attributes and limits

Implements RPI-ATTR-001 to RPI-ATTR-003 and RPI-LIMIT-001 to RPI-LIMIT-007.
Full text: requirements-attr.md, requirements-limit.md. Server facts:
RPF-ATTR-001, RPF-LIMIT-* in facts.md.

Request shapes: paths are relative to the endpoint (`https://rp.example.com`)
and `{project}` is the project setting, URL-encoded; times are ISO-8601 UTC
with milliseconds, as the reportportal/skills probes send (keep your client's
format; precision: the divergence note of RPI-ASYNC-004); fields not shown
are optional or outside the catalog.

## Attributes

```
"attributes": [
  {"key": "agent", "value": "<reporter name>|<version>", "system": true},
  {"key": "os", "value": "<os name>|<architecture>", "system": true},
  {"key": "<runtime key>", "value": "<runtime version>", "system": true},
  {"key": "build", "value": "1234"},
  {"value": "smoke"}                       (no key: a tag)
]
```

- Drop every attribute whose value is empty or only white space, in every
  source the user types into: flags, settings, environment values, labels
  (RPI-ATTR-001). One blank value rejects the whole start or finish request
  with 400, on `/api/v2` too (RPF-ATTR-001).
- Every launch the reporter starts carries `agent` = `<name>|<version>`,
  system, with the real version, not a constant (RPI-ATTR-002).
- Add `os` = `<name>|<architecture>` and one attribute for the runtime and
  its version, both system (RPI-ATTR-003). No common runtime key exists
  across languages. Recorded in the divergences: `jvm` (client-java),
  `nodeJS` (client-javascript), `go` (goRP and agent-go-ginkgo, the same
  value); client-Python sends no interpreter attribute, so for Python none
  is recorded. Use your language's client's key when it has one; otherwise
  choose one, document it, and say that no shared key exists yet.
- With the skipped-issue setting false, also `skippedIssue` = `false`,
  system (RPI-STATUS-004).

**Common mistakes**

- `key:` parsed into an attribute with an empty value, as in
  `build:$BUILD_ID` with the variable unset (goRP, agent-go-ginkgo:
  RPI-ATTR-001).
- A lone `:` turned into a tag with an empty value (agent-go-ginkgo).
- The client attribute (`client=...`) present but no `agent` attribute
  (client-javascript leaves it to each agent: RPI-ATTR-002).

## Limits

Apply the limits where requests are built, on every path (a library: in the
client, or as exported functions that every CLI command and agent hook of the
same repository calls). Lengths are counted in UTF-16 code units and a cut
never leaves half a surrogate pair (RPI-LIMIT-002, RPF-LIMIT-003).

| Field | Limit | Server without a client cut | Requirement |
|---|---|---|---|
| launch name | 256 | 400, not created (RPF-LIMIT-001) | RPI-LIMIT-001 |
| item name | 1024 | 400, not created (RPF-LIMIT-002) | RPI-LIMIT-001 |
| attributes per request | 256 (keep the first 256) | 400 (RPF-LIMIT-004) | RPI-LIMIT-003 |
| attribute key and value | 128 by convention, marked with `...` | cut at 512 silently (RPF-LIMIT-005) | RPI-LIMIT-004 |
| description | 2048, marked | cut at 2048 silently; a finish-launch description is appended and cut again (RPF-LIMIT-006) | RPI-LIMIT-005 |
| uniqueId | 1024, prefix + hash | 400, not created (RPF-LIMIT-007) | RPI-LIMIT-007, RPI-LIMIT-006 |
| testCaseId | 1024, prefix + hash | shortened by the server in its own format (RPF-LIMIT-008) | RPI-LIMIT-006 |
| client-generated uuid | a standard UUID string (RPF-LIMIT-010) | fails in the database (RPF-LIMIT-010) | - |

Pseudo-code:

```
cut(s, max, mark = "..."):
  if utf16_len(s) <= max: return s
  keep = max - utf16_len(mark)
  i = largest index such that utf16_len(s[:i]) <= keep and s[:i] does not end in a high surrogate
  return s[:i] + mark

bounded_id(s, max = 1024):
  if utf16_len(s) <= max: return s
  h = hex(sha256(utf8(s)))[:16]           # any stable hash of the whole value
  return cut_without_mark(s, max - 1 - len(h)) + "~" + h
```

The `~` + 16 hex digits of SHA-256 format is goRP's and agent-go-ginkgo's;
the format is not shared with other clients (divergence of RPI-LIMIT-006).
What matters is that the result is deterministic and that two IDs differing
only after the cut stay different.

**Common mistakes**

- The library has the functions and the CLI does not call them (goRP:
  RPI-LIMIT-001, RPI-LIMIT-003, RPI-LIMIT-007); the audit judges that as
  partial.
- Cutting some items but not others: suite items started by a wrapper bypass
  the cut (agent-go-ginkgo, RPI-LIMIT-001), or the launch name is not cut.
- Counting bytes or code points (Python `len()`, Go `len()`), or a
  `substring` that splits a surrogate pair (client-java), RPI-LIMIT-002.
- Shortening IDs with the name truncation, which merges the history of tests
  with a common prefix (RPI-LIMIT-006).
- Appending text to the launch description at finish without counting what
  is stored already (RPF-LIMIT-006).
- Ignoring a 400 and reporting on under a UUID you generated: on `/api/v2`
  everything under it is answered 2xx and dropped (RPF-ASYNC-007).

## Verify

Fake-server unit tests: names of 2000 characters and of astral characters
(emoji) are cut to the limits counted in UTF-16 with no broken pair; 300
attributes → 256 on the wire; `key:`, `key: `, `:` and an empty label give no
attribute; the launch start carries `agent`, `os` and the runtime attribute
with `system: true`; a 2000-character uniqueId and testCaseId are bounded and
two that differ only at the end stay different and stable across runs; a
3000-character description is cut and marked. Run each through every entry
point (each CLI command, each hook).

Showcase: see "What is compared" in showcase.md; whatever is not listed there needs the unit tests and the audit.
