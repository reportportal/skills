# Test Case Library audit — [scope]

Structure for the findings report. Drop any section with no findings rather
than writing "none found" — a short report is a good outcome.

Nothing in ReportPortal was changed to produce this report.

## Summary

- **Scope**: [folders / tags / priority band covered, and what was excluded]
- **Inventory**: [N cases across M folders, pages fully read: yes/no,
  full pass or sample of N]
- **Conventions source**: [user instructions / conventions file / dominant
  pattern in the library]
- **Headline**: [one or two sentences — the thing worth acting on first]

## Findings

Ordered by impact. Each finding names the affected cases by ID, separates
evidence from interpretation, and recommends one action.

### [Finding title, e.g. "12 near-duplicate cases across Checkout and Payments"]

- **Evidence**: [what was observed — names, counts, IDs]
- **Interpretation**: [what it probably means, and how confident you are]
- **Affected**: [IDs, or a count plus 3–5 examples if the list is long]
- **Recommendation**: [one action, reversible if possible]
- **Cost and risk**: [number of calls or manual edits, what could break, and
  the traps whoever applies it needs to know]

## Observations

Things worth knowing that are not actionable findings: project-wide convention
issues, structural patterns, gaps in coverage that belong to
`rp-tms-test-case-authoring`.

## Usage

For every case recommended for removal or archiving: the test plans that
reference it, or "none". Say whether the usage index was built for the whole
project or only part of it, and note that "in no plan" means unused today, not
obsolete.

## Not verifiable

State explicitly what could not be checked through the API — anything outside
TMS that points at the folder or case IDs involved, and whether a case still
reflects how the product works today.

## Suggested order of work

For whoever applies the changes, ordered so that the reversible steps come
first:

1. [Re-tagging, re-prioritising, moving cases]
2. [Content fixes]
3. [Archiving]
4. [Deletions, if any — irreversible, worth confirming case by case]

### Before applying

[Only the traps relevant to the recommendations above, e.g. `attributes: []`
clears all tags; scenario edits need `test-case-type`; folders cannot be
renamed; there is no bulk update, so N cases means N calls.]
