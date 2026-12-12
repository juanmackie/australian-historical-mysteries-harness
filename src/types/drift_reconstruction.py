"""Drift-reconstruction type plugin (config ``type`` = ``drift-reconstruction``).

Runner signature: ``fn(case_dir, output_dir) -> int`` (see
``src/types``). The plugin drifts a generic object from a last-known
position over an imported wind/current time series, predicts where it
would be at each dated sighting time, and ranks the sightings by miss
distance (great-circle distance between the predicted and sighted
positions). It reuses ``src.drift`` simulation and sensitivity runs.

Config keys (missing or malformed values raise
``KeyError``/``TypeError``/``ValueError``/``OSError``, which ``src.run``
converts to exit 2):

- ``case_id`` (optional): defaults to the case-directory name.
- ``synthetic`` (bool) and ``label``: see ``src.types.common.synthetic_label``.
- ``public_precision``: ``model_decimals``, ``candidate_decimals``.
- ``start``: ``lat``, ``lon``, ``time`` (ISO datetime, naive UTC; the
  last-known position and time).
- ``drift``: ``environment_csv`` (relative to the case directory),
  ``parameters`` (``DriftParameters`` kwargs), ``start_uncertainty_km``,
  ``uncertainty_radius_km`` - mirroring the wreck plugin's drift keys.
- ``sightings_csv``: path relative to the case directory, with columns
  ``sighting_id``, ``label``, ``time``, ``lat``, ``lon``, ``source_ids``,
  ``notes``. Every sighting time must lie within
  ``[start.time, last environment sample]`` or ``ValueError`` is raised.

Optional config keys (when present each must be a non-empty string,
else ``ValueError``):

- ``runner_title``: stdout title prefix. Default: config ``case_id``,
  else the case-directory name.
- ``map_title``: SVG map title. Default:
  ``"<runner_title> · drift reconstruction and sightings"``.
- ``figure_stem``: stem for ``figures/<figure_stem>.svg``. Default:
  sanitised ``case_id`` / directory name plus ``"_map"`` (see
  ``src.types.common.figure_relpath``).

Outputs (all public coordinates rounded; the JSON report is checked
with ``assert_public_safe``): ``results/drift_track.csv``,
``results/drift_sensitivity.csv``, ``results/sightings_ranked.csv``,
``results/sightings_ranked.md``, ``results/drift_report.json`` and the
SVG map at ``figure_relpath``. Sources are validated with
``validate_case`` first (return 1 on errors, like the wreck plugin).
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from src.drift import (
    DriftParameters,
    load_environment_csv,
    sensitivity_runs,
    simulate,
    write_sensitivity_csv,
    write_track_csv,
)
from src.geo_output import (
    MapPoint,
    MapPolygon,
    assert_public_safe,
    redact_latlon,
    uncertainty_circle,
    write_csv,
    write_json,
    write_svg_map,
)
from src.navigation import haversine_km
from src.source_table import validate_case
from src.types.common import (
    _optional_config_string,
    figure_relpath,
    synthetic_label,
)

SIGHTING_FIELDS = (
    "sighting_id",
    "label",
    "time",
    "lat",
    "lon",
    "source_ids",
    "notes",
)


def _check_lat_lon(lat: float, lon: float, where: str) -> None:
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"{where}: latitude out of range: {lat}")
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"{where}: longitude out of range: {lon}")


def _read_sightings(
    path: Path, start_time: datetime, last_sample_time: datetime
) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = [name.strip() for name in (reader.fieldnames or [])]
        missing = [name for name in SIGHTING_FIELDS if name not in header]
        if missing:
            raise ValueError(
                f"{path}: missing required column(s): {', '.join(missing)}"
            )
        sightings: list[dict] = []
        seen: set[str] = set()
        for line_number, raw in enumerate(reader, start=2):
            row = {
                key: ((value or "").strip() if isinstance(value, str) else value)
                for key, value in (raw or {}).items()
                if key
            }
            if not any(isinstance(value, str) and value for value in row.values()):
                continue
            sighting_id = row.get("sighting_id") or ""
            if not sighting_id:
                raise ValueError(f"{path}:{line_number}: sighting_id is empty")
            if sighting_id in seen:
                raise ValueError(f"{path}:{line_number}: duplicate sighting_id {sighting_id!r}")
            seen.add(sighting_id)
            try:
                sighting_time = datetime.fromisoformat(row.get("time") or "")
            except ValueError as error:
                raise ValueError(
                    f"{path}:{line_number}: bad time {row.get('time')!r}"
                ) from error
            if not start_time <= sighting_time <= last_sample_time:
                raise ValueError(
                    f"{path}:{line_number}: sighting {sighting_id!r} time "
                    f"{sighting_time.isoformat()} outside "
                    f"[{start_time.isoformat()}, {last_sample_time.isoformat()}]"
                )
            lat = float(row.get("lat"))
            lon = float(row.get("lon"))
            _check_lat_lon(lat, lon, f"{path}:{line_number} sighting {sighting_id!r}")
            sightings.append(
                {
                    "sighting_id": sighting_id,
                    "label": row.get("label") or "",
                    "time": sighting_time,
                    "lat": lat,
                    "lon": lon,
                    "source_ids": row.get("source_ids") or "",
                    "notes": row.get("notes") or "",
                }
            )
    if not sightings:
        raise ValueError(f"{path}: no sightings")
    return sightings


def _write_sightings_markdown(
    path: Path,
    ranked: list[dict],
    label: str,
    decimals: int,
    sighted_decimals: int,
    endpoint_spread_km: float,
) -> None:
    title = f"# Sighting consistency · {label}" if label else "# Sighting consistency"
    fmt = f"{{:.{decimals}f}}"
    sighted_fmt = f"{{:.{sighted_decimals}f}}"
    lines = [
        title,
        "",
        "Miss distance is the great-circle distance between the modelled",
        "drift position at the sighting time and the sighted position.",
        "Smaller means more consistent with this drift run; it is not proof.",
        "",
        "| rank | sighting | label | time (UTC) | miss (km) | predicted | sighted | within endpoint spread | sources |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"
    ]
    for item in ranked:
        predicted = f"{fmt.format(item['predicted_lat'])}, {fmt.format(item['predicted_lon'])}"
        sighted = f"{sighted_fmt.format(item['lat'])}, {sighted_fmt.format(item['lon'])}"
        label_cell = item["label"].replace("|", "\\|")
        sources_cell = item["source_ids"].replace("|", "\\|")
        lines.append(
            f"| {item['rank']} | {item['sighting_id']} | {label_cell} | "
            f"{item['time'].isoformat()} | {item['miss_km']:.1f} | "
            f"{predicted} | {sighted} | {str(item['within_endpoint_spread']).lower()} | {sources_cell} |"
        )
    lines.append("")
    lines.append(
        f"Endpoint sensitivity spread: {endpoint_spread_km:.1f} km. Ranks "
        "separated by less than this spread are not meaningfully "
        "separated under this run."
    )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _run_drift_reconstruction(case_dir: Path, output_dir: Path) -> int:
    output = output_dir
    results_dir = output / "results"
    figures_dir = output / "figures"
    results_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    config = json.loads((case_dir / "case-config.json").read_text(encoding="utf-8"))
    decimals = int(config["public_precision"]["model_decimals"])
    candidate_decimals = int(config["public_precision"]["candidate_decimals"])
    # Sighted positions are the sensitive ones: never publish them more
    # precisely than the model grid, whatever candidate_decimals says.
    sighted_decimals = min(candidate_decimals, decimals)

    raw_case_id = config.get("case_id")
    case_id_for_defaults = str(raw_case_id) if raw_case_id else case_dir.name
    runner_title = _optional_config_string(config, "runner_title", case_id_for_defaults)
    map_title = _optional_config_string(
        config, "map_title", f"{runner_title} · drift reconstruction and sightings"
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

    start_config = config["start"]
    start_lat = float(start_config["lat"])
    start_lon = float(start_config["lon"])
    _check_lat_lon(start_lat, start_lon, "case-config start")
    start_time = datetime.fromisoformat(start_config["time"])

    drift_config = config["drift"]
    samples = load_environment_csv(case_dir / drift_config["environment_csv"])
    last_sample_time = samples[-1].time
    first_sample_time = min(sample.time for sample in samples)
    if first_sample_time > start_time:
        raise ValueError(
            f"environment series starts {first_sample_time.isoformat()} "
            f"after case start {start_time.isoformat()}"
        )
    drift_parameters = DriftParameters(**drift_config["parameters"])
    start_uncertainty_km = float(drift_config["start_uncertainty_km"])
    uncertainty_radius_km = float(drift_config["uncertainty_radius_km"])

    baseline = simulate(start_lat, start_lon, start_time, samples, drift_parameters)
    sensitivity = sensitivity_runs(
        start_lat,
        start_lon,
        start_time,
        samples,
        drift_parameters,
        start_uncertainty_km=start_uncertainty_km,
    )

    sightings = _read_sightings(
        case_dir / config["sightings_csv"], start_time, last_sample_time
    )
    scored: list[dict] = []
    for sighting in sightings:
        predicted = simulate(
            start_lat,
            start_lon,
            start_time,
            samples,
            drift_parameters,
            end_time=sighting["time"],
        )
        miss_km = haversine_km(
            predicted.endpoint_lat, predicted.endpoint_lon, sighting["lat"], sighting["lon"]
        )
        scored.append(
            {
                **sighting,
                "predicted_lat": predicted.endpoint_lat,
                "predicted_lon": predicted.endpoint_lon,
                "miss_km": miss_km,
            }
        )
    scored.sort(key=lambda item: (item["miss_km"], item["sighting_id"]))
    ranked = [
        {
            **item,
            "rank": rank,
            "within_endpoint_spread": (
                item["miss_km"] <= sensitivity.max_endpoint_separation_km
            ),
        }
        for rank, item in enumerate(scored, start=1)
    ]

    write_track_csv(results_dir / "drift_track.csv", baseline, decimals=decimals)
    write_sensitivity_csv(
        results_dir / "drift_sensitivity.csv", sensitivity, decimals=decimals
    )

    ranked_rows = [
        {
            "rank": item["rank"],
            "sighting_id": item["sighting_id"],
            "label": item["label"],
            "time_utc": item["time"].isoformat(),
            "miss_km": round(item["miss_km"], 1),
            "within_endpoint_spread": str(item["within_endpoint_spread"]).lower(),
            "predicted_lat": round(item["predicted_lat"], decimals),
            "predicted_lon": round(item["predicted_lon"], decimals),
            "sighted_lat": round(item["lat"], sighted_decimals),
            "sighted_lon": round(item["lon"], sighted_decimals),
            "source_ids": item["source_ids"],
        }
        for item in ranked
    ]
    write_csv(
        results_dir / "sightings_ranked.csv",
        ranked_rows,
        [
            "rank",
            "sighting_id",
            "label",
            "time_utc",
            "miss_km",
            "within_endpoint_spread",
            "predicted_lat",
            "predicted_lon",
            "sighted_lat",
            "sighted_lon",
            "source_ids",
        ],
    )
    _write_sightings_markdown(
        results_dir / "sightings_ranked.md",
        ranked,
        label,
        decimals,
        sighted_decimals,
        sensitivity.max_endpoint_separation_km,
    )

    endpoint_lat, endpoint_lon = redact_latlon(
        baseline.endpoint_lat, baseline.endpoint_lon, decimals
    )
    start_public_lat, start_public_lon = redact_latlon(start_lat, start_lon, decimals)
    report = {
        "case_id": case_id_for_defaults,
        "synthetic": synthetic,
        "label": label,
        "start": {
            "public_lat": start_public_lat,
            "public_lon": start_public_lon,
            "time_utc": start_time.isoformat(),
        },
        "endpoint": {
            "public_lat": endpoint_lat,
            "public_lon": endpoint_lon,
        },
        "total_distance_km": round(baseline.total_distance_km, 1),
        "uncertainty_radius_km": uncertainty_radius_km,
        "sensitivity_max_endpoint_separation_km": round(
            sensitivity.max_endpoint_separation_km, 1
        ),
        "sightings": [
            {
                "rank": item["rank"],
                "sighting_id": item["sighting_id"],
                "label": item["label"],
                "time_utc": item["time"].isoformat(),
                "miss_km": round(item["miss_km"], 1),
                "within_endpoint_spread": item["within_endpoint_spread"],
                "predicted_lat": round(item["predicted_lat"], decimals),
                "predicted_lon": round(item["predicted_lon"], decimals),
                "sighted_lat": round(item["lat"], sighted_decimals),
                "sighted_lon": round(item["lon"], sighted_decimals),
                "source_ids": item["source_ids"],
            }
            for item in ranked
        ],
        "note": (
            "Search-priority drift reconstruction from a synthetic "
            "last-known position. Not a discovered location."
            if synthetic
            else "Search-priority drift reconstruction from the case "
            "last-known position. Not a discovered location."
        ),
    }
    assert_public_safe(report, max_decimals=decimals)
    write_json(results_dir / "drift_report.json", report)

    ring = uncertainty_circle(
        baseline.endpoint_lat,
        baseline.endpoint_lon,
        uncertainty_radius_km,
        points=48,
        decimals=decimals,
    )
    polygon_points = tuple((lat, lon) for lon, lat in ring)
    map_points = [
        MapPoint(start_lat, start_lon, "Start (last-known position)", "reference"),
        MapPoint(
            baseline.endpoint_lat,
            baseline.endpoint_lon,
            f"Predicted endpoint ±{uncertainty_radius_km:.1f} km",
            "reconstructed",
        ),
    ]
    for item in ranked:
        map_points.append(
            MapPoint(
                item["lat"],
                item["lon"],
                f"{item['label'] or item['sighting_id']} {item['miss_km']:.1f} km",
                "candidate",
            )
        )
    max_offset_km = max(
        haversine_km(baseline.endpoint_lat, baseline.endpoint_lon, point.lat, point.lon)
        for point in map_points
    )
    extent_km = max(45.0, max_offset_km + uncertainty_radius_km + 5.0)
    write_svg_map(
        output / figure_rel,
        title=map_title,
        subtitle=label,
        center_lat=baseline.endpoint_lat,
        center_lon=baseline.endpoint_lon,
        extent_km=extent_km,
        points=map_points,
        polygons=[
            MapPolygon(
                polygon_points,
                f"endpoint uncertainty (±{uncertainty_radius_km:.1f} km radius)",
                "uncertainty",
            )
        ],
        caption=(
            "SYNTHETIC data, not a real place or event. The shaded area is a search-priority "
            "area, not a discovered location. Public coordinates are rounded."
            if synthetic
            else "The shaded area is a search-priority area, not a discovered "
            "location. Public coordinates are rounded."
        ),
    )

    print(f"Drift endpoint (public): {(endpoint_lat, endpoint_lon)}")
    print(f"Sensitivity endpoint spread: {sensitivity.max_endpoint_separation_km:.2f} km")
    print("Sighting consistency:")
    for item in ranked:
        print(f"  {item['rank']}. {item['sighting_id']}: {item['miss_km']:.2f} km")
    print(f"Outputs written under {output}")
    return 0
