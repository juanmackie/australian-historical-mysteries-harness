#!/usr/bin/env python3
"""Bearing-reconstruction control: the SS Vedamore record, 7 February 1917.

Run: python methodology/vedamore_control.py

Why this exists
---------------
Every case in this repository is synthetic or scoping-only, so nothing showed
that the reconstruction code reproduces a real, independently published
position. The SS Vedamore loss has both a prose description ("20 miles west of
Fastnet Rock") and a recorded position (51.17N 10.03W), which makes it a usable
control: the two should agree under some stated convention, and the result says
whether the record is internally consistent.

This is a control, not a case. It ranks no candidates, identifies no wreck and
publishes no new position. It exercises :mod:`src.navigation` through its public
functions only.

Inputs and their provenance are recorded in ``methodology/vedamore-control.md``.

Exit status
-----------
0 when the recorded position remains unexplained by every convention (the
finding the note documents), and 1 when some convention lands inside its own
uncertainty radius. A 1 means the note is out of date, not that the code broke.

Stdlib only; no network; no third-party runtime dependency.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.navigation import (  # noqa: E402
    BearingDistance,
    Declination,
    ReferencePoint,
    compass_to_true,
    haversine_km,
    initial_bearing_deg,
    nautical_miles_to_km,
    reconstruct,
    statute_miles_to_km,
)

#: Fastnet Rock, from the Wikipedia lighthouse record (51.39328N 9.60494W).
FASTNET = ReferencePoint("Fastnet Rock", 51.39328, -9.60494)
#: The loss position recorded by the wrecksite.eu entry reproduced on
#: theyard.info. Read from a page, not sighted on a chart.
RECORDED = (51.17, -10.03)
#: IGRF declination at Fastnet Rock for 1917-02-07. The evaluation method and
#: its checks are in the note; the value is a recorded input, not computed here.
DECLINATION = Declination(
    value_deg=-19.31,
    uncertainty_deg=0.5,
    source="IGRF-14 via ppigrf 2.2.0, evaluated 2026-12-13",
    date="1917-02-07",
    place="Fastnet Rock (51.39328, -9.60494)",
)
#: The prose description: a due-west direction, distance in unspecified miles.
REPORTED_BEARING_DEG = 270.0
REPORTED_DISTANCE_MILES = 20.0
#: Reading uncertainty: half a point on the compass, one mile of rounding.
BEARING_UNCERTAINTY_DEG = 5.0
DISTANCE_UNCERTAINTY_KM = nautical_miles_to_km(1.0)

NM = 1.852


def flows() -> list[dict[str, object]]:
    """Reconstruct the report under each bearing and distance convention."""
    results = []
    for bearing_type in ("true", "magnetic"):
        for unit, to_km in (
            ("nautical", nautical_miles_to_km),
            ("statute", statute_miles_to_km),
        ):
            observation = BearingDistance(
                FASTNET,
                REPORTED_BEARING_DEG,
                to_km(REPORTED_DISTANCE_MILES),
                bearing_type=bearing_type,
                bearing_uncertainty_deg=BEARING_UNCERTAINTY_DEG,
                distance_uncertainty_km=DISTANCE_UNCERTAINTY_KM,
            )
            position = reconstruct(
                observation, DECLINATION if bearing_type == "magnetic" else None
            )
            error_km = haversine_km(position.lat, position.lon, *RECORDED)
            results.append(
                {
                    "bearing_type": bearing_type,
                    "unit": unit,
                    "lat": position.lat,
                    "lon": position.lon,
                    "true_bearing_deg": position.true_bearing_deg,
                    "error_nm": error_km / NM,
                    "radius_nm": position.uncertainty_radius_km / NM,
                    "within": error_km <= position.uncertainty_radius_km,
                }
            )
    return results


def main() -> int:
    bearing_to_record = initial_bearing_deg(FASTNET.lat, FASTNET.lon, *RECORDED)
    distance_to_record = haversine_km(FASTNET.lat, FASTNET.lon, *RECORDED) / NM
    print("SS Vedamore control - reported '20 miles west of Fastnet Rock'")
    print(f"reference point      {FASTNET.name} {FASTNET.lat:.5f}, {FASTNET.lon:.5f}")
    print(f"recorded position    {RECORDED[0]:.2f}N {abs(RECORDED[1]):.2f}W")
    print(
        f"record relative to   bearing {bearing_to_record:.1f} deg, "
        f"distance {distance_to_record:.1f} nm"
    )
    print(
        f"declination 1917     {DECLINATION.value_deg:+.2f} deg "
        f"(+-{DECLINATION.uncertainty_deg:.2f}), true = magnetic + D"
    )
    print(
        "a magnetic 270 deg reads as "
        f"{compass_to_true(REPORTED_BEARING_DEG, DECLINATION):.2f} deg true"
    )
    print()
    header = f"{'bearing':8} {'unit':9} {'reconstructed':18} {'true brg':9} {'err nm':7} {'radius':7}"
    header = header.rstrip()
    print(header)
    print("-" * len(header))
    results = flows()
    for row in results:
        print(
            f"{row['bearing_type']:8} {row['unit']:9} "
            f"{row['lat']:7.3f}N {abs(row['lon']):7.3f}W  "
            f"{row['true_bearing_deg']:7.1f} deg "
            f"{row['error_nm']:7.1f} {row['radius_nm']:7.1f}"
        )
    print()
    inside = [row for row in results if row["within"]]
    if inside:
        for row in inside:
            print(
                f"UNEXPLAINED FAILURE: the {row['bearing_type']}/{row['unit']} reading "
                f"lands inside its uncertainty radius. Update methodology/vedamore-control.md."
            )
        return 1
    closest = min(results, key=lambda row: row["error_nm"])
    print(
        f"RESULT: no convention reproduces the recorded position within its own "
        f"uncertainty. Closest is the {closest['bearing_type']}/{closest['unit']} reading "
        f"at {closest['error_nm']:.1f} nm (radius {closest['radius_nm']:.1f} nm)."
    )
    print(
        "The recorded position lies south-west of Fastnet, so 'west' in the prose "
        "is a coarse description, not a bearing."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
