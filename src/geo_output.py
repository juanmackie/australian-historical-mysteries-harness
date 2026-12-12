"""Mapping exports and the public-coordinate redaction boundary.

Two rules are enforced here:

1. Public outputs never contain the precise fields ``position_lat`` /
   ``position_lon``. Those belong to private, gitignored register imports.
2. Public coordinates are rounded. The default is two decimal places
   (about 1 km); vulnerable wrecks or heritage sites should use one decimal
   place or be withheld entirely.

``assert_public_safe`` is the executable check used by the verifier. It walks a
JSON-like payload and rejects forbidden keys or over-precise coordinate values.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from html import escape
from math import cos, radians
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from src.navigation import destination_point

PUBLIC_DECIMALS = 2
SENSITIVE_DECIMALS = 1
FORBIDDEN_PUBLIC_KEYS = (
    "position_lat",
    "position_lon",
    "precise_lat",
    "precise_lon",
    "restricted_lat",
    "restricted_lon",
)

_COORDINATE_TOKENS = {"lat", "lon", "latitude", "longitude"}


class PublicCoordinateError(ValueError):
    """Raised when a public payload would leak a precise coordinate."""


def round_coordinate(value: float, decimals: int = PUBLIC_DECIMALS) -> float:
    if decimals < 0:
        raise ValueError("decimals must be non-negative")
    return round(float(value), decimals)


def redact_latlon(
    lat: float, lon: float, decimals: int = PUBLIC_DECIMALS
) -> tuple[float, float]:
    """Return a rounded public latitude/longitude pair."""
    return round_coordinate(lat, decimals), round_coordinate(lon, decimals)


def decimal_places(value: float) -> int:
    """Number of decimal places in the shortest representation of ``value``."""
    exponent = Decimal(str(value)).as_tuple().exponent
    return max(0, -int(exponent))


def is_redacted(value: float, max_decimals: int = PUBLIC_DECIMALS) -> bool:
    return decimal_places(value) <= max_decimals


def looks_like_coordinate_key(key: str) -> bool:
    tokens = re.split(r"[^a-z0-9]+", key.lower())
    return any(token in _COORDINATE_TOKENS for token in tokens)


def assert_public_safe(
    payload: object,
    max_decimals: int = PUBLIC_DECIMALS,
    forbidden_keys: Sequence[str] = FORBIDDEN_PUBLIC_KEYS,
) -> None:
    """Raise :class:`PublicCoordinateError` if ``payload`` leaks precision."""
    forbidden = {key.lower() for key in forbidden_keys}

    def walk(node: object, path: str) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                key_text = str(key)
                where = f"{path}.{key_text}" if path else key_text
                if key_text.lower() in forbidden:
                    raise PublicCoordinateError(f"forbidden precise field at {where}")
                if key_text.lower() == "coordinates":
                    _check_numbers(value, where, max_decimals)
                elif looks_like_coordinate_key(key_text):
                    _check_numbers(value, where, max_decimals)
                walk(value, where)
        elif isinstance(node, (list, tuple)):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")

    def _check_numbers(value: object, where: str, limit: int) -> None:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not is_redacted(float(value), limit):
                raise PublicCoordinateError(
                    f"{where}={value!r} has more than {limit} decimal places"
                )
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                _check_numbers(item, f"{where}[{index}]", limit)

    walk(payload, "")


def point_feature(
    lat: float,
    lon: float,
    properties: Mapping[str, object] | None = None,
    decimals: int = PUBLIC_DECIMALS,
) -> dict[str, object]:
    """A GeoJSON Point feature with rounded public coordinates."""
    public_lat, public_lon = redact_latlon(lat, lon, decimals)
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [public_lon, public_lat]},
        "properties": dict(properties or {}),
    }


def uncertainty_circle(
    lat: float,
    lon: float,
    radius_km: float,
    points: int = 32,
    decimals: int = PUBLIC_DECIMALS,
) -> list[list[float]]:
    """A closed GeoJSON ring approximating a circle of uncertainty.

    Coordinates are rounded to the public precision, so a small circle may
    look coarse. That is deliberate: the public output is a search-priority
    area, not a fix.
    """
    if radius_km < 0:
        raise ValueError("radius must be non-negative")
    if points < 8:
        raise ValueError("circle needs at least 8 points")
    ring: list[list[float]] = []
    for index in range(points):
        bearing = 360.0 * index / points
        point_lat, point_lon = destination_point(lat, lon, bearing, radius_km)
        public_lat, public_lon = redact_latlon(point_lat, point_lon, decimals)
        ring.append([public_lon, public_lat])
    ring.append(ring[0])
    return ring


def polygon_feature(
    ring: Sequence[Sequence[float]],
    properties: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """A GeoJSON Polygon feature from a ring of [lon, lat] points."""
    return {
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [list(map(list, ring))]},
        "properties": dict(properties or {}),
    }


def feature_collection(features: Iterable[Mapping[str, object]]) -> dict[str, object]:
    return {"type": "FeatureCollection", "features": [dict(item) for item in features]}


def write_json(path: str | Path, payload: object) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def write_public_geojson(
    path: str | Path,
    payload: Mapping[str, object],
    max_decimals: int = PUBLIC_DECIMALS,
) -> None:
    assert_public_safe(payload, max_decimals=max_decimals)
    write_json(path, payload)


def write_csv(
    path: str | Path,
    rows: Iterable[Mapping[str, object]],
    fieldnames: Sequence[str] | None = None,
) -> None:
    materialised = [dict(row) for row in rows]
    if fieldnames is None:
        if not materialised:
            raise ValueError("fieldnames are required when there are no rows")
        fieldnames = list(materialised[0].keys())
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(materialised)


def public_candidate_rows(
    rows: Iterable[Mapping[str, object]],
    decimals: int = SENSITIVE_DECIMALS,
) -> list[dict[str, object]]:
    """Strip precise coordinates from candidate rows for public export.

    The precise fields stay in the private register import. Public rows carry
    only rounded coordinates and a statement of their precision.
    """
    output: list[dict[str, object]] = []
    for row in rows:
        lat = row.get("position_lat", row.get("public_lat"))
        lon = row.get("position_lon", row.get("public_lon"))
        if lat is None or lon is None:
            raise ValueError(f"candidate {row.get('candidate_id')!r} has no position")
        public_lat, public_lon = redact_latlon(float(lat), float(lon), decimals)
        output.append(
            {
                "candidate_id": row.get("candidate_id", ""),
                "candidate_name_if_any": row.get("candidate_name_if_any", ""),
                "date_event": row.get("date_event", ""),
                "type_or_rig": row.get("type_or_rig", ""),
                "public_lat": public_lat,
                "public_lon": public_lon,
                "position_precision": f"public: rounded to {decimals} decimal places",
                "source_ids": row.get("source_ids", ""),
            }
        )
    return output


# ---------------------------------------------------------------------------
# Minimal SVG map renderer (no third-party plotting dependency)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MapPoint:
    lat: float
    lon: float
    label: str
    kind: str = "candidate"


@dataclass(frozen=True)
class MapPolygon:
    points: Sequence[tuple[float, float]]
    label: str = ""
    kind: str = "uncertainty"


@dataclass(frozen=True)
class MapRay:
    lat: float
    lon: float
    bearing_deg: float
    length_km: float
    label: str = ""


_COLOURS = {
    "reference": "#111111",
    "candidate": "#1f5f8b",
    "reconstructed": "#c0392b",
    "uncertainty": "#c0392b",
    "drift": "#8e44ad",
    "ray": "#7f8c8d",
}


def _project(lat: float, lon: float, lat0: float, lon0: float) -> tuple[float, float]:
    """Local equirectangular projection in kilometres."""
    x = (lon - lon0) * 111.320 * cos(radians(lat0))
    y = -(lat - lat0) * 110.574
    return x, y


def _nice_step(extent_km: float) -> float:
    for step in (1, 2, 5, 10, 20, 50, 100):
        if extent_km / step <= 8:
            return float(step)
    return 200.0


def _overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def write_svg_map(
    path: str | Path,
    *,
    title: str,
    subtitle: str = "",
    center_lat: float,
    center_lon: float,
    extent_km: float,
    points: Sequence[MapPoint] = (),
    polygons: Sequence[MapPolygon] = (),
    rays: Sequence[MapRay] = (),
    caption: str = "",
    width: int = 760,
    height: int = 560,
) -> None:
    """Write a simple, dependency-free SVG map with a km grid and scale bar.

    ``extent_km`` is the half-width of the map in kilometres. All plotted
    geometry is projected locally around the centre. The figure is a
    search-priority sketch, not a navigation chart.
    """
    if extent_km <= 0:
        raise ValueError("extent must be positive")
    margin = 56
    usable = min(width - 2 * margin, height - 2 * margin)
    scale = usable / (2.0 * extent_km)
    cx, cy = width / 2.0, height / 2.0 + 10

    def px(lat: float, lon: float) -> tuple[float, float]:
        x, y = _project(lat, lon, center_lat, center_lon)
        return cx + x * scale, cy + y * scale

    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="Helvetica, Arial, sans-serif">'
    )
    parts.append(f'<rect width="{width}" height="{height}" fill="#fbfaf7"/>')
    parts.append(f'<rect x="{margin - 18}" y="{margin - 18}" width="{width - 2 * (margin - 18)}" '
                 f'height="{height - 2 * (margin - 18)}" fill="none" stroke="#d8d3c8"/>')

    # Grid
    step = _nice_step(extent_km)
    grid_values = []
    value = -int(extent_km // step) * step
    while value <= extent_km:
        grid_values.append(value)
        value += step
    for value in grid_values:
        x = cx + value * scale
        y = cy + value * scale
        parts.append(f'<line x1="{x:.1f}" y1="{margin}" x2="{x:.1f}" y2="{height - margin}" '
                     f'stroke="#e7e2d8" stroke-width="1"/>')
        parts.append(f'<line x1="{margin}" y1="{y:.1f}" x2="{width - margin}" y2="{y:.1f}" '
                     f'stroke="#e7e2d8" stroke-width="1"/>')
        parts.append(f'<text x="{x + 3:.1f}" y="{height - margin + 14}" font-size="10" '
                     f'fill="#8a8578">{int(value):+d} km E</text>')
        parts.append(f'<text x="{margin - 40}" y="{y - 3:.1f}" font-size="10" '
                     f'fill="#8a8578">{int(value):+d} km N</text>')

    # Uncertainty polygons
    for polygon in polygons:
        coords = " ".join(f"{px(lat, lon)[0]:.1f},{px(lat, lon)[1]:.1f}" for lat, lon in polygon.points)
        colour = _COLOURS.get(polygon.kind, "#c0392b")
        parts.append(f'<polygon points="{coords}" fill="{colour}" fill-opacity="0.14" '
                     f'stroke="{colour}" stroke-width="1.4" stroke-dasharray="5 4"/>')
        if polygon.label and polygon.points:
            lat, lon = polygon.points[0]
            x, y = px(lat, lon)
            parts.append(f'<text x="{x + 6:.1f}" y="{y - 6:.1f}" font-size="11" '
                         f'fill="{colour}">{escape(polygon.label)}</text>')

    # Bearing rays
    for ray in rays:
        end_lat, end_lon = destination_point(ray.lat, ray.lon, ray.bearing_deg, ray.length_km)
        x1, y1 = px(ray.lat, ray.lon)
        x2, y2 = px(end_lat, end_lon)
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                     f'stroke="{_COLOURS["ray"]}" stroke-width="1.6" stroke-dasharray="7 5"/>')
        if ray.label:
            parts.append(f'<text x="{(x1 + x2) / 2 + 5:.1f}" y="{(y1 + y2) / 2 - 5:.1f}" '
                         f'font-size="11" fill="#5d574c">{escape(ray.label)}</text>')

    # Points
    legend: list[tuple[str, str]] = []
    placed_labels: list[tuple[float, float, float, float]] = []
    for point in points:
        x, y = px(point.lat, point.lon)
        colour = _COLOURS.get(point.kind, "#1f5f8b")
        if point.kind == "reference":
            parts.append(f'<path d="M {x:.1f} {y - 8:.1f} L {x + 2.4:.1f} {y - 2.4:.1f} '
                         f'L {x + 8:.1f} {y:.1f} L {x + 2.4:.1f} {y + 2.4:.1f} '
                         f'L {x:.1f} {y + 8:.1f} L {x - 2.4:.1f} {y + 2.4:.1f} '
                         f'L {x - 8:.1f} {y:.1f} L {x - 2.4:.1f} {y - 2.4:.1f} Z" fill="{colour}"/>')
        elif point.kind == "reconstructed":
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="none" '
                         f'stroke="{colour}" stroke-width="2"/>')
            parts.append(f'<line x1="{x - 9:.1f}" y1="{y:.1f}" x2="{x + 9:.1f}" y2="{y:.1f}" '
                         f'stroke="{colour}" stroke-width="1"/>')
            parts.append(f'<line x1="{x:.1f}" y1="{y - 9:.1f}" x2="{x:.1f}" y2="{y + 9:.1f}" '
                         f'stroke="{colour}" stroke-width="1"/>')
        else:
            parts.append(f'<rect x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" height="8" '
                         f'fill="{colour}" stroke="#ffffff" stroke-width="1"/>')
        width_estimate = max(40.0, len(point.label) * 6.2)
        offsets = [
            (9, 4), (9, -8), (9, -20),
            (-width_estimate - 9, 4), (-width_estimate - 9, -8), (-width_estimate - 9, -20),
            (9, 16), (-width_estimate - 9, 16),
        ]
        label_x, label_y = x + 9, y + 4
        for dx, dy in offsets:
            lx, ly = x + dx, y + dy
            if not (margin <= lx and lx + width_estimate <= width - margin):
                continue
            if not (margin + 60 <= ly <= height - margin - 24):
                continue
            rect = (lx - 2, ly - 10, lx + width_estimate, ly + 2)
            if not any(_overlaps(rect, other) for other in placed_labels):
                label_x, label_y = lx, ly
                placed_labels.append(rect)
                break
        else:
            placed_labels.append((label_x, label_y - 10, label_x + width_estimate, label_y + 2))
        parts.append(f'<text x="{label_x:.1f}" y="{label_y:.1f}" font-size="11" '
                     f'fill="#3c3830">{escape(point.label)}</text>')
        if (point.kind, point.label) not in legend:
            legend.append((point.kind, point.label))

    # Title
    parts.append(f'<text x="{margin}" y="30" font-size="17" font-weight="600" '
                 f'fill="#26231d">{escape(title)}</text>')
    if subtitle:
        parts.append(f'<text x="{margin}" y="48" font-size="11" fill="#a33a2c" '
                     f'font-weight="600">{escape(subtitle)}</text>')

    # North arrow
    nx, ny = width - margin - 12, margin + 6
    parts.append(f'<path d="M {nx} {ny} L {nx - 6} {ny + 18} L {nx} {ny + 13} '
                 f'L {nx + 6} {ny + 18} Z" fill="#3c3830"/>')
    parts.append(f'<text x="{nx - 4}" y="{ny + 32}" font-size="11" fill="#3c3830">N</text>')

    # Scale bar
    bar_km = step
    bar_px = bar_km * scale
    bx, by = margin, height - margin + 26
    parts.append(f'<line x1="{bx}" y1="{by}" x2="{bx + bar_px:.1f}" y2="{by}" '
                 f'stroke="#26231d" stroke-width="2"/>')
    parts.append(f'<line x1="{bx}" y1="{by - 4}" x2="{bx}" y2="{by + 4}" stroke="#26231d" stroke-width="2"/>')
    parts.append(f'<line x1="{bx + bar_px:.1f}" y1="{by - 4}" x2="{bx + bar_px:.1f}" y2="{by + 4}" '
                 f'stroke="#26231d" stroke-width="2"/>')
    parts.append(f'<text x="{bx}" y="{by - 8}" font-size="10" fill="#3c3830">{bar_km:g} km</text>')

    # Legend
    lx, ly = width - margin - 190, height - margin - 96
    parts.append(f'<rect x="{lx - 10}" y="{ly - 14}" width="196" height="96" fill="#ffffff" '
                 f'fill-opacity="0.85" stroke="#d8d3c8"/>')
    for index, (kind, label) in enumerate(legend[:4]):
        colour = _COLOURS.get(kind, "#1f5f8b")
        yy = ly + index * 18
        parts.append(f'<rect x="{lx}" y="{yy - 8}" width="10" height="10" fill="{colour}"/>')
        parts.append(f'<text x="{lx + 16}" y="{yy}" font-size="10" fill="#3c3830">'
                     f'{escape(label[:34])}</text>')

    if caption:
        parts.append(f'<text x="{margin}" y="{height - 8}" font-size="9" fill="#8a8578">'
                     f'{escape(caption)}</text>')

    parts.append("</svg>")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(parts) + "\n", encoding="utf-8")
