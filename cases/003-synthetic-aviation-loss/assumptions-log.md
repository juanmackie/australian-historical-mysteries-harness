# Assumptions log · Case 003 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** All positions, routes and sources are invented.

Each assumption records its value, why it is needed, and whether the result is
sensitive to it.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-A01 | Earth model | spherical great circle, R = 6371.0088 km | Standard-library implementation, shared with the other plugins | Small over the few hundred kilometres here; stated in `navigation.py` |
| A-A02 | Last-known position and time | -34.20, 150.80 at 1931-04-02T06:15:00 | Invented input; it is not a conclusion | Every distance is measured from it |
| A-A03 | Planned route | -34.20, 150.80 to -33.40, 151.60 (115.7 km, bearing 39.9°) | Invented one-segment route | The corridor and along-track terms depend on it |
| A-A04 | Cruise speed | 140 km/h | Invented performance value | Multiplied into the maximum range |
| A-A05 | Endurance | 3 h | Invented performance value | Maximum range 420 km; the far candidate is 460 km away |
| A-A06 | Corridor width and scale | 25 km nominal half-width; 20 km Gaussian scale | Invented policy values | The corridor term; the mid candidate is 55 km off route |
| A-A07 | Weights | corridor 40, range 40, along-track 20 | Case policy, not truth | Ranking margin; weights are shown in `reconstruction.json` |
| A-A08 | Along/perpendicular split | planar components in the tangent plane at the route start | v1 approximation, documented in the plugin | Over 115 km the error is small; it grows for long routes |
| A-A09 | Candidate positions | NEAR 70.0 km / 0.0 km perp; MID 105.2 km / 55.0 km perp; FAR 460.0 km / 0.0 km perp | Placed by running the plugin geometry; measured values, not survey data | The ranking is the measured output, not evidence about any real event |
| A-A10 | Public precision | 2 decimal places for the model, 2 for candidates | The case is synthetic | Enforced by the verifier redaction scan |
| A-A11 | Wind and drift | none | Deferred in v1; no wind data is invented | The off-route hypothesis H-A002 is under-scored by design |

## Open assumptions to test in a real case

- A real last-known position and time, with an uncertainty statement.
- A measured fuel load and endurance, with a source.
- Wind and drift over the flight, from a dated weather record.
- Whether a candidate is wreckage of this aircraft or unrelated material.
