# Sizing: test results per month and storage

Use this when the user does not know their volume. Ask for the inputs, do the
arithmetic with them, and show it, so they can correct an input.

## Test results per month

One test result is one test reported in a launch. Retries of the same test
count once. Only tests that are reported to ReportPortal count.

```
results per month = tests per launch x launches per working day x 22 working days
```

Add one line per pipeline that reports, and sum them:

| Pipeline | Tests per launch | Launches per day | Per month |
|---|---|---|---|
| Nightly regression | 4,000 | 1 | 88,000 |
| Merge request suite | 1,500 | 30 | 990,000 |
| Unit tests on every commit | 10,000 | 40 | 8,800,000 |
| **Total** | | | **9,878,000** |

Things that change the answer a lot:

- **Unit tests on every commit add up fast.** Ask whether they are reported at
  all; many teams report only integration and end-to-end suites.
- **Launches that run every day, weekends included:** use 30 days instead of 22
  for those pipelines.
- **Growth.** If the user expects the volume to grow within the contract term,
  say which tier the expected volume lands in. The tier is confirmed at renewal,
  so a tier that fits today is a valid choice.

If the customer already runs ReportPortal, the real number is in their
database: the count of test items reported per month. Say that ReportPortal
helps measure it before the contract, and that the tier follows the volume the
customer declares. ReportPortal does not meter it.

Map the result to a tier: up to 1,000,000 is 1M, up to 5,000,000 is 5M, up to
20,000,000 is 20M, more is custom and goes to sales. The limit is inclusive.

## Storage

Storage matters for Startup (100 GB included, retention up to 12 months) and
for Enterprise Dedicated (1 / 3 / 8 TB by tier, retention up to 5 years, Extra
storage $3,000 per TB per year).

There is no reliable rule that turns test results into gigabytes: logs and
attachments (screenshots, videos, HAR files) dominate, and they vary by orders
of magnitude between teams. Do not invent a conversion. Instead:

1. **Existing installation:** ask for the current size of the database and of
   the attachment storage, and how many months of data that is. Scale it to the
   retention they want: `size per month x months kept`.
2. **New installation:** ask what each test attaches (nothing, a screenshot on
   failure, a video of every test) and how long they want to keep it. If they
   cannot say, give the plan's included storage and say that it is checked
   against real usage once data comes in.
3. **Migration size** is the data they move today, in GB or TB. The Migration
   service covers 500 GB, then $3,000 per extra TB.

Startup has no extra storage option. If the data clearly will not fit in
100 GB, recommend Enterprise Dedicated (1 TB included at the 1M tier), or
Enterprise Self-Managed if they will run it.
