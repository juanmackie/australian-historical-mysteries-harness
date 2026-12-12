# Sceptic report · Case 006 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** This pass attacks the invented case to
> test the dating-provenance workflow. It is not a historical review.

| id | severity | finding | evidence | test that would resolve it |
| --- | --- | --- | --- | --- |
| SD-01 | note | The post-office interval is narrow only because the fixture's two years were authored 8 years apart. This checks the intersection arithmetic, not a real dating argument. | `results/dating_ranked.csv` | Repeat with independently transcribed building dates. |
| SD-02 | weakens | The infeasible portrait is empty because the claimed range ends before the uniform's TPQ. The report names the TPQ row, but either row could be the wrong one. | `results/dating_report.json` | Check the uniform note against a dated image before trusting either bound. |
| SD-03 | weakens | Exact integer years hide the uncertainty in the underlying notes. A one-year error can flip feasible to infeasible. | `inputs/constraints.csv` | Use ranges and a sensitivity run. |
| SD-04 | note | A non-empty interval is not a date. No output of this case settles when any photograph was taken. | `claim.md` | Obtain a dated print, negative or archive record. |
| SD-05 | note | PHOTO-D is ranked by the default range, which is a survey convenience, not evidence. | `case-config.json` | Replace it with claimed years from a catalogue. |

## Alternative explanations

- The claimed range is wrong, not the constraint.
- A constraint year is a typo.
- Two photographs were confused, so the constraints belong to different objects.

None of these alternatives can be resolved with synthetic data. The case
tests that the harness reports them reproducibly; it does not resolve them.
