# Sceptic report · Case 002 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** This pass attacks the invented case to
> test the drift-reconstruction workflow. It is not a historical review.

| id | severity | finding | evidence | test that would resolve it |
| --- | --- | --- | --- | --- |
| SD-01 | note | The near report ranks first partly because it was placed 2 km from the modelled track. The sighting position is an input, so proximity is not independent confirmation. | `results/sightings_ranked.csv`, miss 2.00 km | Use a real reported position and an independent observer record. |
| SD-02 | note | The far report ranks last by construction: it was placed 45 km from the track. This checks the ranking arithmetic, not any real drift. | miss 45.00 km vs 18.00 km | Repeat with real sightings whose positions were not derived from the model. |
| SD-03 | weakens | The environment series is invented and smooth. Real wind and current fields are neither. | `inputs/environment.csv` | Use reanalysis or measured values with their own uncertainty. |
| SD-04 | weakens | The leeway fraction (0.03) is a generic debris assumption, not a measured coefficient. | assumption A-D04 | Use object-specific leeway coefficients. |
| SD-05 | note | The endpoint spread from the sensitivity runs shows how much the answer moves when one input changes. | `results/drift_sensitivity.csv` | Compare the spread with the sighting miss distances. |
| SD-06 | note | A small miss distance is a property of the invented data and this simple model, not evidence about any vessel or debris field. | `claim.md` | Repeat the pass with real sources before drawing any conclusion. |

## Alternative explanations

- The sightings are unrelated flotsam that happens to lie near the track.
- The last-known position or time is wrong, which shifts every prediction.
- Wind and current values at the object, not at 10 m, differ from the series.

None of these alternatives can be resolved with synthetic data. The case
tests that the harness reports them reproducibly; it does not resolve them.
