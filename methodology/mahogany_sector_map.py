#!/usr/bin/env python3
"""Where on the coast is the 1847 sector? (Case 009, rounded public figure.)

Run: python methodology/mahogany_sector_map.py [--out PATH]

Draws Warrnambool, the named places from the literature, and the two
convention sectors for the 1847 report, using the repository's map writer.
Public coordinates are rounded to two decimals; the figure carries the sector
radius, not a site.

This is a public figure on purpose: the numbers behind it are recorded inputs
in methodology/mahogany-locus-control.md, not fetched at run time.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.geo_output import MapPoint, MapPolygon, MapRay, round_coordinate, write_svg_map  # noqa: E402
from src.navigation import (  # noqa: E402
    BearingDistance,
    ReferencePoint,
    haversine_km,
    initial_bearing_deg,
    nautical_miles_to_km,
    reconstruct,
    statute_miles_to_km,
)

WARRNAMBOOL = ReferencePoint("Warrnambool", -38.3826242, 142.4814199)
BELFAST = ReferencePoint("Port Fairy (Belfast)", -38.3855117, 142.2366722)
PLACES = (
    ("Levys Point", -38.3947666, 142.4576770),
    ("Dennington", -38.3551660, 142.4336418),
    ("Illowa", -38.3282317, 142.4021826),
    ("Tower Hill", -38.3173723, 142.3610560),
)
CENTRE = (-38.36, 142.42)
EXTENT_KM = 16.0


def _rounded(lat: float, lon: float) -> tuple[float, float]:
    return round_coordinate(lat), round_coordinate(lon)


def readings() -> list[dict[str, object]]:
    bearing = initial_bearing_deg(WARRNAMBOOL.lat, WARRNAMBOOL.lon, BELFAST.lat, BELFAST.lon)
    rows = []
    for unit, to_km in (("statute", statute_miles_to_km), ("nautical", nautical_miles_to_km)):
        observation = BearingDistance(
            WARRNAMBOOL,
            bearing,
            to_km(2.0),
            bearing_type="true",
            bearing_uncertainty_deg=10.0,
            distance_uncertainty_km=statute_miles_to_km(0.5),
        )
        position = reconstruct(observation)
        rows.append(
            {
                "unit": unit,
                "lat": position.lat,
                "lon": position.lon,
                "radius_km": position.uncertainty_radius_km,
                "ring": position.uncertainty_polygon,
            }
        )
    return rows


def build(output: Path) -> Path:
    rows = readings()
    points = [
        MapPoint(_rounded(WARRNAMBOOL.lat, WARRNAMBOOL.lon)[0], _rounded(WARRNAMBOOL.lat, WARRNAMBOOL.lon)[1], "Warrnambool", "reference"),
        MapPoint(_rounded(BELFAST.lat, BELFAST.lon)[0], _rounded(BELFAST.lat, BELFAST.lon)[1], "Port Fairy (Belfast)", "reference"),
    ]
    for name, lat, lon in PLACES:
        rlat, rlon = _rounded(lat, lon)
        points.append(MapPoint(rlat, rlon, name, "candidate"))
    for row in rows:
        rlat, rlon = _rounded(float(row["lat"]), float(row["lon"]))
        points.append(
            MapPoint(rlat, rlon, f"1847 report ({row['unit']} miles)", "reconstructed")
        )

    polygons = []
    for row in rows:
        ring = tuple(_rounded(lat, lon) for lat, lon in row["ring"])  # type: ignore[arg-type]
        polygons.append(
            MapPolygon(ring, f"1847 report, {row['unit']} miles", "uncertainty")
        )

    bearing = initial_bearing_deg(WARRNAMBOOL.lat, WARRNAMBOOL.lon, BELFAST.lat, BELFAST.lon)
    ray = MapRay(
        _rounded(WARRNAMBOOL.lat, WARRNAMBOOL.lon)[0],
        _rounded(WARRNAMBOOL.lat, WARRNAMBOOL.lon)[1],
        bearing,
        haversine_km(WARRNAMBOOL.lat, WARRNAMBOOL.lon, BELFAST.lat, BELFAST.lon),
        "towards Belfast",
    )

    write_svg_map(
        output,
        title="Case 009 locus: the 1847 report as a sector",
        subtitle="1847 Portland Guardian distance, rounded to two decimals; a stretch of coast, not a site",
        center_lat=CENTRE[0],
        center_lon=CENTRE[1],
        extent_km=EXTENT_KM,
        points=points,
        polygons=polygons,
        rays=(ray,),
        caption=(
            "Two statute miles from Warrnambool towards Belfast (269 deg, +/-10 deg, "
            "+/-0.5 mile) puts the 1847 wreck about 1.7 km west of Levys Point with a "
            "1.4 km radius; the nautical reading moves it 0.5 km west, inside that "
            "uncertainty. See methodology/mahogany-locus-control.md."
        ),
        width=880,
        height=560,
    )
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        default=str(ROOT / "cases" / "009-mahogany-ship" / "figures" / "mahogany_sector.svg"),
    )
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    build(out)
    print(f"wrote {out} ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
