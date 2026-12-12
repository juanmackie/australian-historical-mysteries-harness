# Assumptions log · Case 002 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** All positions, times and sources are invented.

Each assumption records its value, why it is needed, and whether the result is
sensitive to it.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-D01 | Earth model | spherical great circle, R = 6371.0088 km | Standard-library implementation, shared with the wreck plugin | Small over tens of kilometres; stated in `navigation.py` |
| A-D02 | Start position and time | -33.5, 151.5 at 2024-03-01T00:00:00 UTC | Invented last-known position; it is an input, not a conclusion | Moved by the start-position sensitivity run |
| A-D03 | Environment series | synthetic hourly wind and current values, 48 h | No live weather is used or invented; the series stands behind [S:SRC-D003] | Varied by wind factor and start time in `drift_sensitivity.csv` |
| A-D04 | Leeway fraction | 0.03 | A generic floating-debris assumption, not a measurement | Varied in `drift_sensitivity.csv` |
| A-D05 | Wind and current factors | 1.0 each | The configured model is used as-is | Varied in `drift_sensitivity.csv` |
| A-D06 | Sighting times | sample-aligned whole hours | Keeps the zero-order-hold environment lookup reproducible | A sighting outside the environment window is rejected, not clipped |
| A-D07 | Sighting positions | invented around the simulated track: 2 km, 18 km and 45 km offsets | Gives one near, one moderate and one far report for ranking | The ranking is the measured output; it is not evidence about any real event |
| A-D08 | Public precision | 2 decimal places | The case is synthetic; real vulnerable sites would use 1 decimal or be withheld | Enforced by the verifier redaction scan |
| A-D09 | Candidate input | `inputs/sightings.csv` | The drift plugin ranks sightings, not wreck candidates | `candidates.csv` is kept as a header-only copy of the wreck header so the case directory shape stays uniform; it is not read |

## Open assumptions to test in a real case

- Real last-known position and time, with an uncertainty statement.
- Measured wind and current values from a dated source, not invented ones.
- Object-specific leeway coefficients instead of a generic debris value.
- Whether a sighting is the same material or unrelated flotsam.
