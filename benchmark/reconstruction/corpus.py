"""Synthetic bearing-reconstruction scenarios with the truth known.

**SYNTHETIC.** Every position below is generated, not observed. The corpus
exists so the reconstruction (:func:`src.vetamore.analyse_reports`) can be
measured against positions that are known by construction.

Each scenario picks a true position, places two to four reference points at
a stated bearing and distance from it, and then *reports* those observations
the way a historical account does:

- the bearing is rounded to a compass point (32-point, 11.25°, or 16-point,
  22.5°);
- the distance is rounded to whole miles, in nautical or statute miles;
- the bearing is written true, or written magnetic with a stated declination.

So the truth is exact and the fallibility is documented. A reconstruction
that recovers the convention, the unit and the position is doing what the
technique claims; one that cannot is measured as falling short.
"""

from __future__ import annotations

import random
from typing import Any

from src.navigation import destination_point, normalise_bearing

KM_PER_NAUTICAL_MILE = 1.852
KM_PER_STATUTE_MILE = 1.609344
SCENARIOS = 60


def _build(rng: random.Random) -> list[dict[str, Any]]:
    scenarios: list[dict[str, Any]] = []
    for index in range(SCENARIOS):
        truth_lat = rng.uniform(-45.0, -10.0)
        truth_lon = rng.uniform(110.0, 155.0)
        declination_deg = round(rng.uniform(0.0, 12.0), 1)
        convention = rng.choice(["true", "magnetic"])
        unit = rng.choice(["nautical", "statute"])
        step = rng.choice([11.25, 22.5])
        km_per_mile = (
            KM_PER_NAUTICAL_MILE if unit == "nautical" else KM_PER_STATUTE_MILE
        )
        reports = []
        for order in range(rng.choice([2, 2, 3, 3, 4])):
            distance_km = rng.uniform(15.0, 150.0)
            bearing_true = rng.uniform(0.0, 360.0)
            ref_lat, ref_lon = destination_point(
                truth_lat,
                truth_lon,
                normalise_bearing(bearing_true + 180.0),
                distance_km,
            )
            reported_true = normalise_bearing(round(bearing_true / step) * step)
            reported = (
                reported_true
                if convention == "true"
                else normalise_bearing(reported_true - declination_deg)
            )
            miles = max(1, round(distance_km / km_per_mile))
            reports.append(
                {
                    "reference_name": f"R{index}-{order}",
                    "reference_lat": ref_lat,
                    "reference_lon": ref_lon,
                    "bearing_deg": reported,
                    "distance": float(miles),
                    "unit": unit,
                }
            )
        scenarios.append(
            {
                "scenario_id": f"S{index:03d}",
                "truth_lat": truth_lat,
                "truth_lon": truth_lon,
                "declination_deg": declination_deg,
                "reported_convention": convention,
                "reported_unit": unit,
                "compass_step_deg": step,
                "reports": reports,
            }
        )
    return scenarios


CASES: tuple[dict[str, Any], ...] = tuple(_build(random.Random(20261213)))


def scenario(index: int) -> dict[str, Any]:
    return CASES[index]


def report_count() -> int:
    return sum(len(case["reports"]) for case in CASES)
