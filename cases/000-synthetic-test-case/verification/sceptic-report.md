# Sceptic report · Case 000

> **SYNTHETIC - NOT A REAL CLAIM.** This pass attacks the invented case to
> test the workflow. It is not a historical review.

| id | severity | finding | evidence | test that would resolve it |
| --- | --- | --- | --- | --- |
| S-01 | note | Alpha leads partly because its invented position is nearest. The register position is an input, so proximity is not independent confirmation. | `results/ranked.csv`, distance 2.0 km | Use a real register position and an independent survey. |
| S-02 | note | Echo (no date, no cargo, no source id) outranks Bravo because unknown fields are neutral while Bravo actively conflicts on type and cargo. | totals 17.42 vs 13.49 | Change the unknown-evidence policy and check whether the order is stable. |
| S-03 | weakens | The declination comes from one invented source with ±0.5°. | `SRC-0002` | Obtain a second independent value or a documented field model. |
| S-04 | weakens | The register entries all come from one fictional register. They are not independent of each other. | `SRC-0003` to `SRC-0006` | Cross-check each entry against a survey record or a newspaper loss report. |
| S-05 | note | The Earth model is spherical. An ellipsoidal geodesic would differ slightly. | assumption A-001 | Recompute with a geodesic library on a real case. |
| S-06 | note | The drift leeway fraction (0.03) is an assumption, and the endpoint spread is about 10.5 km. | `results/drift_sensitivity.csv` | Use object-specific leeway coefficients and compare with observed debris. |
| S-07 | note | The high score of Alpha is a property of invented data, not evidence about any vessel. | `claim.md` | Repeat the pass with real sources before drawing any conclusion. |

## Alternative explanations

- The invented report names a different reference point than assumed.
- The bearing is true, not magnetic, which would shift the position by 8.5°.
- The distance is in statute miles, not nautical miles, which would shorten it
  by about 2.8 km.
- The candidates are unrelated wrecks inside a busy invented search area.

## Verdict

No finding kills the **synthetic pipeline**, because the case tests software
behaviour and not a historical claim. The weakest remaining link is that every
source is invented. That link can only be resolved by a real pilot.
