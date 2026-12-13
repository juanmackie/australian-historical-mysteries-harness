"""Drift interface for coastal debris and vessel work.

The first regional data set is Australian; the model itself is not
place-specific.

This is a deliberately simple, transparent model. It is an interface for
exploration, not a validated search-and-rescue or forensic drift model.

Conventions
-----------
* Times are UTC and timezone-naive unless the caller supplies aware datetimes.
* Wind direction is meteorological: the direction the wind comes FROM.
* Current direction is the direction the water moves TOWARD.
* Motion is the vector sum of a leeway fraction of the wind and a current
  factor. No waves, Stokes drift, Coriolis effect, tide, or shoreline is
  modelled.

Environment data is imported from CSV. No live API is called and no weather
value is invented. Sensitivity runs vary one input at a time and report how far
the endpoint moves.
"""

from __future__ import annotations

import csv
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import atan2, cos, degrees, hypot, isfinite, radians, sin
from pathlib import Path
from typing import Sequence

from src.geo_output import (
    assert_public_safe,
    feature_collection,
    polygon_feature,
    redact_latlon,
    uncertainty_circle,
)
from src.navigation import destination_point, haversine_km

WIND_COLUMNS = ("wind_speed_ms", "wind_from_deg")
CURRENT_COLUMNS = ("current_speed_ms", "current_toward_deg")
_COLUMN_ALIASES = {
    "wind_speed": "wind_speed_ms",
    "wind_direction": "wind_from_deg",
    "wind_dir": "wind_from_deg",
    "current_speed": "current_speed_ms",
    "current_direction": "current_toward_deg",
    "current_dir": "current_toward_deg",
    "time_utc": "time",
    "datetime": "time",
}


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    number = float(text)
    if not isfinite(number):
        raise ValueError(f"non-finite number: {text!r}")
    return number


@dataclass(frozen=True)
class EnvironmentSample:
    """One time-stamped wind and current observation."""

    time: datetime
    wind_speed_ms: float | None = None
    wind_from_deg: float | None = None
    current_speed_ms: float | None = None
    current_toward_deg: float | None = None

    def __post_init__(self) -> None:
        for name in ("wind_speed_ms", "current_speed_ms"):
            value = getattr(self, name)
            if value is not None and (not isfinite(value) or value < 0):
                raise ValueError(f"{name} must be finite and non-negative")
        for name in ("wind_from_deg", "current_toward_deg"):
            value = getattr(self, name)
            if value is not None and not (0.0 <= value <= 360.0):
                raise ValueError(f"{name} must be within [0, 360]")


def load_environment_csv(path: str | Path) -> list[EnvironmentSample]:
    """Load a wind/current time series.

    Required column: ``time`` (ISO 8601). Optional columns:
    ``wind_speed_ms``, ``wind_from_deg``, ``current_speed_ms``,
    ``current_toward_deg``. Common aliases are accepted. Rows are sorted by
    time; duplicate timestamps are rejected.
    """
    source = Path(path)
    with source.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = [name.strip() for name in (reader.fieldnames or [])]
        normalised = [_COLUMN_ALIASES.get(name, name) for name in header]
        if "time" not in normalised:
            raise ValueError(f"{source}: missing required 'time' column")
        samples: list[EnvironmentSample] = []
        for line_number, raw in enumerate(reader, start=2):
            row = {normalised[index]: (value or "").strip() for index, value in enumerate(raw.values())}
            try:
                stamp = datetime.fromisoformat(row["time"])
            except (KeyError, ValueError) as error:
                raise ValueError(f"{source}:{line_number}: bad time {row.get('time')!r}") from error
            samples.append(
                EnvironmentSample(
                    time=stamp,
                    wind_speed_ms=_optional_float(row.get("wind_speed_ms")),
                    wind_from_deg=_optional_float(row.get("wind_from_deg")),
                    current_speed_ms=_optional_float(row.get("current_speed_ms")),
                    current_toward_deg=_optional_float(row.get("current_toward_deg")),
                )
            )
    if not samples:
        raise ValueError(f"{source}: no data rows")
    samples.sort(key=lambda sample: sample.time)
    for previous, current in zip(samples, samples[1:]):
        if current.time == previous.time:
            raise ValueError(f"{source}: duplicate timestamp {current.time.isoformat()}")
    return samples


@dataclass(frozen=True)
class DriftParameters:
    """Assumptions for one drifting object or debris class."""

    leeway_fraction: float = 0.03
    wind_factor: float = 1.0
    current_factor: float = 1.0
    object_label: str = "generic floating debris"
    assumptions: tuple[str, ...] = (
        "Wind-driven motion is a fixed fraction of the 10 m wind speed.",
        "Wind direction is the direction the wind comes FROM.",
        "Current direction is the direction the water moves TOWARD.",
        "No wave, Stokes, Coriolis, tidal or shoreline effects are modelled.",
        "The leeway fraction is an assumption, not a measurement.",
    )

    def __post_init__(self) -> None:
        if not isfinite(self.leeway_fraction) or not 0.0 <= self.leeway_fraction <= 1.0:
            raise ValueError("leeway_fraction must be within [0, 1]")
        for name in ("wind_factor", "current_factor"):
            value = getattr(self, name)
            if not isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")


def velocity_ms(sample: EnvironmentSample, parameters: DriftParameters) -> tuple[float, float]:
    """Return (east, north) velocity in m/s for one environment sample."""
    east = 0.0
    north = 0.0
    if sample.wind_speed_ms is not None and sample.wind_from_deg is not None:
        downwind = radians((sample.wind_from_deg + 180.0) % 360.0)
        speed = sample.wind_speed_ms * parameters.leeway_fraction * parameters.wind_factor
        east += speed * sin(downwind)
        north += speed * cos(downwind)
    if sample.current_speed_ms is not None and sample.current_toward_deg is not None:
        toward = radians(sample.current_toward_deg % 360.0)
        speed = sample.current_speed_ms * parameters.current_factor
        east += speed * sin(toward)
        north += speed * cos(toward)
    return east, north


@dataclass(frozen=True)
class TrackPoint:
    time: datetime
    lat: float
    lon: float
    east_ms: float
    north_ms: float
    step_km: float


@dataclass(frozen=True)
class DriftResult:
    start_time: datetime
    end_time: datetime
    track: tuple[TrackPoint, ...]
    endpoint_lat: float
    endpoint_lon: float
    total_distance_km: float
    parameters: DriftParameters

    @property
    def duration_hours(self) -> float:
        return (self.end_time - self.start_time).total_seconds() / 3600.0


def simulate(
    start_lat: float,
    start_lon: float,
    start_time: datetime,
    samples: Sequence[EnvironmentSample],
    parameters: DriftParameters | None = None,
    end_time: datetime | None = None,
    step_minutes: float | None = None,
) -> DriftResult:
    """Integrate a drift track from ``start_time`` to ``end_time``.

    Environment values are held constant over each sample interval (zero-order
    hold). ``end_time`` defaults to the last sample time. A ``step_minutes``
    value subdivides intervals without interpolating the environment.
    """
    if not samples:
        raise ValueError("at least one environment sample is required")
    ordered = sorted(samples, key=lambda sample: sample.time)
    policy = parameters or DriftParameters()
    # Precomputed lookup tables: per step, the active sample and the next
    # sample boundary are found by bisection over ``times`` (O(log n)) with
    # ``velocities`` already evaluated, instead of rescanning every sample
    # on every step. Values are identical to evaluating them per step.
    times = [sample.time for sample in ordered]
    velocities = [velocity_ms(sample, policy) for sample in ordered]
    finish = end_time or ordered[-1].time
    if finish < start_time:
        raise ValueError("end_time must not precede start_time")
    if step_minutes is not None and step_minutes <= 0:
        raise ValueError("step_minutes must be positive")

    track: list[TrackPoint] = [TrackPoint(start_time, start_lat, start_lon, 0.0, 0.0, 0.0)]
    lat, lon = start_lat, start_lon
    total = 0.0
    moment = start_time
    while moment < finish:
        following = bisect_right(times, moment)
        if step_minutes is None:
            next_boundary = times[following] if following < len(times) else finish
            if next_boundary > finish:
                next_boundary = finish
        else:
            next_boundary = min(moment + timedelta(minutes=step_minutes), finish)
        hours = (next_boundary - moment).total_seconds() / 3600.0
        # Zero-order hold: last sample at or before ``moment``; before the
        # first sample, the first sample is active.
        active = following - 1 if following else 0
        east, north = velocities[active]
        speed_kmh = hypot(east, north) * 3.6
        distance = speed_kmh * hours
        if distance > 0:
            bearing = degrees(atan2(east, north)) % 360.0
            lat, lon = destination_point(lat, lon, bearing, distance)
            total += distance
        track.append(TrackPoint(next_boundary, lat, lon, east, north, distance))
        moment = next_boundary
    return DriftResult(
        start_time=start_time,
        end_time=finish,
        track=tuple(track),
        endpoint_lat=lat,
        endpoint_lon=lon,
        total_distance_km=total,
        parameters=policy,
    )


@dataclass(frozen=True)
class SensitivityRun:
    parameter: str
    value: str
    endpoint_lat: float
    endpoint_lon: float
    distance_from_baseline_km: float


@dataclass(frozen=True)
class SensitivityResult:
    baseline_lat: float
    baseline_lon: float
    runs: tuple[SensitivityRun, ...]
    max_endpoint_separation_km: float
    endpoint_bbox: tuple[float, float, float, float]  # min_lat, min_lon, max_lat, max_lon


def _pairwise_max(points: Sequence[tuple[float, float]]) -> float:
    best = 0.0
    for index, (lat_a, lon_a) in enumerate(points):
        for lat_b, lon_b in points[index + 1:]:
            best = max(best, haversine_km(lat_a, lon_a, lat_b, lon_b))
    return best


def sensitivity_runs(
    start_lat: float,
    start_lon: float,
    start_time: datetime,
    samples: Sequence[EnvironmentSample],
    parameters: DriftParameters | None = None,
    start_uncertainty_km: float = 5.0,
    time_offsets_hours: Sequence[float] = (-6.0, -3.0, 0.0, 3.0, 6.0),
    wind_factors: Sequence[float] = (0.8, 1.0, 1.2),
    leeway_fractions: Sequence[float] = (0.02, 0.03, 0.04),
) -> SensitivityResult:
    """Vary start time, start position, wind and leeway one at a time.

    The baseline is the unmodified run. Every endpoint is compared with it, and
    the maximum pairwise separation summarises how much the answer moves.
    Start-time runs keep the duration constant and hold the last environment
    value beyond the end of the series.
    """
    policy = parameters or DriftParameters()
    baseline = simulate(start_lat, start_lon, start_time, samples, policy)
    endpoints: list[tuple[float, float]] = [(baseline.endpoint_lat, baseline.endpoint_lon)]
    runs: list[SensitivityRun] = []

    def add(parameter: str, value: str, result: DriftResult) -> None:
        distance = haversine_km(
            baseline.endpoint_lat, baseline.endpoint_lon, result.endpoint_lat, result.endpoint_lon
        )
        runs.append(
            SensitivityRun(
                parameter=parameter,
                value=value,
                endpoint_lat=result.endpoint_lat,
                endpoint_lon=result.endpoint_lon,
                distance_from_baseline_km=distance,
            )
        )
        endpoints.append((result.endpoint_lat, result.endpoint_lon))

    for offset in time_offsets_hours:
        shifted_start = start_time + timedelta(hours=offset)
        shifted_end = samples[-1].time + timedelta(hours=offset)
        result = simulate(
            start_lat, start_lon, shifted_start, samples, policy, end_time=shifted_end
        )
        add("start_time", f"{offset:+g} h", result)

    for bearing, label in ((0.0, "N"), (90.0, "E"), (180.0, "S"), (270.0, "W")):
        lat, lon = destination_point(start_lat, start_lon, bearing, start_uncertainty_km)
        result = simulate(lat, lon, start_time, samples, policy)
        add("start_position", f"{label} {start_uncertainty_km:g} km", result)

    for factor in wind_factors:
        result = simulate(
            start_lat, start_lon, start_time, samples,
            DriftParameters(
                leeway_fraction=policy.leeway_fraction,
                wind_factor=factor,
                current_factor=policy.current_factor,
                object_label=policy.object_label,
                assumptions=policy.assumptions,
            ),
        )
        add("wind_factor", f"{factor:g}", result)

    for fraction in leeway_fractions:
        result = simulate(
            start_lat, start_lon, start_time, samples,
            DriftParameters(
                leeway_fraction=fraction,
                wind_factor=policy.wind_factor,
                current_factor=policy.current_factor,
                object_label=policy.object_label,
                assumptions=policy.assumptions,
            ),
        )
        add("leeway_fraction", f"{fraction:g}", result)

    lats = [point[0] for point in endpoints]
    lons = [point[1] for point in endpoints]
    return SensitivityResult(
        baseline_lat=baseline.endpoint_lat,
        baseline_lon=baseline.endpoint_lon,
        runs=tuple(runs),
        max_endpoint_separation_km=_pairwise_max(endpoints),
        endpoint_bbox=(min(lats), min(lons), max(lats), max(lons)),
    )


def write_track_csv(path: str | Path, result: DriftResult, decimals: int = 2) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "public_lat", "public_lon", "east_ms", "north_ms", "step_km"])
        for point in result.track:
            lat, lon = redact_latlon(point.lat, point.lon, decimals)
            writer.writerow(
                [point.time.isoformat(), lat, lon, round(point.east_ms, 4),
                 round(point.north_ms, 4), round(point.step_km, 4)]
            )


def write_sensitivity_csv(path: str | Path, result: SensitivityResult, decimals: int = 2) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["parameter", "value", "public_lat", "public_lon", "distance_from_baseline_km"]
        )
        for run in result.runs:
            lat, lon = redact_latlon(run.endpoint_lat, run.endpoint_lon, decimals)
            writer.writerow(
                [run.parameter, run.value, lat, lon, round(run.distance_from_baseline_km, 4)]
            )


def drift_geojson(
    result: DriftResult,
    uncertainty_radius_km: float,
    decimals: int = 2,
) -> dict[str, object]:
    """A public GeoJSON with the track line and an endpoint uncertainty area."""
    ring = uncertainty_circle(
        result.endpoint_lat, result.endpoint_lon, uncertainty_radius_km, decimals=decimals
    )
    line = [
        list(reversed(redact_latlon(point.lat, point.lon, decimals)))
        for point in result.track
    ]
    payload = feature_collection(
        [
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": line},
                "properties": {
                    "kind": "modelled drift track",
                    "object": result.parameters.object_label,
                    "assumptions": list(result.parameters.assumptions),
                },
            },
            polygon_feature(
                ring,
                {
                    "kind": "endpoint uncertainty area",
                    "radius_km": uncertainty_radius_km,
                    "note": "Search-priority area, not a discovered position.",
                },
            ),
        ]
    )
    assert_public_safe(payload, max_decimals=decimals)
    return payload


def fetch_reanalysis_stub(*args: object, **kwargs: object) -> None:
    """Placeholder for live reanalysis retrieval.

    Export the required time series from 20th Century Reanalysis or ERA5 as a
    CSV and load it with :func:`load_environment_csv`. This stub never returns
    invented weather.
    """
    raise NotImplementedError(
        "Live reanalysis retrieval is not implemented. Export a CSV with time, "
        "wind_speed_ms, wind_from_deg, current_speed_ms and current_toward_deg, "
        "then call load_environment_csv()."
    )
