"""Overland-expedition type plugin (config ``type`` = ``overland-expedition``).

Runner signature: ``fn(case_dir, output_dir) -> int`` (see
``src/types``). A party is last seen at a known place and date, a planned
route is known, and later relic finds are recorded. The plugin scores
each find against three transparent constraints: how close it is to the
planned route corridor, whether it lies within walking range from the
last-known place by the find date, and whether it lies along the route
rather than beyond either end.

Config keys (missing or malformed values raise
``KeyError``/``TypeError``/``ValueError``/``OSError``, which ``src.run``
converts to exit 2):

- ``case_id`` (optional): defaults to the case-directory name.
- ``synthetic`` (bool) and ``label``: see ``src.types.common.synthetic_label``.
- ``public_precision``: ``model_decimals`` (last-known and route
  coordinates) and ``candidate_decimals`` (find coordinates). Find
  output is clamped to ``min(candidate_decimals, model_decimals)``.
- ``finds_csv``: path to the finds CSV, relative to the case directory
  and confined to it.
- ``last_known``: ``lat``, ``lon``, ``date`` (ISO date ``YYYY-MM-DD`` or
  ISO datetime; only the calendar date is used).
- ``route_points``: list of at least 2 ``{lat, lon}`` objects, the
  planned route polyline in order.
- ``movement``: ``max_daily_km`` (party travel per day),
  ``search_as_of`` (ISO date of the search cut-off) and
  ``corridor_width_km`` (published metadata only in v1; scoring uses
  ``weights.corridor_scale_km``).
- ``weights`` (optional): ``corridor``, ``reach``, ``along_track``,
  ``corridor_scale_km``, ``reach_scale_km``. Defaults: 40, 40, 20, 25
  and 50. The defaults carry 40/40/20 points, so the maximum total is
  the sum of the three weights (100 by default). Weights must be
  non-negative with a positive sum; scales must be positive.

Optional config keys (when present each must be a non-empty string,
else ``ValueError``):

- ``runner_title``: stdout title prefix. Default: config ``case_id``,
  else the case-directory name.
- ``map_title``: SVG map title. Default: ``"<runner_title> · overland
  route corridor and reach"``.
- ``figure_stem``: stem for ``figures/<figure_stem>.svg``. Default:
  sanitised ``case_id`` / directory name plus ``"_map"`` (see
  ``src.types.common.figure_relpath``).

Input file: ``finds_csv`` with columns ``find_id``, ``label``, ``lat``,
``lon``, ``date_found`` (strict ISO date ``YYYY-MM-DD``), ``source_ids``
and ``notes``. ``find_id``, ``lat``, ``lon`` and ``date_found`` are
required; the others are optional strings. Latitude/longitude ranges
and the date are validated, a duplicate ``find_id`` is an error, and a
find dated before ``last_known.date`` is an error. ``date_found`` is
treated as the deposition date: a relic reported later than it was
dropped inflates the reachable distance, so reach is an upper bound.
Sources are validated
with ``validate_case`` first (return 1 on errors, like the other
coordinate plugins).

Geometry (documented method): finds and route vertices are converted to
a local tangent plane in kilometres anchored at ``route_points[0]``:
``x = (lon - lon0) * cos(lat0) * 111.32`` and
``y = (lat - lat0) * 110.57``. The constants are approximate kilometres
per degree (110.57 for latitude; 111.32 at the equator for longitude).
This planar approximation is good over a few hundred kilometres but it
is not exact. Each find is projected onto every route segment (the
projection parameter is clamped to the segment), and the nearest segment
by perpendicular distance is used:
``perp_route_km`` = distance to the projection point,
``along_km`` = planar route distance to that point,
``along_fraction = along_km / route_length``.
``overshoot_km`` is the along-track distance beyond the start or end of
the whole route: it is nonzero only when the nearest segment is the
first or last segment and the unclamped projection lies outside it; it
is 0 inside the route.

Scoring (per find; every component is published, there is no opaque
total):

- ``dist_lastknown_km`` = great-circle distance from ``last_known``
  (``src.navigation.haversine_km``).
- ``days_elapsed`` = days from ``last_known.date`` to ``date_found``.
- ``reachable_km = max_daily_km * days_elapsed``.
- ``reach_score = max(0, 1 - dist_lastknown_km / reachable_km)`` when
  ``reachable_km > 0``, else 1.0 when the distance is 0 and 0.0
  otherwise. A find beyond ``reachable_km`` is eliminated with reason
  ``"beyond reachable distance by find date"``; it still gets a total
  but ranks after every non-eliminated find.
- ``corridor_score = exp(-(perp_route_km / corridor_scale_km) ** 2)``.
- ``along_score = exp(-(overshoot_km / reach_scale_km) ** 2)``.
- ``total = corridor_weight * corridor_score
  + reach_weight * reach_score + along_weight * along_score``.

Ranking: feasible finds by ``(-total, find_id)``, then eliminated finds
by ``find_id``; ``rank`` is sequential in that order.

Honesty limits (v1 proxies): this is a straight-line geometric model on
a spherical Earth with a planar route projection. It uses no terrain,
no tracks, no water or food, no weather, no injury, no detours and no
search effort. The reach bound assumes the party walked steadily from
the last-known point every day; it is a hard feasibility bound, not a
search area or a probability. Scores are case policy, not truth.

Outputs (all public coordinates rounded; the JSON report is checked
with ``assert_public_safe``): ``results/ranked.csv``,
``results/ranked.md``, ``results/reconstruction.json`` and the SVG map
at ``figure_relpath``.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, replace
from datetime import date as Date
from datetime import datetime
from math import cos, exp, hypot, isfinite, radians, sqrt
from pathlib import Path
from typing import Sequence

from src.geo_output import (
    MapPoint,
    MapPolygon,
    MapRay,
    assert_public_safe,
    redact_latlon,
    uncertainty_circle,
    write_csv,
    write_json,
    write_svg_map,
)
from src.navigation import haversine_km, initial_bearing_deg
from src.source_table import validate_case
from src.types.common import (
    _optional_config_string,
    figure_relpath,
    synthetic_label,
)

# Approximate kilometres per degree in the local tangent plane. The
# longitude constant is the equatorial value, scaled by cos(latitude).
KM_PER_DEG_LAT = 110.57
KM_PER_DEG_LON_EQ = 111.32

FIND_FIELDS = ("find_id", "lat", "lon", "date_found")

RANKED_FIELDS = (
    "rank",
    "find_id",
    "label",
    "total",
    "max_score",
    "eliminated",
    "elimination_reason",
    "dist_lastknown_km",
    "perp_route_km",
    "along_fraction",
    "overshoot_km",
    "public_lat",
    "public_lon",
    "source_ids",
)


def _check_lat_lon(lat: float, lon: float, where: str) -> None:
    if not (isfinite(lat) and isfinite(lon)):
        raise ValueError(f"{where}: latitude and longitude must be finite")
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"{where}: latitude out of range: {lat}")
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"{where}: longitude out of range: {lon}")


def _positive(value: object, where: str) -> float:
    number = float(value)
    if not isfinite(number) or number <= 0:
        raise ValueError(f"{where} must be a positive finite number")
    return number


def _non_negative(value: object, where: str) -> float:
    number = float(value)
    if not isfinite(number) or number < 0:
        raise ValueError(f"{where} must be a non-negative finite number")
    return number


def _parse_datetime_date(value: object, where: str) -> Date:
    """Parse an ISO date or datetime and return its calendar date."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty ISO date or datetime string")
    try:
        return datetime.fromisoformat(value.strip()).date()
    except ValueError as error:
        raise ValueError(
            f"{where} {value!r} is not an ISO date or datetime"
        ) from error


def _resolve_inside(case_dir: Path, value: object, where: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty string")
    base = case_dir.resolve()
    resolved = (case_dir / value.strip()).resolve()
    if base not in resolved.parents:
        raise ValueError(f"{where} must stay inside the case directory")
    return resolved


@dataclass(frozen=True)
class LastKnown:
    lat: float
    lon: float
    date: Date


@dataclass(frozen=True)
class Movement:
    max_daily_km: float
    search_as_of: Date
    corridor_width_km: float


@dataclass(frozen=True)
class OverlandWeights:
    corridor: float
    reach: float
    along_track: float
    corridor_scale_km: float
    reach_scale_km: float

    @property
    def max_score(self) -> float:
        return self.corridor + self.reach + self.along_track


@dataclass(frozen=True)
class Find:
    find_id: str
    label: str
    lat: float
    lon: float
    date_found: Date
    source_ids: str
    notes: str


@dataclass(frozen=True)
class RouteProjection:
    perp_km: float
    along_km: float
    along_fraction: float
    overshoot_km: float


@dataclass(frozen=True)
class ScoreComponent:
    name: str
    weight: float
    score: float
    contribution: float


@dataclass(frozen=True)
class OverlandBreakdown:
    find_id: str
    find_label: str
    source_ids: str
    components: tuple[ScoreComponent, ...]
    total: float
    max_score: float
    eliminated: bool
    elimination_reason: str
    dist_lastknown_km: float
    perp_route_km: float
    along_fraction: float
    overshoot_km: float
    days_elapsed: int
    reachable_km: float
    rank: int | None = None

    def explanation(self) -> str:
        parts = [
            f"{item.name} {item.weight:g}x{item.score:.2f}={item.contribution:.1f}"
            for item in self.components
        ]
        if self.eliminated:
            parts.append(f"ELIMINATED: {self.elimination_reason}")
        return "; ".join(parts)


def load_last_known(config: dict) -> LastKnown:
    raw = config["last_known"]
    if not isinstance(raw, dict):
        raise ValueError("case-config 'last_known' must be an object")
    lat = float(raw["lat"])
    lon = float(raw["lon"])
    _check_lat_lon(lat, lon, "case-config last_known")
    return LastKnown(lat, lon, _parse_datetime_date(raw["date"], "last_known.date"))


def load_route_points(config: dict) -> list[tuple[float, float]]:
    raw = config["route_points"]
    if not isinstance(raw, list):
        raise ValueError("case-config 'route_points' must be a list")
    if len(raw) < 2:
        raise ValueError("case-config 'route_points' needs at least 2 points")
    points: list[tuple[float, float]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"case-config route_points[{index}] must be an object")
        lat = float(item["lat"])
        lon = float(item["lon"])
        _check_lat_lon(lat, lon, f"case-config route_points[{index}]")
        points.append((lat, lon))
    total = sum(
        haversine_km(start[0], start[1], end[0], end[1])
        for start, end in zip(points, points[1:])
    )
    if total <= 0.0:
        raise ValueError("case-config route_points must not all coincide")
    return points


def load_movement(config: dict) -> Movement:
    raw = config["movement"]
    if not isinstance(raw, dict):
        raise ValueError("case-config 'movement' must be an object")
    return Movement(
        max_daily_km=_positive(raw["max_daily_km"], "movement.max_daily_km"),
        search_as_of=_parse_datetime_date(
            raw["search_as_of"], "movement.search_as_of"
        ),
        corridor_width_km=_positive(
            raw["corridor_width_km"], "movement.corridor_width_km"
        ),
    )


def load_weights(config: dict) -> OverlandWeights:
    raw = config.get("weights") or {}
    if not isinstance(raw, dict):
        raise ValueError("case-config 'weights' must be an object")
    weights = OverlandWeights(
        corridor=_non_negative(raw.get("corridor", 40.0), "weights.corridor"),
        reach=_non_negative(raw.get("reach", 40.0), "weights.reach"),
        along_track=_non_negative(
            raw.get("along_track", 20.0), "weights.along_track"
        ),
        corridor_scale_km=_positive(
            raw.get("corridor_scale_km", 25.0), "weights.corridor_scale_km"
        ),
        reach_scale_km=_positive(
            raw.get("reach_scale_km", 50.0), "weights.reach_scale_km"
        ),
    )
    if weights.max_score <= 0:
        raise ValueError("case-config weights must have a positive sum")
    return weights


def read_finds(path: Path) -> list[Find]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = [name.strip() for name in (reader.fieldnames or [])]
        missing = [name for name in FIND_FIELDS if name not in header]
        if missing:
            raise ValueError(
                f"{path}: missing required column(s): {', '.join(missing)}"
            )
        finds: list[Find] = []
        seen: set[str] = set()
        for line_number, raw in enumerate(reader, start=2):
            row = {
                key: ((value or "").strip() if isinstance(value, str) else value)
                for key, value in (raw or {}).items()
                if key
            }
            if not any(isinstance(value, str) and value for value in row.values()):
                continue
            find_id = row.get("find_id") or ""
            if not find_id:
                raise ValueError(f"{path}:{line_number}: find_id is empty")
            if find_id in seen:
                raise ValueError(
                    f"{path}:{line_number}: duplicate find_id {find_id!r}"
                )
            seen.add(find_id)
            try:
                lat = float(row.get("lat"))
                lon = float(row.get("lon"))
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"{path}:{line_number}: find {find_id!r} needs numeric "
                    "lat and lon"
                ) from error
            _check_lat_lon(lat, lon, f"{path}:{line_number} find {find_id!r}")
            raw_date = row.get("date_found") or ""
            try:
                date_found = Date.fromisoformat(raw_date)
            except ValueError as error:
                raise ValueError(
                    f"{path}:{line_number}: find {find_id!r} date_found "
                    f"{raw_date!r} is not an ISO date (YYYY-MM-DD)"
                ) from error
            finds.append(
                Find(
                    find_id=find_id,
                    label=row.get("label") or "",
                    lat=lat,
                    lon=lon,
                    date_found=date_found,
                    source_ids=row.get("source_ids") or "",
                    notes=row.get("notes") or "",
                )
            )
    if not finds:
        raise ValueError(f"{path}: no finds")
    return finds


def _to_plane(
    lat: float, lon: float, lat0: float, lon0: float
) -> tuple[float, float]:
    """Local tangent-plane kilometres anchored at ``(lat0, lon0)``."""
    x = (lon - lon0) * cos(radians(lat0)) * KM_PER_DEG_LON_EQ
    y = (lat - lat0) * KM_PER_DEG_LAT
    return x, y


def project_onto_route(
    lat: float, lon: float, route_points: Sequence[tuple[float, float]]
) -> RouteProjection:
    """Project a point onto the route polyline; see the module docstring."""
    lat0, lon0 = route_points[0]
    px, py = _to_plane(lat, lon, lat0, lon0)
    vertices = [_to_plane(point[0], point[1], lat0, lon0) for point in route_points]
    cumulative = [0.0]
    for start, end in zip(vertices, vertices[1:]):
        cumulative.append(cumulative[-1] + hypot(end[0] - start[0], end[1] - start[1]))
    route_length = cumulative[-1]
    if route_length <= 0.0:
        raise ValueError("route length is zero in the tangent plane")

    best: tuple[float, int, float, float] | None = None
    last_index = len(vertices) - 2
    for index, (start, end) in enumerate(zip(vertices, vertices[1:])):
        dx, dy = end[0] - start[0], end[1] - start[1]
        seg_sq = dx * dx + dy * dy
        if seg_sq <= 0.0:
            continue
        t_raw = ((px - start[0]) * dx + (py - start[1]) * dy) / seg_sq
        t = min(1.0, max(0.0, t_raw))
        proj_x, proj_y = start[0] + t * dx, start[1] + t * dy
        perp = hypot(px - proj_x, py - proj_y)
        along = cumulative[index] + t * (cumulative[index + 1] - cumulative[index])
        overshoot = 0.0
        seg_length = sqrt(seg_sq)
        if index == 0 and t_raw < 0.0:
            overshoot = -t_raw * seg_length
        elif index == last_index and t_raw > 1.0:
            overshoot = (t_raw - 1.0) * seg_length
        if best is None or perp < best[0]:
            best = (perp, index, along, overshoot)
    assert best is not None
    perp, _, along, overshoot = best
    return RouteProjection(
        perp_km=perp,
        along_km=along,
        along_fraction=along / route_length,
        overshoot_km=overshoot,
    )


def score_find(
    find: Find,
    last_known: LastKnown,
    route_points: Sequence[tuple[float, float]],
    movement: Movement,
    weights: OverlandWeights,
) -> OverlandBreakdown:
    """Score one find; see the module docstring for the formulae."""
    days_elapsed = (find.date_found - last_known.date).days
    if days_elapsed < 0:
        raise ValueError(
            f"find {find.find_id!r} date_found {find.date_found.isoformat()} "
            f"is before last_known.date {last_known.date.isoformat()}"
        )
    reachable_km = movement.max_daily_km * days_elapsed
    distance = haversine_km(
        last_known.lat, last_known.lon, find.lat, find.lon
    )
    if reachable_km > 0:
        reach_score = max(0.0, 1.0 - distance / reachable_km)
    else:
        reach_score = 1.0 if distance == 0 else 0.0
    eliminated = distance > reachable_km
    elimination_reason = (
        "beyond reachable distance by find date" if eliminated else ""
    )

    projection = project_onto_route(find.lat, find.lon, route_points)
    corridor_score = exp(-((projection.perp_km / weights.corridor_scale_km) ** 2))
    along_score = exp(-((projection.overshoot_km / weights.reach_scale_km) ** 2))

    components = (
        ScoreComponent(
            "corridor",
            weights.corridor,
            corridor_score,
            weights.corridor * corridor_score,
        ),
        ScoreComponent(
            "reach", weights.reach, reach_score, weights.reach * reach_score
        ),
        ScoreComponent(
            "along_track",
            weights.along_track,
            along_score,
            weights.along_track * along_score,
        ),
    )
    total = sum(item.contribution for item in components)
    return OverlandBreakdown(
        find_id=find.find_id,
        find_label=find.label,
        source_ids=find.source_ids,
        components=components,
        total=total,
        max_score=weights.max_score,
        eliminated=eliminated,
        elimination_reason=elimination_reason,
        dist_lastknown_km=distance,
        perp_route_km=projection.perp_km,
        along_fraction=projection.along_fraction,
        overshoot_km=projection.overshoot_km,
        days_elapsed=days_elapsed,
        reachable_km=reachable_km,
    )


def rank_finds(
    breakdowns: Sequence[OverlandBreakdown],
) -> list[OverlandBreakdown]:
    """Rank feasible finds by ``(-total, find_id)``, eliminated ones last."""
    feasible = sorted(
        (item for item in breakdowns if not item.eliminated),
        key=lambda item: (-item.total, item.find_id),
    )
    eliminated = sorted(
        (item for item in breakdowns if item.eliminated),
        key=lambda item: item.find_id,
    )
    return [
        replace(item, rank=rank)
        for rank, item in enumerate(feasible + eliminated, start=1)
    ]


def _write_ranked_markdown(
    path: Path, ranked: Sequence[OverlandBreakdown], label: str
) -> None:
    title = f"# Ranked finds · {label}" if label else "# Ranked finds"
    lines = [
        title,
        "",
        "Scores are case policy, not truth. The breakdown column shows every",
        "weighted contribution and any elimination.",
        "",
        "| rank | find | total | eliminated | breakdown |",
        "| --- | --- | --- | --- | --- |",
    ]
    def _cell(text: str) -> str:
        return text.replace("|", "\\|").replace("\n", " ")

    for item in ranked:
        lines.append(
            f"| {item.rank} | {_cell(item.find_id)} | {item.total:.2f} | "
            f"{'yes' if item.eliminated else 'no'} | {_cell(item.explanation())} |"
        )
    lines.append("")
    lines.append(
        "Eliminated finds rank after all feasible finds, regardless of total."
    )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _run_overland_expedition(case_dir: Path, output_dir: Path) -> int:
    output = Path(output_dir)
    results_dir = output / "results"
    figures_dir = output / "figures"
    results_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    config = json.loads((case_dir / "case-config.json").read_text(encoding="utf-8"))
    model_decimals = int(config["public_precision"]["model_decimals"])
    # A find position is never published more precisely than the model
    # grid, whatever candidate_decimals says (tranche-6 lesson).
    candidate_decimals = min(
        int(config["public_precision"]["candidate_decimals"]), model_decimals
    )
    if model_decimals < 0 or candidate_decimals < 0:
        raise ValueError("public_precision decimals must be non-negative")

    raw_case_id = config.get("case_id")
    case_id_for_defaults = str(raw_case_id) if raw_case_id else case_dir.name
    runner_title = _optional_config_string(config, "runner_title", case_id_for_defaults)
    map_title = _optional_config_string(
        config,
        "map_title",
        f"{runner_title} · overland route corridor and reach",
    )
    figure_rel = figure_relpath(config, case_dir)

    synthetic, label = synthetic_label(config)
    print(f"{runner_title} · {label}" if label else runner_title)
    source_report = validate_case(case_dir)
    print(f"Source validation: {source_report.summary()}")
    if not source_report.ok:
        for error in source_report.errors:
            print(f"  ERROR {error}")
        return 1
    for warning in source_report.warnings:
        print(f"  WARN  {warning}")

    last_known = load_last_known(config)
    route_points = load_route_points(config)
    movement = load_movement(config)
    weights = load_weights(config)
    days_to_search_as_of = (movement.search_as_of - last_known.date).days
    if days_to_search_as_of < 0:
        raise ValueError(
            "movement.search_as_of is before last_known.date"
        )
    reach_by_search_km = movement.max_daily_km * days_to_search_as_of
    finds = read_finds(
        _resolve_inside(case_dir, config["finds_csv"], "finds_csv")
    )

    ranked = rank_finds(
        [
            score_find(find, last_known, route_points, movement, weights)
            for find in finds
        ]
    )
    by_id = {find.find_id: find for find in finds}

    ranked_rows = [
        {
            "rank": item.rank,
            "find_id": item.find_id,
            "label": item.find_label,
            "total": round(item.total, 2),
            "max_score": round(item.max_score, 1),
            "eliminated": "yes" if item.eliminated else "no",
            "elimination_reason": item.elimination_reason,
            "dist_lastknown_km": round(item.dist_lastknown_km, 1),
            "perp_route_km": round(item.perp_route_km, 1),
            "along_fraction": round(item.along_fraction, 3),
            "overshoot_km": round(item.overshoot_km, 1),
            "public_lat": round(by_id[item.find_id].lat, candidate_decimals),
            "public_lon": round(by_id[item.find_id].lon, candidate_decimals),
            "source_ids": item.source_ids,
        }
        for item in ranked
    ]
    write_csv(results_dir / "ranked.csv", ranked_rows, RANKED_FIELDS)
    _write_ranked_markdown(results_dir / "ranked.md", ranked, label)

    last_known_lat, last_known_lon = redact_latlon(
        last_known.lat, last_known.lon, model_decimals
    )
    public_route = [
        {
            "public_lat": redact_latlon(lat, lon, model_decimals)[0],
            "public_lon": redact_latlon(lat, lon, model_decimals)[1],
        }
        for lat, lon in route_points
    ]
    reconstruction = {
        "case_id": case_id_for_defaults,
        "synthetic": synthetic,
        "label": label,
        "method": (
            "route-corridor, reach and along-track scoring; finds projected "
            "onto the planned route in a local tangent plane anchored at the "
            "first route point on a spherical Earth"
        ),
        "last_known": {
            "public_lat": last_known_lat,
            "public_lon": last_known_lon,
            "date": last_known.date.isoformat(),
        },
        "route_points": public_route,
        "movement": {
            "max_daily_km": movement.max_daily_km,
            "search_as_of": movement.search_as_of.isoformat(),
            "corridor_width_km": movement.corridor_width_km,
            "days_to_search_as_of": days_to_search_as_of,
            "reach_by_search_date_km": round(reach_by_search_km, 1),
        },
        "weights": {
            "corridor": weights.corridor,
            "reach": weights.reach,
            "along_track": weights.along_track,
            "corridor_scale_km": weights.corridor_scale_km,
            "reach_scale_km": weights.reach_scale_km,
        },
        "finds": [
            {
                "find_id": item.find_id,
                "rank": item.rank,
                "total": round(item.total, 2),
                "eliminated": item.eliminated,
                "elimination_reason": item.elimination_reason,
                "dist_lastknown_km": round(item.dist_lastknown_km, 1),
                "perp_route_km": round(item.perp_route_km, 1),
                "along_fraction": round(item.along_fraction, 3),
                "overshoot_km": round(item.overshoot_km, 1),
                "days_elapsed": item.days_elapsed,
                "reachable_km": round(item.reachable_km, 1),
                "public_lat": round(by_id[item.find_id].lat, candidate_decimals),
                "public_lon": round(by_id[item.find_id].lon, candidate_decimals),
                "source_ids": item.source_ids,
            }
            for item in ranked
        ],
        "note": (
            "Search-priority scoring from a synthetic last-known place, date "
            "and route. Not a discovered location."
            if synthetic
            else "Search-priority scoring from the case last-known place, "
            "date and route. Not a discovered location."
        ),
    }
    assert_public_safe(reconstruction, max_decimals=model_decimals)
    write_json(results_dir / "reconstruction.json", reconstruction)

    ring = uncertainty_circle(
        last_known.lat,
        last_known.lon,
        reach_by_search_km,
        points=48,
        decimals=model_decimals,
    )
    polygon_points = tuple((lat, lon) for lon, lat in ring)
    map_points = [
        MapPoint(
            last_known.lat,
            last_known.lon,
            f"Last known {last_known.date.isoformat()}",
            "reference",
        )
    ]
    for item in ranked:
        find = by_id[item.find_id]
        suffix = " (eliminated)" if item.eliminated else ""
        map_points.append(
            MapPoint(
                find.lat,
                find.lon,
                f"{find.label or find.find_id} "
                f"{item.dist_lastknown_km:.1f} km{suffix}",
                "candidate",
            )
        )
    route_rays = [
        MapRay(
            start[0],
            start[1],
            initial_bearing_deg(start[0], start[1], end[0], end[1]),
            haversine_km(start[0], start[1], end[0], end[1]),
            "planned route" if index == 0 else "",
        )
        for index, (start, end) in enumerate(zip(route_points, route_points[1:]))
    ]
    plotted = list(route_points)
    plotted.append((last_known.lat, last_known.lon))
    plotted.extend((find.lat, find.lon) for find in finds)
    center_lat = (min(point[0] for point in plotted) + max(point[0] for point in plotted)) / 2.0
    center_lon = (min(point[1] for point in plotted) + max(point[1] for point in plotted)) / 2.0
    max_offset_km = max(
        haversine_km(center_lat, center_lon, lat, lon) for lat, lon in plotted
    )
    # Map half-width: enough for the route/find detail and a useful part
    # of the reach circle; the circle is clipped beyond the frame.
    extent_km = max(45.0, max_offset_km * 1.1, reach_by_search_km * 0.75)
    caption_text = (
        "SYNTHETIC data, not a real place or event. The dashed circle is "
        "the maximum reachable distance by the search date from the "
        "last-known place: a feasibility bound, not a search area. Public "
        "coordinates are rounded."
        if synthetic
        else "The dashed circle is the maximum reachable distance by the "
        "search date from the last-known place: a feasibility bound, not a "
        "search area. Public coordinates are rounded."
    )
    if reach_by_search_km > extent_km:
        caption_text += " The circle continues beyond the frame."
    write_svg_map(
        output / figure_rel,
        title=map_title,
        subtitle=label,
        center_lat=center_lat,
        center_lon=center_lon,
        extent_km=extent_km,
        points=map_points,
        polygons=[
            MapPolygon(
                polygon_points,
                "maximum reachable distance by search date "
                "(feasibility bound, not a search area)",
                "uncertainty",
            )
        ],
        rays=route_rays,
        caption=caption_text,
    )

    route_length_km = sum(
        haversine_km(start[0], start[1], end[0], end[1])
        for start, end in zip(route_points, route_points[1:])
    )
    print(
        "Last known (public): "
        f"{(last_known_lat, last_known_lon)} on {last_known.date.isoformat()}"
    )
    print(f"Planned route: {len(route_points)} points, {route_length_km:.1f} km")
    print(
        "Reach by search date "
        f"({movement.search_as_of.isoformat()}): {reach_by_search_km:.1f} km"
    )
    print("Ranking:")
    for item in ranked:
        print(
            f"  {item.rank}. {item.find_id}: {item.total:.2f}"
            f"{' ELIMINATED (' + item.elimination_reason + ')' if item.eliminated else ''}"
        )
    print(f"Outputs written under {output}")
    return 0
