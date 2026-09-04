# Choosing what goes into a test plan

Defaults for scope selection. They yield to the project's own practice: if the
team already runs a named regression suite selected by tag, follow that instead
of reasoning from first principles.

## Start from the run type

**Release regression.** Everything that must still work. Start from the
`BLOCKER` and `CRITICAL` band across the whole library, add the feature areas
touched since the previous release, and add any area with a history of
regressions. This is the plan most likely to be too large — size it early.

**Sprint verification.** The new functionality of this sprint plus its immediate
neighbours. Selection is driven by the folders or tags matching the features
delivered, not by priority.

**Smoke.** The shortest path proving the system is usable at all: main flows,
one case per critical outcome. If the project has a `smoke` tag, that tag is the
answer and there is nothing to decide.

**Hotfix verification.** The specific defect's area, the flows that share its
code path, and the top-priority cases of the surrounding feature. Small and
sharp beats broad.

**Exploratory or ad-hoc cycle.** Ask what question the run is meant to answer.
If there is no answer, there is no plan to build yet.

## Ways to slice, and what each is good for

| Slice | Tool filter | Good for | Watch out for |
|---|---|---|---|
| Feature area | `filter-eq-testFolderId` | Sprint and hotfix scopes | Misplaced cases sit in the wrong folder |
| Suite membership | `filter-has-attributeKey` | Smoke, regression, platform suites | Tag drift: `smoke` vs `Smoke` |
| Priority band | `filter-in-priority` | Sizing a regression down | Only as good as the project's priority hygiene |
| Explicit list | case IDs | Hotfix, follow-up runs | Needs a reason recorded per case |

Combining a folder with a priority band is the most common useful combination:
"everything in Checkout at HIGH and above".

## Risk-based selection

When the budget forces a choice, rank by the product of two things you can
actually observe: how likely an area is to break, and how bad it is when it
does.

Signals for likelihood: recently changed areas, areas with a history of failed
runs, integration points, anything touched by a migration or a dependency
upgrade. Signals for impact: money, data loss, access control, and flows with no
manual workaround.

Ask for the first group. You cannot see what changed from the TMS side, and
guessing produces a confident, wrong plan. If nobody can say what changed, fall
back to priority band plus the areas the team names.

## Sizing to the budget

Turn the budget into a case count before selecting, not after: testers × hours ×
cases per hour. Ask for the team's own throughput figure; if nobody has one,
state the assumption you are using and let it be corrected.

When the selection exceeds the budget, cut in this order and say what you cut:

1. `LOW` and `MEDIUM` priority cases outside the changed areas.
2. Duplicate coverage — two cases proving the same thing in different places.
3. Areas untouched since the last full regression.

Never cut by taking the first N results of a query. That is not a decision, and
nobody can tell afterwards what was dropped.

## Always include, regardless of strategy

- The flows whose failure would stop the release outright.
- Anything that failed in the previous cycle for this area.
- Cases explicitly requested by the team, even when your ranking disagrees —
  record that they were requested.

## Coverage gaps

Selection often reveals that nothing in the library covers a delivered feature.
That is a real finding and belongs in the brief, with the feature named. Do not
paper over it by including loosely related cases, and do not write the missing
case here — hand it to `rp-tms-test-case-authoring`.

## Overlap between plans

Plans are slices, not partitions: a case can belong to many plans, and including
it in a sprint plan does not remove it from the regression plan. Never exclude a
case on the grounds that another plan already has it.
