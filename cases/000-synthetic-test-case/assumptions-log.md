# Assumptions log · Case 000 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.**

Each assumption records its value, why it is needed, and whether the result is
sensitive to it.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-001 | Earth model | spherical great circle, R = 6371.0088 km | Standard-library implementation; adequate for tens of kilometres | Small over this distance; stated in `navigation.py` |
| A-002 | Reported bearing convention | compass (magnetic), ±5° | The invented report says "west-south-west" and gives a compass quarter-point style bearing | Rank is checked against the ±5° range |
| A-003 | Reported distance unit | nautical miles, ±0.5 nm | Conventional for a 1911 marine report | Rank is checked against the distance range |
| A-004 | Declination | +8.5° east, ±0.5°, from [S:SRC-0002] | A dated, sourced value is required; the sign convention is positive east | Included in the uncertainty radius |
| A-005 | Declination constant over the search area | one value | The search area is about 40 km across | Small; a real case would check a field model |
| A-006 | Scoring weights | distance 40, date 20, type/size 20, cargo 10, contradiction scale 30 | Exposed defaults, not truth | Ranking is inspected for ties and near-ties |
| A-007 | Candidate public precision | 2 decimal places | The case is synthetic and not a real wreck; real vulnerable sites would use 1 decimal or be withheld | Redaction is enforced by the verifier |
| A-008 | Drift leeway fraction | 0.03 | A generic debris assumption, not a measurement | Varied in `drift_sensitivity.csv` |
| A-009 | Drift environment | synthetic constant-ish wind/current CSV | No live weather is used or invented | Varied by wind factor and start time |
| A-010 | Unknown evidence is neutral | component score 0.5 | Absence of evidence is not evidence against | `SYN-CAND-05` (unknowns) can outrank `SYN-CAND-02` (known conflicts). This is a policy choice, visible in the breakdown, not a conclusion |

## Open assumptions to test in a real case

- Actual declination at the loss date, from at least two independent sources.
- Whether the reported bearing is compass, magnetic, or true.
- Register position datum and rounding.
- Whether candidate dimensions are hull remains or the full wreck footprint.
