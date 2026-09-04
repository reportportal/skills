---
name: rp-tms-library-audit
description: >-
  Audits an existing ReportPortal Test Case Library without changing anything
  and reports what it finds — duplicates, folder structure problems, tag
  vocabulary drift, priority distribution, case quality, and which test plans
  use which cases. Read-only: it never creates, updates, or deletes TMS data.
  Use when the user asks to audit, review, analyse, inspect, or report on test
  cases or test folders in ReportPortal or RP TMS, asks what is worth cleaning
  up, deduplicating, or reorganising, or asks whether a test case is still in
  use.
compatibility: >-
  Requires the ReportPortal MCP server 2.x connected to ReportPortal 26.1+ with
  the Test Case Management API enabled. Uses read-only TMS tools only.
---

# ReportPortal TMS: Test Case Library audit

This skill reads and reports. It never writes.

Say that in your first message, before the first call, so the user knows what
they agreed to: this audit changes nothing in ReportPortal, and the outcome is
a report they can act on themselves.

Two more rules follow from being read-only.

**Judge against the project's conventions, not your own taste.** A library that
is merely different from your preferences is not a library with problems.

**Separate evidence from interpretation.** Two cases with the same name is
evidence. Two cases testing the same thing is a conclusion, and conclusions
belong to the reader.

## Preflight

Confirm the read tools are available (`get_test_folders_by_filter`,
`get_test_cases_by_filter`, `get_milestones_by_filter`,
`get_test_cases_for_test_plan`). If they are not, stop and tell the user the
ReportPortal MCP server is not connected.

Resolve `projectKey` once and reuse it in every call.

Establish the project's conventions before judging anything, in this order: the
user's instructions in this conversation → `.reportportal/test-conventions.md`
in the working repository, if present → the dominant pattern in the library
itself. State which source you used. When no convention exists, the majority
pattern in the library is the convention: report deviations from it rather than
inventing a rule.

## Workflow

```
- [ ] 1. Agree the scope
- [ ] 2. Inventory it
- [ ] 3. Analyse
- [ ] 4. Report
```

### 1. Agree the scope

Ask which part of the library to audit — a folder subtree, a tag, a priority
band, or the whole project — before pulling data, and say roughly how many calls
that will take. Reading is safe, but a whole-project audit of a large library is
slow and produces a report nobody finishes reading.

Some questions cannot be answered inside a single folder: duplicates usually sit
in *different* folders, the tag vocabulary is project-wide, and usage runs
through milestones and test plans. When the question requires reading beyond the
folder the user named, say so and why before doing it.

### 2. Inventory

Walk the folder tree with `get_test_folders_by_filter` and `filter-eq-parentId`,
level by level. Pull cases per folder with `get_test_cases_by_filter` and
`filter-eq-testFolderId`.

Page until a page comes back shorter than the limit. Both endpoints default to
50 results, and findings computed from a first page are confidently wrong — the
worst possible output for an audit, because nobody can tell from the report that
the numbers are incomplete.

Record per case: ID, name, folder, priority, attribute keys, scenario type. Every
finding is computed from that inventory.

### 3. Analyse

Recipes are in `references/audit-playbooks.md`. What to look for:

- **Duplicates and near-duplicates**, especially the same name in two folders.
- **Misplaced cases** that do not belong to the folder they sit in.
- **Folder structure problems**: empty folders, folders with hundreds of cases
  and no subfolders, one-child chains, inconsistent naming among siblings.
- **Tag vocabulary drift**: `smoke` next to `Smoke` and `smoke-test`, keys used
  exactly once, keys that always co-occur.
- **Priority distribution** that carries no information — everything in one
  bucket, or `UNSPECIFIED` dominating.
- **Case quality**, against `references/quality-review.md`.
- **Usage**: which test plans reference the cases in scope, per
  `references/audit-playbooks.md`. Answer this whenever the audit touches
  removal, and whenever the user asks whether something is still needed.

### 4. Report

Use `assets/audit-report-template.md`. Three things make the difference between
a report that gets acted on and one that does not:

**Aggregate.** "47 cases have non-observable expected results, examples: 1021,
1044, 1103" is actionable. Forty-seven separate findings are not.

**Prioritise by impact**, and be honest when the honest answer is that the
library is in decent shape. A short report is a good outcome.

**Make each recommendation executable by someone else.** Name the affected IDs,
the action, and what it will cost — including the traps in the section below.
The user will apply the changes themselves, in the UI or by asking an agent
directly, and your report is the only briefing they get.

## What applying the findings will involve

Recommendations should be honest about cost and risk, because you are not the
one carrying them out. The facts that matter most:

- **There is no bulk update.** Re-tagging or re-prioritising N cases is N calls.
- **`update_test_case` patches, and an empty array clears.** Anyone adding one
  tag must send the complete intended list of tags, or the others are lost.
- **Changing any scenario field requires sending `test-case-type` too**,
  otherwise the call succeeds and changes nothing.
- **Folders cannot be renamed or moved.** Reshaping a subtree means creating new
  folders, moving cases, and deleting the empty originals — and the folder IDs
  change.
- **Attribute keys cannot be renamed or removed project-wide.** Fixing a typo
  means re-tagging each case, and the stray key stays in the project vocabulary.
- **Deletion is irreversible** and has no undo in the UI.

Where a reversible option exists, say so: moving cases to an archive folder
removes clutter without touching plan membership.

## Never

- Call any tool that creates, updates, or deletes TMS data. If the user asks you
  to apply a finding, say this skill is read-only and let them decide how to
  proceed.
- Report conclusions from a single unpaginated page of results.
- Call a case obsolete because no test plan references it. Plans are built per
  release; an unused case may be waiting for the next regression cycle. Report
  the fact and let the reader judge.
- Report style differences as defects when the project is internally consistent.
- Fill a gap in the library with your own assumption about what the correct
  behaviour should be.

## Reference files

- `references/audit-playbooks.md` — recipes: tree audit, duplicate detection,
  tag vocabulary, priority distribution, usage index. Read it when starting a
  specific analysis.
- `references/quality-review.md` — what makes an existing case worth keeping,
  fixing, or retiring, and what is not a defect. Read it before judging quality.
- `references/tms-mechanics.md` — how to read the library correctly: filters,
  pagination, response shapes, and what the API cannot answer. Read it when a
  call fails or a filter returns something unexpected.
- `assets/audit-report-template.md` — structure for the report.
