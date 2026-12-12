# Sceptic report · Case 003 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** This pass attacks the invented case to
> test the aviation-loss workflow. It is not a historical review.

| id | severity | finding | evidence | test that would resolve it |
| --- | --- | --- | --- | --- |
| SA-01 | note | The near candidate ranks first partly because it was placed on the route. The position is an input, so proximity is not independent confirmation. | `results/ranked.csv`, rank 1 | Use a real candidate position from an independent record. |
| SA-02 | note | The far candidate ranks last because it is beyond the endurance range. This checks the elimination rule and its ordering, not any real loss. | `results/ranked.csv`, eliminated yes | Repeat with a documented fuel load. |
| SA-03 | weakens | The model is a straight-line corridor with no wind, drift or dead reckoning. A real aircraft can leave the route. | plugin docstring | Add a dated wind field and a drift model. |
| SA-04 | weakens | The along/perpendicular split is a planar approximation in the tangent plane at the route start. | assumption A-A08 | Compare with a full great-circle cross-track computation. |
| SA-05 | note | The endurance circle is a feasibility bound, not a search area. Candidates inside it are possible, not probable. | `reconstruction.json` | Treat it as a filter, then rank by further evidence. |
| SA-06 | note | All sources come from one fictional office family. They are not independent. | `SRC-A001` to `SRC-A003` | Cross-check with an independent record. |

## Alternative explanations

- The candidates are unrelated debris that happens to lie near the route.
- The last-known position or time is wrong, which moves every distance.
- The endurance figure is wrong, which changes the eliminated set.

None of these alternatives can be resolved with synthetic data. The case
tests that the harness reports them reproducibly; it does not resolve them.
