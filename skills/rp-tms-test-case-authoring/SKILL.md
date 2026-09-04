---
name: rp-tms-test-case-authoring
description: >-
  Writes, reviews, and updates manual test cases in the ReportPortal Test Case
  Management System (TMS) through the ReportPortal MCP server, deriving naming,
  language, priority, and tagging conventions from the project's own test
  library instead of imposing its own. Use when the user asks to create,
  generate, add, draft, review, refactor, or update test cases in ReportPortal
  or RP TMS, to turn requirements, acceptance criteria, user stories, tickets,
  or specs into ReportPortal test cases, or to place test cases into
  ReportPortal test folders. For reviewing or auditing an existing library
  rather than adding to it, use rp-tms-library-audit.
compatibility: >-
  Requires the ReportPortal MCP server 2.x connected to ReportPortal 26.1+ with
  the Test Case Management API enabled.
---

# ReportPortal TMS: test case authoring

Two rules govern everything below.

**Never invent domain content.** If a requirement does not state the expected
result, the data, or the boundary, do not guess it. Ask the user, or write the
case and flag the gap explicitly. A confidently wrong test case is worse than a
missing one.

**Never invent conventions.** Naming, language, granularity, and tags belong to
the project, not to this skill. Derive them (step 1), do not default to them.

## Preflight

Confirm the ReportPortal TMS tools are available (`get_test_cases_by_filter`,
`create_test_case`, `update_test_case`, `get_test_folders_by_filter`). If they
are not, stop and tell the user the ReportPortal MCP server is not connected —
do not fall back to writing test cases into files unless the user asks for that.

Resolve `projectKey` once at the start of the session and reuse it in every
call. If the user has not named a project and the tools do not resolve one
implicitly, ask.

## Workflow

Track progress explicitly:

```
- [ ] 1. Calibrate to project conventions
- [ ] 2. Resolve the target folder
- [ ] 3. Check for existing/duplicate cases
- [ ] 4. Draft cases and get approval
- [ ] 5. Create them
- [ ] 6. Report what was created
```

### 1. Calibrate to project conventions

Apply the first source that yields an answer, in this order:

1. **The user's instructions in this conversation.** Always win.
2. **A conventions file in the working repository**, if one exists. Look for
   `.reportportal/test-conventions.md`. Read it and follow it.
3. **The existing library.** Fetch 5–10 cases from the target folder with
   `get_test_cases_by_filter` (`filter-eq-testFolderId`) and mirror what you
   see: language of the text, title pattern, average number of steps, whether
   the project uses `steps` or `text` scenarios, which attribute keys recur,
   how preconditions are phrased. If the target folder is empty, sample a
   sibling or parent folder.
4. **This skill's defaults**, in `references/case-design.md`. Only when the
   three sources above gave nothing.

State in one sentence which source you used, so the user can correct you before
anything is written.

Attribute keys are created automatically when they do not exist, so a typo
silently pollutes the project vocabulary permanently. Reuse keys you observed in
the library; introduce a new key only when the user asks for it by name.

If the project has no conventions file and the user wants one, offer the
bootstrap flow: summarise the conventions you inferred from the library, let the
user edit them, and save the result to `.reportportal/test-conventions.md` using
`assets/test-conventions-template.md`. From then on, source 2 applies.

### 2. Resolve the target folder

`create_test_case` requires `test-folder-id`; a case cannot exist outside a
folder. Find the folder with `get_test_folders_by_filter` (`filter-cnt-name`,
or `filter-eq-parentId` to walk the tree).

If no suitable folder exists, propose a name and ask before calling
`create_folder`. Do not build folder hierarchies on your own initiative — that
is a structural decision that outlives the current task.

### 3. Check for existing cases

Before creating anything, search for what may already be there:
`get_test_cases_by_filter` with `filter-cnt-name` on the key nouns of each
planned case, plus a scan of the target folder by `filter-eq-testFolderId`.

TMS search matches names only — not descriptions or steps — so a name-based
match is a hint, not proof. When something looks close, show the user the
existing case and ask whether to update it instead of creating a near-duplicate.

### 4. Draft and get approval

Design the cases following `references/case-design.md`, then present them as a
compact list — name, priority, folder, and a one-line summary each — before
writing anything. Mark any case that depends on an assumption you had to make.

Get explicit approval when creating more than one case, when touching cases you
did not create in this session, or for any deletion.

### 5. Create

There is no bulk endpoint: one `create_test_case` call per case. For large
batches tell the user the expected number of calls up front, create them in
order, and report progress every 10 cases so a long run stays interruptible.

Field mechanics that are easy to get wrong (full details in
`references/tms-mechanics.md`):

- `test-case-type: "text"` uses `instructions` + `expected-result` and **must
  not** carry `steps`. `test-case-type: "steps"` uses the `steps` array and
  ignores the top-level scenario text.
- `attributes` are key-only tags: `[{ "key": "smoke" }]`.
- `requirements` is a plain array of strings; IDs are generated for you.
- `priority` is one of `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`, `BLOCKER`,
  `UNSPECIFIED`.

If a call fails, stop the batch. Report which cases were already created before
reporting the error — a half-finished batch that looks like a total failure
leads users to re-run it and end up with duplicates.

### 6. Report

Close with a table of what happened: name, resulting ID, action taken
(created / updated / skipped), and the reason for every skip. IDs are what the
user needs to find the cases in the UI or feed them into a test plan.

## Updating existing cases

`update_test_case` patches: omitted fields stay unchanged. Two consequences:

- To change **any** scenario field (`instructions`, `expected-result`,
  `preconditions`, `requirements`, `steps`) you must also send
  `test-case-type`. Without it the whole scenario is left untouched and the
  update silently does less than the user asked.
- An empty array clears: `"attributes": []` removes all tags. Omit the field to
  keep them. When adding one tag, send the full intended list, not just the new
  one.

`test-folder-id` on update moves the case to another folder.

Before updating, read the current state of the case and show the user the
before/after diff for anything you are overwriting.

## Never

- Delete a case without an explicit, user-confirmed list of IDs.
  `delete_test_case` is irreversible and there is no undo in TMS.
- Fabricate an expected result, a test data value, or an acceptance criterion
  that the source material does not contain.
- Copy business vocabulary from the examples in this skill's reference files
  into a real test case. They illustrate structure only.
- Create dozens of cases from a single vague sentence. Ask what to cover first.

## Reference files

- `references/case-design.md` — how a good manual test case is structured, how
  to decompose requirements into cases, priority heuristics, review checklist.
  Read it before drafting.
- `references/tms-mechanics.md` — tool-by-tool behaviour, enums, filters,
  pagination, and operations the TMS API does not currently support. Read it
  when a call fails or when you need an operation not covered above.
- `assets/test-conventions-template.md` — starting point for a project's
  conventions file.
