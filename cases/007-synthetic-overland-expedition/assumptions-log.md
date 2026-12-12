# Assumptions log · Case 007 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** All positions, routes and sources are invented.

Each assumption records its value, why it is needed, and whether the result is
sensitive to it.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-O01 | Earth model | spherical great circle, R = 6371.0088 km | Standard-library implementation, shared with the other plugins | Small over the few hundred kilometres here; stated in `navigation.py` |
| A-O02 | Last-known position and date | -25.00, 135.00 on 1935-06-01 | Invented input; it is not a conclusion | Every distance and every day count is measured from it |
| A-O03 | Planned route | four waypoints, 241.3 km | Invented polyline | The corridor, along-track and overshoot terms depend on it |
| A-O04 | Daily travel | 25 km per day | Invented movement value | Multiplied by days elapsed into the reach bound |
| A-O05 | Search cut-off | 1935-06-15 (14 days) | Invented search date | The published reach circle is 350.0 km |
| A-O06 | Corridor width and scale | corridor_width_km is published metadata only (not used in scoring); corridor term uses the 25 km Gaussian scale | Invented policy values | The corridor term; the off-route find is 60.3 km from the route |
| A-O07 | Weights | corridor 40, reach 40, along-track 20 | Plugin defaults, case policy, not truth | Ranking margin; weights are shown in `reconstruction.json` |
| A-O08 | Route projection | planar tangent plane anchored at the first route point, constants 110.57 km/deg latitude and 111.32 km/deg longitude at the equator | v1 approximation, documented in the plugin | Over 241 km the error is small; it grows for long routes |
| A-O09 | Find positions | FIND-001 120.6 km from last known / 0.3 km perp; FIND-002 182.2 km / 60.3 km perp; FIND-003 528.4 km / 291.9 km perp | Placed by running the plugin geometry; measured values, not survey data | The ranking is the measured output, not evidence about any real event |
| A-O10 | Public precision | 2 decimal places for the model, 2 for finds | The case is synthetic | Enforced by the verifier redaction scan |
| A-O11 | Terrain, water and detours | none | Deferred in v1; no such data is invented | The off-route hypothesis H-O002 is under-scored by design |

## Open assumptions to test in a real case

- A real last-known position and date, with an uncertainty statement.
- A measured daily travel rate, with a source.
- Terrain, water and food along the route, from dated records.
- Whether a relic belongs to this party or to another traveller.
