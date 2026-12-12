# Sceptic report · Case 007 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** This pass attacks the invented case to
> test the overland-expedition workflow. It is not a historical review.

| id | severity | finding | evidence | test that would resolve it |
| --- | --- | --- | --- | --- |
| SO-01 | note | The camp relic ranks first partly because it was placed on the route. The position is an input, so proximity is not independent confirmation. | `results/ranked.csv`, rank 1 | Use a real find position from an independent record. |
| SO-02 | note | The distant relic ranks last because it is beyond the daily reach by its find date. This checks the elimination rule and its ordering, not any real loss. | `results/ranked.csv`, eliminated yes | Repeat with a documented find date and travel rate. |
| SO-03 | weakens | The model is a straight-line corridor with no terrain, water, food, weather, injury or detour. A real party can leave the route or stop. | plugin docstring | Add dated terrain and water records and a detour model. |
| SO-04 | weakens | The route projection is a planar approximation in the tangent plane at the first route point, and the segment vertices are where the error is largest. | assumption A-O08 | Compare with a full great-circle cross-track computation. |
| SO-05 | note | The reach circle is a feasibility bound, not a search area. Finds inside it are possible, not probable. | `reconstruction.json` | Treat it as a filter, then rank by further evidence. |
| SO-06 | note | The find dates are invented and one day of error changes the reach bound by 25 km. | `inputs/finds.csv` | Use documented find dates with uncertainty. |
| SO-07 | note | All sources come from one fictional office family. They are not independent. | `SRC-O001` to `SRC-O003` | Cross-check with an independent record. |

## Alternative explanations

- The relics are unrelated objects that happen to lie near the route.
- The last-known position or date is wrong, which moves every distance and
  every reach bound.
- The daily travel figure is wrong, which changes the eliminated set.

None of these alternatives can be resolved with synthetic data. The case
tests that the harness reports them reproducibly; it does not resolve them.
