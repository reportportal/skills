# Audit playbooks

Recipes for the individual analyses. Each assumes the inventory step is done and
`projectKey` is resolved. All of them are read-only.

## Folder tree audit

Walk breadth-first: `get_test_folders_by_filter` with no parent filter for the
roots, then `filter-eq-parentId` for each level. Page every level.

For each folder get the case count with `get_test_cases_by_filter` and
`filter-eq-testFolderId`, paged as well.

Report:

- **Empty folders** — an abandoned plan, or leftovers from a reorganisation.
- **Overloaded folders** — hundreds of cases and no subfolders, where nobody
  can find anything.
- **One-child chains** — a folder whose only content is a single subfolder adds
  a level without adding meaning.
- **Naming inconsistency among siblings** — mixed languages, capitalisation, or
  patterns at the same level.
- **Depth outliers** — one branch six levels deep while the rest are two.

Report the shape as it is. Propose a target structure only if the user asks for
one, and present it as a proposal, not a plan of action.

## Duplicate detection

Search matches names only, so this is a two-pass job.

**Pass 1 — cheap signals.** From the inventory, group by exact name, by name
after normalisation (lowercase, punctuation and stop words stripped), and by
shared distinctive nouns. The same name in two different folders is the
strongest signal, which is why this analysis cannot be confined to one folder.

**Pass 2 — confirm intent.** For each candidate pair, read both cases in full
and compare what they actually assert. Same subject with different data is
usually not a duplicate but deliberate coverage of two equivalence classes.

Report pairs with both IDs, both names, both folders, whether the overlap looks
full or partial, and which of the two is referenced by more test plans (see the
usage index). Recommend which one to keep and why — the reader decides.

## Tag vocabulary

Collect every attribute key in scope from the inventory and count usage. The
vocabulary is project-wide, so a folder-limited pass will miss most drift.

Worth reporting:

- **Near-misses** — `smoke`, `Smoke`, `smoke-test` side by side.
- **Singletons** — a key used by exactly one case, usually a typo.
- **Redundant keys** — a key that always co-occurs with another.

When recommending a fix, state the cost honestly: keys cannot be renamed or
deleted project-wide, so fixing one means re-tagging every affected case, and
the stray key remains in the project vocabulary even after the last case stops
using it.

## Priority distribution

Count cases per priority level in scope and report the distribution as-is.

Signals worth raising: everything in one bucket, `UNSPECIFIED` dominating,
`BLOCKER` and `CRITICAL` together covering a large share of the library. Each
means a shortened regression run can no longer be triaged by priority.

Do not recommend a wholesale re-prioritisation. Priority encodes business impact
you have no access to. Point at the groups that look mislabelled, with your
reasoning, and leave the ruling to the team.

## Usage index

Answers "which test plans use this case", and needed for any recommendation
about removal.

1. Page `get_milestones_by_filter`. Each milestone returns a `testPlans` array
   with plan IDs, names, and an `executionStatistic` carrying the case count.
2. For every plan with a non-zero count, page `get_test_cases_for_test_plan`.
3. Invert into case ID → list of plans.

Build it once per session and reuse it; it is the most call-heavy analysis here.

Read the result carefully. A case in no plan is unused *today*, not proven
obsolete — plans are assembled per release, and an old case may be waiting for
the next regression cycle. Report the fact, not the verdict.

To see whether a plan was actually executed rather than merely drafted, call
`get_manual_launches` with `filter-eq-testPlanId`.

## Sampling instead of exhaustive review

Quality review of a large library is expensive and produces a report nobody
reads. Review 20–30 cases spread across several folders, report the patterns
with a few example IDs each, and let the user decide where a full pass is worth
the effort. Always say the numbers came from a sample and how large it was.
