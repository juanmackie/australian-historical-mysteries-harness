# Sceptic report · Case 005 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** This pass attacks the invented case to
> test the identity-resolution workflow. It is not a historical review.

| id | severity | finding | evidence | test that would resolve it |
| --- | --- | --- | --- | --- |
| SI-01 | note | The Iron Crown pair ranks first partly because two contradictions were written into the fixture. This checks the ranking arithmetic, not any real register disagreement. | `results/identity_ranked.csv` | Repeat with real exports whose disagreements were not authored. |
| SI-02 | note | The Palara pair has no contradictions only because the invented year and tonnage values were placed inside the tolerances. | `results/identity_ranked.csv` | Use independently transcribed register values. |
| SI-03 | weakens | The 25-year era rule-out is a fixed heuristic. A vessel with a badly wrong register year could be excluded, and two namesakes closer than 25 years could be paired. | `src/identity_sweep.py` | Compare against a dated hull list in a real case. |
| SI-04 | weakens | Name similarity is token-set Jaccard after heuristic prefix stripping. "Lady Fictitious" and a different "Lady Fictitious" score 1.0 before the era rule-out. | `src/identity_sweep.py` | Add port, owner or official number to the matching. |
| SI-05 | note | A candidate pair is not an identification. No output of this case settles whether any two entries are one vessel. | `claim.md` | Obtain a register correction or an independent record. |
| SI-06 | note | The thresholds are uncalibrated defaults; the fixture states them explicitly so the result is reproducible, not validated. | `case-config.json` | Calibrate on a labelled sample of known duplicates and namesakes. |

## Alternative explanations

- Two entries with the same name are different vessels.
- One register copied the other, so agreement is not independent evidence.
- A year or tonnage is a typo, so a contradiction is not a real conflict.

None of these alternatives can be resolved with synthetic data. The case
tests that the harness reports them reproducibly; it does not resolve them.
