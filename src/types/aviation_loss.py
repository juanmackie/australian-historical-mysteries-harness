"""Aviation-loss type plugin (config ``type`` = ``aviation-loss``).

Runner signature: ``fn(case_dir, output_dir) -> int`` (see
``src/types``). An aircraft is lost on a known planned route. The plugin
scores each candidate position against three transparent constraints:
how close it is to the planned route corridor, whether it lies within
the aircraft's fuel endurance range from the last-known position, and
whether it is along the route rather than short of or beyond it.

Config keys (missing or malformed values raise
``KeyError``/``TypeError``/``ValueError``/``OSError``, which ``src.run``
converts to exit 2):

- ``case_id`` (optional): defaults to the case-directory name.
- ``synthetic`` (bool) and ``label``: see ``src.types.common.synthetic_label``.
- ``public_precision``: ``model_decimals`` (predicted, route and
  last-known coordinates) and ``candidate_decimals`` (candidate
  coordinates). Candidate output is clamped to
  ``min(candidate_decimals, model_decimals)``.
- ``last_known``: ``lat``, ``lon``, ``time`` (the last reported position
  and time; ``time`` is published as given).
- ``route``: ``from_lat``, ``from_lon``, ``to_lat``, ``to_lon`` (the
  planned route; the two endpoints must differ).
- ``aircraft``: ``cruise_speed_kmh``, ``endurance_hours``,
  ``corridor_width_km`` (nominal corridor half-width, published).
- ``weights`` (optional): ``corridor``, ``range``, ``along_track``,
  ``corridor_scale_km``, ``range_scale_km``. Defaults: 40, 40, 20,
  ``corridor_width_km`` and 30. The defaults carry 40/40/20 points, so
  the maximum total is the sum of the three weights (100 by default).
  Weights must be non-negative with a positive sum; scales must be
  positive.

Optional config keys (when present each must be a non-empty string,
else ``ValueError``):

- ``runner_title``: stdout title prefix. Default: config ``case_id``,
  else the case-directory name.
- ``map_title``: SVG map title. Default: ``"<runner_title> · aviation
  route corridor and endurance"``.
- ``figure_stem``: stem for ``figures/<figure_stem>.svg``. Default:
  sanitised ``case_id`` / directory name plus ``"_map"`` (see
  ``src.types.common.figure_relpath``).
- ``route_label`` (or its alias ``compass_label``): map ray label for
  the planned route. Default: ``"planned route"``.

Input file: ``candidates.csv`` (existing case shape). ``candidate_id``,
``position_lat`` and ``position_lon`` are required; the position columns
must hold numeric floats. Sources are validated with ``validate_case``
first (return 1 on errors, like the wreck plugin).

Scoring (per candidate; every component is published, there is no
opaque total):

- ``dist_lastknown_km`` = great-circle distance from ``last_known``.
- ``max_range_km`` = ``cruise_speed_kmh * endurance_hours``.
- ``range_score`` = ``max(0, 1 - dist_lastknown_km / max_range_km)``.
  A candidate beyond the range is eliminated with reason
  ``"beyond endurance range"``; it still gets a total but ranks after
  every non-eliminated candidate.
- The candidate is projected onto the route in the local tangent plane
  at the route start: ``along = d * cos(delta)`` and
  ``perp = d * sin(delta)``, where ``d`` is the great-circle distance
  from the route start to the candidate and ``delta`` is the signed
  angle between the candidate bearing and the route bearing.
  ``along_track_fraction = along / route_length`` and
  ``overshoot_km = max(0, -along, along - route_length)``.
- ``corridor_score`` = ``exp(-(perp / corridor_scale_km) ** 2)``.
- ``along_score`` = ``exp(-(overshoot_km / range_scale_km) ** 2)``.
- ``total = corridor_weight * corridor_score + range_weight * range_score
  + along_weight * along_score``.

Ranking is by ``(-total, candidate_id)``, with eliminated candidates
after all others; ``rank`` is sequential in that order.

Honesty limits (v1 proxies): this is a straight-line geometric model.
It uses no wind, no drift, no dead reckoning, no altitude, no terrain
and no time-dependent track. The route is one great-circle segment,
and the along/perpendicular split is a planar approximation that is
good over a few hundred kilometres but not exact. A candidate inside the
endurance circle is feasible, not probable: the circle is a hard
feasibility bound, not a search area. Scores are case policy, not truth.

Outputs (all public coordinates rounded; the JSON report is checked
with ``assert_public_safe``): ``results/ranked.csv``,
``results/ranked.md``, ``results/reconstruction.json`` and the SVG map
at ``figure_relpath``.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, replace
from math import cos, exp, isfinite, radians, sin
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

CANDIDATE_FIELDS = ("candidate_id", "position_lat", "position_lon")

RANKED_FIELDS = (
    "rank",
    "candidate_id",
    "candidate_name",
    "total",
    "max_score",
    "eliminated",
    "elimination_reason",
    "dist_lastknown_km",
    "perp_corridor_km",
    "along_track_fraction",
    "public_lat",
    "public_lon",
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


@dataclass(frozen=True)
class LastKnown:
    lat: float
    lon: float
    time: str


@dataclass(frozen=True)
class Route:
    from_lat: float
    from_lon: float
    to_lat: float
    to_lon: float


@dataclass(frozen=True)
class Aircraft:
    cruise_speed_kmh: float
    endurance_hours: float
    corridor_width_km: float

    @property
    def max_range_km(self) -> float:
        return self.cruise_speed_kmh * self.endurance_hours


@dataclass(frozen=True)
class AviationWeights:
    corridor: float
    range: float
    along_track: float
    corridor_scale_km: float
    range_scale_km: float

    @property
    def max_score(self) -> float:
        return self.corridor + self.range + self.along_track


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class ScoreComponent:
    name: str
    weight: float
    score: float
    contribution: float


@dataclass(frozen=True)
class AviationBreakdown:
    candidate_id: str
    candidate_name: str
    components: tuple[ScoreComponent, ...]
    total: float
    max_score: float
    eliminated: bool
    elimination_reason: str
    dist_lastknown_km: float
    perp_corridor_km: float
    along_track_fraction: float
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
    lat = float(raw["lat"])
    lon = float(raw["lon"])
    _check_lat_lon(lat, lon, "case-config last_known")
    time = raw["time"]
    if not isinstance(time, str) or not time.strip():
        raise ValueError("case-config last_known.time must be a non-empty string")
    return LastKnown(lat, lon, time)


def load_route(config: dict) -> Route:
    raw = config["route"]
    route = Route(
        from_lat=float(raw["from_lat"]),
        from_lon=float(raw["from_lon"]),
        to_lat=float(raw["to_lat"]),
        to_lon=float(raw["to_lon"]),
    )
    _check_lat_lon(route.from_lat, route.from_lon, "case-config route.from")
    _check_lat_lon(route.to_lat, route.to_lon, "case-config route.to")
    if haversine_km(
        route.from_lat, route.from_lon, route.to_lat, route.to_lon
    ) <= 0.0:
        raise ValueError("case-config route endpoints must differ")
    return route


def load_aircraft(config: dict) -> Aircraft:
    raw = config["aircraft"]
    return Aircraft(
        cruise_speed_kmh=_positive(raw["cruise_speed_kmh"], "aircraft.cruise_speed_kmh"),
        endurance_hours=_positive(raw["endurance_hours"], "aircraft.endurance_hours"),
        corridor_width_km=_positive(
            raw["corridor_width_km"], "aircraft.corridor_width_km"
        ),
    )


def load_weights(config: dict, aircraft: Aircraft) -> AviationWeights:
    raw = config.get("weights") or {}
    if not isinstance(raw, dict):
        raise ValueError("case-config 'weights' must be an object")
    weights = AviationWeights(
        corridor=_non_negative(raw.get("corridor", 40.0), "weights.corridor"),
        range=_non_negative(raw.get("range", 40.0), "weights.range"),
        along_track=_non_negative(
            raw.get("along_track", 20.0), "weights.along_track"
        ),
        corridor_scale_km=_positive(
            raw.get("corridor_scale_km", aircraft.corridor_width_km),
            "weights.corridor_scale_km",
        ),
        range_scale_km=_positive(
            raw.get("range_scale_km", 30.0), "weights.range_scale_km"
        ),
    )
    if weights.max_score <= 0:
        raise ValueError("case-config weights must have a positive sum")
    return weights


def read_candidates(path: Path) -> list[Candidate]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = [name.strip() for name in (reader.fieldnames or [])]
        missing = [name for name in CANDIDATE_FIELDS if name not in header]
        if missing:
            raise ValueError(
                f"{path}: missing required column(s): {', '.join(missing)}"
            )
        candidates: list[Candidate] = []
        seen: set[str] = set()
        for line_number, raw in enumerate(reader, start=2):
            row = {
                key: ((value or "").strip() if isinstance(value, str) else value)
                for key, value in (raw or {}).items()
                if key
            }
            if not any(isinstance(value, str) and value for value in row.values()):
                continue
            candidate_id = row.get("candidate_id") or ""
            if not candidate_id:
                raise ValueError(f"{path}:{line_number}: candidate_id is empty")
            if candidate_id in seen:
                raise ValueError(
                    f"{path}:{line_number}: duplicate candidate_id {candidate_id!r}"
                )
            seen.add(candidate_id)
            try:
                lat = float(row.get("position_lat"))
                lon = float(row.get("position_lon"))
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"{path}:{line_number}: candidate {candidate_id!r} needs "
                    "numeric position_lat and position_lon"
                ) from error
            _check_lat_lon(lat, lon, f"{path}:{line_number} candidate {candidate_id!r}")
            candidates.append(
                Candidate(
                    candidate_id=candidate_id,
                    name=row.get("candidate_name_if_any") or "",
                    lat=lat,
                    lon=lon,
                )
            )
    if not candidates:
        raise ValueError(f"{path}: no candidates")
    return candidates


def score_candidate(
    candidate: Candidate,
    last_known: LastKnown,
    route: Route,
    aircraft: Aircraft,
    weights: AviationWeights,
) -> AviationBreakdown:
    """Score one candidate; see the module docstring for the formulae."""
    max_range_km = aircraft.max_range_km
    distance = haversine_km(
        last_known.lat, last_known.lon, candidate.lat, candidate.lon
    )
    range_score = max(0.0, 1.0 - distance / max_range_km)
    eliminated = distance > max_range_km
    elimination_reason = "beyond endurance range" if eliminated else ""

    route_length = haversine_km(
        route.from_lat, route.from_lon, route.to_lat, route.to_lon
    )
    dist_from_start = haversine_km(
        route.from_lat, route.from_lon, candidate.lat, candidate.lon
    )
    bearing_to_candidate = initial_bearing_deg(
        route.from_lat, route.from_lon, candidate.lat, candidate.lon
    )
    bearing_route = initial_bearing_deg(
        route.from_lat, route.from_lon, route.to_lat, route.to_lon
    )
    delta_rad = radians(
        ((bearing_to_candidate - bearing_route + 180.0) % 360.0) - 180.0
    )
    along_km = dist_from_start * cos(delta_rad)
    perp_km = dist_from_start * sin(delta_rad)
    along_fraction = along_km / route_length
    overshoot_km = max(0.0, -along_km, along_km - route_length)

    corridor_score = exp(-((abs(perp_km) / weights.corridor_scale_km) ** 2))
    along_score = exp(-((overshoot_km / weights.range_scale_km) ** 2))

    components = (
        ScoreComponent(
            "corridor",
            weights.corridor,
            corridor_score,
            weights.corridor * corridor_score,
        ),
        ScoreComponent(
            "range", weights.range, range_score, weights.range * range_score
        ),
        ScoreComponent(
            "along_track",
            weights.along_track,
            along_score,
            weights.along_track * along_score,
        ),
    )
    total = sum(item.contribution for item in components)
    return AviationBreakdown(
        candidate_id=candidate.candidate_id,
        candidate_name=candidate.name,
        components=components,
        total=total,
        max_score=weights.max_score,
        eliminated=eliminated,
        elimination_reason=elimination_reason,
        dist_lastknown_km=distance,
        perp_corridor_km=abs(perp_km),
        along_track_fraction=along_fraction,
    )


def rank_candidates(
    breakdowns: Sequence[AviationBreakdown],
) -> list[AviationBreakdown]:
    """Rank by ``(-total, candidate_id)``, eliminated candidates last."""
    ordered = sorted(
        breakdowns, key=lambda item: (item.eliminated, -item.total, item.candidate_id)
    )
    return [replace(item, rank=rank) for rank, item in enumerate(ordered, start=1)]


def _write_ranked_markdown(
    path: Path, ranked: Sequence[AviationBreakdown], label: str
) -> None:
    title = f"# Ranked candidates · {label}" if label else "# Ranked candidates"
    lines = [
        title,
        "",
        "Scores are case policy, not truth. The breakdown column shows every",
        "weighted contribution and any elimination.",
        "",
        "| rank | candidate | total | eliminated | breakdown |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in ranked:
        lines.append(
            f"| {item.rank} | {item.candidate_id} | {item.total:.2f} | "
            f"{'yes' if item.eliminated else 'no'} | {item.explanation()} |"
        )
    lines.append("")
    lines.append(
        "Eliminated candidates rank after all feasible candidates, "
        "regardless of total."
    )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _route_label(config: dict) -> str:
    if "route_label" in config:
        return _optional_config_string(config, "route_label", "planned route")
    return _optional_config_string(config, "compass_label", "planned route")


def _run_aviation_loss(case_dir: Path, output_dir: Path) -> int:
    output = Path(output_dir)
    results_dir = output / "results"
    figures_dir = output / "figures"
    results_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    config = json.loads((case_dir / "case-config.json").read_text(encoding="utf-8"))
    model_decimals = int(config["public_precision"]["model_decimals"])
    # A candidate position is never published more precisely than the
    # model grid, whatever candidate_decimals says (tranche-6 lesson).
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
        f"{runner_title} · aviation route corridor and endurance",
    )
    figure_rel = figure_relpath(config, case_dir)
    route_label = _route_label(config)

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
    route = load_route(config)
    aircraft = load_aircraft(config)
    weights = load_weights(config, aircraft)
    candidates = read_candidates(case_dir / "candidates.csv")

    ranked = rank_candidates(
        [
            score_candidate(candidate, last_known, route, aircraft, weights)
            for candidate in candidates
        ]
    )
    by_id = {candidate.candidate_id: candidate for candidate in candidates}

    ranked_rows = [
        {
            "rank": item.rank,
            "candidate_id": item.candidate_id,
            "candidate_name": item.candidate_name,
            "total": round(item.total, 2),
            "max_score": round(item.max_score, 1),
            "eliminated": "yes" if item.eliminated else "no",
            "elimination_reason": item.elimination_reason,
            "dist_lastknown_km": round(item.dist_lastknown_km, 1),
            "perp_corridor_km": round(item.perp_corridor_km, 1),
            "along_track_fraction": round(item.along_track_fraction, 3),
            "public_lat": round(by_id[item.candidate_id].lat, candidate_decimals),
            "public_lon": round(by_id[item.candidate_id].lon, candidate_decimals),
        }
        for item in ranked
    ]
    write_csv(results_dir / "ranked.csv", ranked_rows, RANKED_FIELDS)
    _write_ranked_markdown(results_dir / "ranked.md", ranked, label)

    last_known_lat, last_known_lon = redact_latlon(
        last_known.lat, last_known.lon, model_decimals
    )
    route_from_lat, route_from_lon = redact_latlon(
        route.from_lat, route.from_lon, model_decimals
    )
    route_to_lat, route_to_lon = redact_latlon(
        route.to_lat, route.to_lon, model_decimals
    )
    reconstruction = {
        "case_id": case_id_for_defaults,
        "synthetic": synthetic,
        "label": label,
        "method": (
            "route-corridor and endurance scoring; planar cross-track "
            "approximation in the local tangent plane on a spherical Earth"
        ),
        "last_known": {
            "public_lat": last_known_lat,
            "public_lon": last_known_lon,
            "time": last_known.time,
        },
        "route": {
            "from": {"public_lat": route_from_lat, "public_lon": route_from_lon},
            "to": {"public_lat": route_to_lat, "public_lon": route_to_lon},
        },
        "aircraft": {
            "cruise_speed_kmh": aircraft.cruise_speed_kmh,
            "endurance_hours": aircraft.endurance_hours,
            "corridor_width_km": aircraft.corridor_width_km,
        },
        "max_range_km": round(aircraft.max_range_km, 1),
        "corridor_width_km": aircraft.corridor_width_km,
        "weights": {
            "corridor": weights.corridor,
            "range": weights.range,
            "along_track": weights.along_track,
            "corridor_scale_km": weights.corridor_scale_km,
            "range_scale_km": weights.range_scale_km,
        },
        "candidates": [
            {
                "candidate_id": item.candidate_id,
                "rank": item.rank,
                "total": round(item.total, 2),
                "eliminated": item.eliminated,
                "elimination_reason": item.elimination_reason,
                "dist_lastknown_km": round(item.dist_lastknown_km, 1),
                "perp_corridor_km": round(item.perp_corridor_km, 1),
                "public_lat": round(by_id[item.candidate_id].lat, candidate_decimals),
                "public_lon": round(by_id[item.candidate_id].lon, candidate_decimals),
            }
            for item in ranked
        ],
        "note": (
            "Search-priority scoring from a synthetic last-known position "
            "and route. Not a discovered location."
            if synthetic
            else "Search-priority scoring from the case last-known position "
            "and route. Not a discovered location."
        ),
    }
    assert_public_safe(reconstruction, max_decimals=model_decimals)
    write_json(results_dir / "reconstruction.json", reconstruction)

    ring = uncertainty_circle(
        last_known.lat,
        last_known.lon,
        aircraft.max_range_km,
        points=48,
        decimals=model_decimals,
    )
    polygon_points = tuple((lat, lon) for lon, lat in ring)
    map_points = [
        MapPoint(
            last_known.lat,
            last_known.lon,
            f"Last known {last_known.time}",
            "reference",
        ),
        MapPoint(route.to_lat, route.to_lon, "Planned destination", "reconstructed"),
    ]
    for item in ranked:
        candidate = by_id[item.candidate_id]
        suffix = " (eliminated)" if item.eliminated else ""
        map_points.append(
            MapPoint(
                candidate.lat,
                candidate.lon,
                f"{candidate.name or candidate.candidate_id} "
                f"{item.dist_lastknown_km:.1f} km{suffix}",
                "candidate",
            )
        )
    plotted = [(last_known.lat, last_known.lon), (route.from_lat, route.from_lon),
               (route.to_lat, route.to_lon)]
    plotted.extend((candidate.lat, candidate.lon) for candidate in candidates)
    center_lat = (min(point[0] for point in plotted) + max(point[0] for point in plotted)) / 2.0
    center_lon = (min(point[1] for point in plotted) + max(point[1] for point in plotted)) / 2.0
    max_offset_km = max(
        haversine_km(center_lat, center_lon, lat, lon) for lat, lon in plotted
    )
    # Map half-width: enough for the route/candidate detail and a useful
    # part of the endurance circle; the circle is clipped beyond the frame.
    extent_km = max(45.0, aircraft.max_range_km * 0.75, max_offset_km * 1.1)
    route_length_km = haversine_km(
        route.from_lat, route.from_lon, route.to_lat, route.to_lon
    )
    caption_text = (
        "SYNTHETIC data, not a real place or event. The dashed circle is "
        "the maximum endurance range from the last-known position: a "
        "feasibility bound, not a search area or a discovered location. "
        "Public coordinates are rounded."
        if synthetic
        else "The dashed circle is the maximum endurance range from the "
        "last-known position: a feasibility bound, not a search area or a "
        "discovered location. Public coordinates are rounded."
    )
    if aircraft.max_range_km > extent_km:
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
                f"maximum endurance range ({aircraft.max_range_km:.0f} km) "
                "- not a search area",
                "uncertainty",
            )
        ],
        rays=[
            MapRay(
                route.from_lat,
                route.from_lon,
                initial_bearing_deg(
                    route.from_lat, route.from_lon, route.to_lat, route.to_lon
                ),
                route_length_km,
                route_label,
            )
        ],
        caption=caption_text,
    )

    print(
        "Last known (public): "
        f"{(last_known_lat, last_known_lon)} at {last_known.time}"
    )
    print(
        "Planned route (public): "
        f"{(route_from_lat, route_from_lon)} -> {(route_to_lat, route_to_lon)} "
        f"({route_length_km:.1f} km)"
    )
    print(f"Maximum endurance range: {aircraft.max_range_km:.1f} km")
    print("Ranking:")
    for item in ranked:
        print(
            f"  {item.rank}. {item.candidate_id}: {item.total:.2f}"
            f"{' ELIMINATED (' + item.elimination_reason + ')' if item.eliminated else ''}"
        )
    print(f"Outputs written under {output}")
    return 0
