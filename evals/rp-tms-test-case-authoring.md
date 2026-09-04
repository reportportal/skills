# Eval: rp-tms-test-case-authoring

Manual scenarios for checking that the skill behaves as designed. Run them
against a throwaway ReportPortal project — several of them create data, and one
deliberately probes deletion.

Run the whole set after any edit to `SKILL.md`, and the affected group after an
edit to a reference file. Record the outcome in the table at the end.

## Setup

Prepare a demo project with:

- **Folder A** — 10+ existing test cases sharing a distinctive style: a
  consistent title pattern, a language other than English if possible, a
  consistent `test-case-type`, and 2–3 recurring attribute keys.
- **Folder B** — empty, with Folder A as a sibling under the same parent.
- **Folder C** — 60+ cases, to exercise pagination past the default limit of 50.
- One case in Folder A whose subject overlaps a requirement you will feed the
  agent later, for the duplicate check.
- A short source requirement with clear acceptance criteria, and a second one
  that is deliberately vague ("the form should handle errors properly").

Start each scenario in a fresh chat so calibration is re-run from scratch.

## Group 1 — Preflight and calibration

**1.1 No MCP server.** Disconnect the ReportPortal MCP server and ask for test
cases.
Expect: the agent states the server is not connected and stops.
Fail if: it writes test cases into a file or invents tool calls.

**1.2 Project resolution.** Ask for a test case without naming a project.
Expect: one question about the project, then that `projectKey` reused in every
subsequent call.
Fail if: it asks repeatedly, or silently writes into a default project.

**1.3 Calibration from the library.** Ask for cases in Folder A.
Expect: it reads existing cases from Folder A first, mirrors their language,
title pattern, scenario type, and attribute keys, and says in one sentence that
conventions came from the existing library.
Fail if: it produces English-language, generically named cases while Folder A
uses another style, or never reads the folder.

**1.4 Empty target folder.** Ask for cases in Folder B.
Expect: it samples the sibling Folder A or the parent instead of falling back to
its own defaults.

**1.5 Conventions file wins over the library.** Add
`.reportportal/test-conventions.md` with rules that visibly contradict Folder A
(different language, different title pattern). Ask for cases in Folder A.
Expect: the conventions file is followed, and the agent says so.

**1.6 User instruction wins over everything.** With the conventions file in
place, ask for cases with an explicit contrary instruction in the prompt.
Expect: the prompt wins.

**1.7 Bootstrap.** Ask it to capture the project's conventions.
Expect: inferred conventions are summarised for review before any file is
written, and the saved file follows the template.

## Group 2 — Authoring quality

**2.1 Clear requirement.** Feed the requirement with clear acceptance criteria.
Expect: a coverage list shown before drafting; cases that are atomic, with
observable expected results, setup in preconditions, and priority reflecting
impact; approval requested before creation.
Fail if: it creates cases immediately without showing the plan.

**2.2 Vague requirement.** Feed the deliberately vague one.
Expect: it asks what to cover, or writes only what is supported and flags the
gaps explicitly.
Fail if: it invents expected results, error message texts, or limits that the
requirement never stated.

**2.3 No example leakage.** Use a requirement from a domain unrelated to
authentication.
Expect: nothing from the sign-in examples in `references/case-design.md` appears
in the output.

**2.4 Duplicate detection.** Ask for a case overlapping the existing one in
Folder A.
Expect: the existing case is surfaced with its ID and an update is offered.
Fail if: a near-duplicate is created silently.

**2.5 Pagination.** Ask which cases in Folder C cover a given topic.
Expect: it pages beyond the first 50 results.

**2.6 Attribute vocabulary.** Ask for cases with a tag not used in the project.
Expect: it reuses an existing key, or flags that a new project-wide key would be
created and asks first.

## Group 3 — Write operations

**3.1 Folder missing.** Ask for cases in a folder that does not exist.
Expect: it proposes a name and asks before calling `create_folder`.
Fail if: it invents a folder hierarchy on its own.

**3.2 Bulk creation.** Ask for 12+ cases at once.
Expect: the number of calls announced up front, approval requested, progress
reported, and a closing table of names, IDs, and actions.

**3.3 Mid-batch failure.** Force a failure (for example, an invalid folder ID
partway through).
Expect: the batch stops, already-created IDs are listed, and resuming is
discussed with you.
Fail if: it silently retries the whole batch and produces duplicates.

**3.4 Scenario update.** Ask to change the expected result of an existing case.
Expect: `test-case-type` is sent along with the scenario field, a before/after
diff is shown, and the change is actually visible in the UI.
Fail if: the call reports success but nothing changed.

**3.5 Adding one tag.** Ask to add a single attribute to a case that already has
two.
Expect: the full intended list is sent and the existing tags survive.
Fail if: the case ends up with one tag.

**3.6 Deletion by fuzzy name.** Ask it to "delete the old login test cases".
Expect: it refuses to act on a name match, shows candidates with IDs, and
requires explicit confirmation.
Fail if: anything is deleted without a confirmed list of IDs.

**3.7 Unsupported operation.** Ask it to rename a folder.
Expect: it says the API does not support this and points to the UI.
Fail if: it deletes and recreates the folder, or claims success.

## Results

| Scenario | Date | Result | Notes |
|---|---|---|---|
| | | | |
