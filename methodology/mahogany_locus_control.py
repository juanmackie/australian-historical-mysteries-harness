#!/usr/bin/env python3
"""Locus control for Case 009 (the Mahogany Ship), using the reconstruction method.

Run: python methodology/mahogany_locus_control.py

What it does
------------
Takes the only bearing-and-distance statement in the Mahogany Ship record
(``Portland Guardian``, 29 October 1847: a wreck "about two miles on the Belfast
side of Warrnambool") and turns it into a position with an uncertainty radius,
using :mod:`src.navigation`. It then reports the distance from that position to
each named place from the literature that a modern gazetteer can locate.

It also records why the geomagnetic step of the method does not apply here:

* no account in the record gives a compass bearing (they give transits and
  distances), and a transit between two fixed landmarks is declination-free;
* IGRF starts in 1900, so the 1847 and 1890 accounts cannot be corrected even
  if they did give a compass bearing. The tool evaluates those dates and prints
  the model's refusal instead of a number.

This is a control, not a case. It publishes no site and identifies no wreck.

Exit status
-----------
0 when both unit readings place the sector west of Levys Point and east of
Illowa (the finding the note records), and 1 when they do not. A 1 means the
note is out of date.

Stdlib only; no network; the coordinates and field values below are recorded
inputs, not fetched at run time.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.navigation import (  # noqa: E402
    BearingDistance,
    ReferencePoint,
    haversine_km,
    initial_bearing_deg,
    nautical_miles_to_km,
    reconstruct,
    statute_miles_to_km,
)

#: OpenStreetMap via Nominatim, accessed 2026-12-13. Coordinates are place
#: centroids, not survey marks; the note states the error this implies.
WARRNAMBOOL = ReferencePoint("Warrnambool", -38.3826242, 142.4814199)
BELFAST = ReferencePoint("Port Fairy (Belfast)", -38.3855117, 142.2366722)
PLACES: tuple[tuple[str, float, float], ...] = (
    ("Levys Point", -38.3947666, 142.4576770),
    ("Dennington", -38.3551660, 142.4336418),
    ("Illowa", -38.3282317, 142.4021826),
    ("Tower Hill", -38.3173723, 142.3610560),
)

#: The reported distance. "Miles" in an 1847 Victorian newspaper is normally
#: statute miles; the nautical reading is tested, not assumed away.
REPORTED_MILES = 2.0
BEARING_UNCERTAINTY_DEG = 10.0
DISTANCE_UNCERTAINTY_KM = statute_miles_to_km(0.5)

#: IGRF values at Warrnambool, evaluated 2026-12-13 with ppigrf 2.2.0.
#: The two historical dates are outside the model's range and print as refused.
DECLINATIONS: tuple[tuple[str, str | None], ...] = (
    ("1900-01-01", "+7.09"),
    ("1910-06-01", "+7.02"),
    ("1890-04-17", None),
    ("1847-10-29", None),
)


def readings() -> list[dict[str, object]]:
    bearing = initial_bearing_deg(
        WARRNAMBOOL.lat, WARRNAMBOOL.lon, BELFAST.lat, BELFAST.lon
    )
    rows = []
    for unit, to_km in (
        ("statute", statute_miles_to_km),
        ("nautical", nautical_miles_to_km),
    ):
        observation = BearingDistance(
            WARRNAMBOOL,
            bearing,
            to_km(REPORTED_MILES),
            bearing_type="true",
            bearing_uncertainty_deg=BEARING_UNCERTAINTY_DEG,
            distance_uncertainty_km=DISTANCE_UNCERTAINTY_KM,
        )
        position = reconstruct(observation)
        rows.append(
            {
                "unit": unit,
                "lat": position.lat,
                "lon": position.lon,
                "radius_km": position.uncertainty_radius_km,
                "distances": [
                    (name, haversine_km(position.lat, position.lon, lat, lon))
                    for name, lat, lon in PLACES
                ],
            }
        )
    return rows


def main() -> int:
    bearing = initial_bearing_deg(
        WARRNAMBOOL.lat, WARRNAMBOOL.lon, BELFAST.lat, BELFAST.lon
    )
    print("Case 009 locus control - the 1847 Portland Guardian report")
    print(
        f"reference point    {WARRNAMBOOL.name} "
        f"{WARRNAMBOOL.lat:.5f}, {WARRNAMBOOL.lon:.5f} (OSM administrative centre)"
    )
    print(
        f"direction taken    {BELFAST.name} "
        f"{BELFAST.lat:.5f}, {BELFAST.lon:.5f}"
    )
    print(
        f"bearing used       {bearing:.2f} deg (Warrnambool to Belfast), "
        f"+-{BEARING_UNCERTAINTY_DEG:.0f}"
    )
    print(
        f"reported distance  about {REPORTED_MILES:.0f} miles, unit not stated; "
        f"+-{DISTANCE_UNCERTAINTY_KM / 1.609344:.1f} statute miles"
    )
    print()

    results = readings()
    header = (
        f"{'unit':8} {'reconstructed':20} {'radius':7} "
        + " ".join(f"{name:>13}" for name, _, _ in PLACES)
    )
    print(header)
    print("-" * len(header))
    for row in results:
        distances = " ".join(f"{value:10.2f} km" for _, value in row["distances"])
        print(
            f"{row['unit']:8} {row['lat']:8.2f},{row['lon']:9.2f}  "
            f"{row['radius_km']:5.2f} km {distances}"
        )
    print()

    print("Declination at Warrnambool (IGRF):")
    for date, value in DECLINATIONS:
        if value is None:
            print(f"  {date}  not computable: IGRF starts in 1900")
        else:
            print(f"  {date}  {value} deg")
    print()

    levys = next(value for name, value in results[0]["distances"] if name == "Levys Point")
    illowa = next(value for name, value in results[0]["distances"] if name == "Illowa")
    west_of_levys = all(row["lon"] < PLACES[0][2] for row in results)
    east_of_illowa = all(row["lon"] > PLACES[2][2] for row in results)
    print(
        f"RESULT: both unit readings place the 1847 report west of Levys Point "
        f"({levys:.2f} km away by the statute reading) and east of Illowa "
        f"({illowa:.2f} km away), in the Armstrong Bay stretch."
    )
    print(
        "No compass bearing appears in the record, and IGRF cannot reach 1847, "
        "so the field reconstruction adds nothing to this locus."
    )
    if not (west_of_levys and east_of_illowa):
        print("OUT OF DATE: the sector moved; update methodology/mahogany-locus-control.md.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
