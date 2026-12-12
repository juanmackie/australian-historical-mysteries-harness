"""Wreck-matching type plugin (config ``type`` = ``wreck-matching``).

Runner signature: ``fn(case_dir, output_dir) -> int`` (see
``src/types``). This body was moved verbatim from ``src/run.py`` in P4
except the three Case-000 strings now read from optional config keys
(``runner_title``, ``map_title``, ``figure_stem`` below).

Required config keys (missing or malformed values raise
``KeyError``/``TypeError``/``ValueError``/``OSError``, which ``src.run``
converts to exit 2):
``public_precision`` (``model_decimals``, ``candidate_decimals``);
``reference``; ``declination``; ``observation`` (``bearing_deg``,
``distance_nm``, ``bearing_type``, ``bearing_uncertainty_deg``,
``distance_uncertainty_km``, ``date``); ``evidence_profile``;
``scoring_weights``; ``drift`` (``environment_csv``, ``start_time``,
``duration_hours``, ``start_uncertainty_km``,
``uncertainty_radius_km``, ``parameters``). Input files:
``candidates.csv`` and the drift ``environment_csv`` (relative to the
case directory); sources are validated with ``validate_case``.

Optional config keys (P4; when present each must be a non-empty
string, else ``ValueError``):

- ``runner_title``: stdout title prefix. Default: config ``case_id``,
  else the case-directory name.
- ``map_title``: SVG map title. Default:
  ``"<runner_title> · reconstructed position and candidates"``.
- ``figure_stem``: stem for ``figures/<figure_stem>.svg`` (no extension,
  no path separator). Default: sanitised ``case_id`` / directory name
  plus ``"_map"``.
- ``synthetic`` (bool) and ``label``: a synthetic case publishes
  ``"synthetic": true`` and shows its ``label`` (default the synthetic
  banner) in the ranked title, reconstruction, and map subtitle. A
  non-synthetic case publishes ``false`` and shows ``label`` only if
  configured (default empty). ``case_id`` itself is optional: the
  directory name is the fallback everywhere it is needed.
- ``compass_label``: map ray label for the uncorrected observation
  bearing. Default: ``"compass <bearing_deg>° (uncorrected)"``.

Case 000 sets ``runner_title="Case 000"``,
``map_title="Case 000 · reconstructed position and candidates"`` and
``figure_stem="case000_map"`` to preserve byte-identical outputs.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

from src.drift import (
    DriftParameters,
    drift_geojson,
    load_environment_csv,
    sensitivity_runs,
    simulate,
    write_sensitivity_csv,
    write_track_csv,
)
from src.geo_output import (
    MapPoint,
    MapPolygon,
    MapRay,
    assert_public_safe,
    feature_collection,
    point_feature,
    polygon_feature,
    redact_latlon,
    uncertainty_circle,
    write_csv,
    write_json,
    write_public_geojson,
    write_svg_map,
)
from src.navigation import (
    BearingDistance,
    Declination,
    ReferencePoint,
    haversine_km,
    nautical_miles_to_km,
    reconstruct,
)
from src.scoring import (
    Candidate,
    EvidenceProfile,
    ScoreWeights,
    rank_candidates,
    score_candidate,
)
from src.source_table import validate_case


SYNTHETIC_LABEL_DEFAULT = "SYNTHETIC - NOT A REAL CLAIM"


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_ranked_markdown(path: Path, breakdowns, label: str = "") -> None:
    title = f"# Ranked candidates · {label}" if label else "# Ranked candidates"
    lines = [
        title,
        "",
        "Scores are case policy, not truth. The breakdown column shows every",
        "weighted contribution and contradiction.",
        "",
        "| rank | candidate | total | eliminated | breakdown |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in breakdowns:
        lines.append(
            f"| {item.rank} | {item.candidate_id} | {item.total:.2f} | "
            f"{'yes' if item.eliminated else 'no'} | {item.explanation()} |"
        )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _optional_config_string(config: dict, key: str, default: str) -> str:
    if key not in config:
        return default
    value = config[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"case-config {key!r} must be a non-empty string")
    return value


def _default_figure_stem(case_id: str) -> str:
    slug = "".join(char if char.isalnum() or char in "-_" else "_" for char in case_id)
    slug = slug.strip("_-") or "case"
    return f"{slug}_map"


def figure_relpath(config: dict, case_dir: Path) -> str:
    """Expected figure path relative to the case/output root.

    Single source of truth for the figure filename, shared by the
    runner and ``methodology/verify.py`` byte comparison. Raises
    ``ValueError`` for a ``figure_stem`` containing a path separator
    or a non-string/empty optional value.
    """
    raw_case_id = config.get("case_id")
    case_id = str(raw_case_id) if raw_case_id else case_dir.name
    stem = _optional_config_string(config, "figure_stem", _default_figure_stem(case_id))
    if "/" in stem or "\\" in stem:
        raise ValueError("case-config 'figure_stem' must be a bare file stem, not a path")
    return f"figures/{stem}.svg"  


def _run_wreck_matching(case_dir: Path, output_dir: Path) -> int:
    output = output_dir
    results_dir = output / "results"
    figures_dir = output / "figures"
    results_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    config = json.loads((case_dir / "case-config.json").read_text(encoding="utf-8"))
    decimals = int(config["public_precision"]["model_decimals"])
    candidate_decimals = int(config["public_precision"]["candidate_decimals"])

    raw_case_id = config.get("case_id")
    case_id_for_defaults = str(raw_case_id) if raw_case_id else case_dir.name
    runner_title = _optional_config_string(config, "runner_title", case_id_for_defaults)
    map_title = _optional_config_string(
        config, "map_title", f"{runner_title} · reconstructed position and candidates"
    )
    figure_rel = figure_relpath(config, case_dir)

    synthetic = config.get("synthetic") is True
    raw_label = config.get("label")
    if raw_label is not None and not isinstance(raw_label, str):
        raise ValueError("case-config 'label' must be a string")
    label = (raw_label or "").strip() or (
        SYNTHETIC_LABEL_DEFAULT if synthetic else ""
    )
    print(f"{runner_title} · {label}" if label else runner_title)
    source_report = validate_case(case_dir)
    print(f"Source validation: {source_report.summary()}")
    if not source_report.ok:
        for error in source_report.errors:
            print(f"  ERROR {error}")
        return 1
    for warning in source_report.warnings:
        print(f"  WARN  {warning}")

    reference = ReferencePoint(**config["reference"])
    declination = Declination(**config["declination"])
    observation_config = config["observation"]
    observation = BearingDistance(
        reference=reference,
        bearing_deg=observation_config["bearing_deg"],
        distance_km=nautical_miles_to_km(observation_config["distance_nm"]),
        bearing_type=observation_config["bearing_type"],
        bearing_uncertainty_deg=observation_config["bearing_uncertainty_deg"],
        distance_uncertainty_km=observation_config["distance_uncertainty_km"],
    )
    position = reconstruct(observation, declination)

    candidate_rows = read_rows(case_dir / "candidates.csv")
    candidates = [Candidate.from_mapping(row) for row in candidate_rows]
    profile = EvidenceProfile(**config["evidence_profile"])
    weights = ScoreWeights(**config["scoring_weights"])
    breakdowns = rank_candidates(
        [
            score_candidate(candidate, position.lat, position.lon, profile, weights)
            for candidate in candidates
        ]
    )

    ranked_rows = [item.to_row() for item in breakdowns]
    write_csv(results_dir / "ranked.csv", ranked_rows, list(ranked_rows[0].keys()))
    write_ranked_markdown(results_dir / "ranked.md", breakdowns, label)

    reconstruction = {
        "case_id": case_id_for_defaults,
        "synthetic": synthetic,
        "label": label,
        "method": position.method,
        "reference": {
            "name": reference.name,
            "public_lat": round(reference.lat, decimals),
            "public_lon": round(reference.lon, decimals),
        },
        "observation": {
            "date": observation_config["date"],
            "bearing_deg": observation.bearing_deg,
            "bearing_type": observation.bearing_type,
            "bearing_uncertainty_deg": observation.bearing_uncertainty_deg,
            "distance_km": round(observation.distance_km, 3),
            "distance_uncertainty_km": observation.distance_uncertainty_km,
        },
        "declination": {
            "value_deg": declination.value_deg,
            "uncertainty_deg": declination.uncertainty_deg,
            "source": declination.source,
            "date": declination.date,
        },
        "true_bearing_deg": round(position.true_bearing_deg, 3),
        "public_center_lat": round(position.lat, decimals),
        "public_center_lon": round(position.lon, decimals),
        "uncertainty_radius_km": round(position.uncertainty_radius_km, 3),
        "note": (
            "Search-priority area reconstructed from a synthetic report. "
            "Not a discovered location."
            if synthetic
            else "Search-priority area reconstructed from the case "
            "observation. Not a discovered location."
        ),
    }
    assert_public_safe(reconstruction, max_decimals=decimals)
    write_json(results_dir / "reconstruction.json", reconstruction)

    candidate_features = []
    for item in breakdowns:
        candidate = next(c for c in candidates if c.candidate_id == item.candidate_id)
        candidate_features.append(
            point_feature(
                candidate.lat,
                candidate.lon,
                {
                    "candidate_id": candidate.candidate_id,
                    "name": candidate.name or "",
                    "rank": item.rank,
                    "total": round(item.total, 2),
                    "eliminated": item.eliminated,
                    "precision": f"public: rounded to {candidate_decimals} decimal places",
                },
                decimals=candidate_decimals,
            )
        )
    write_public_geojson(
        results_dir / "public_candidates.geojson",
        feature_collection(candidate_features),
        max_decimals=decimals,
    )

    center_lat, center_lon = redact_latlon(position.lat, position.lon, decimals)
    uncertainty_payload = feature_collection(
        [
            point_feature(
                position.lat,
                position.lon,
                {"kind": "reconstructed centre", "note": "Search-priority area, not a discovery."},
                decimals=decimals,
            ),
            polygon_feature(
                uncertainty_circle(
                    position.lat,
                    position.lon,
                    position.uncertainty_radius_km,
                    points=48,
                    decimals=decimals,
                ),
                {"kind": "bearing/distance uncertainty area"},
            ),
        ]
    )
    write_public_geojson(
        results_dir / "uncertainty_area.geojson", uncertainty_payload, max_decimals=decimals
    )

    drift_config = config["drift"]
    samples = load_environment_csv(case_dir / drift_config["environment_csv"])
    start = datetime.fromisoformat(drift_config["start_time"])
    end = start + timedelta(hours=drift_config["duration_hours"])
    drift_parameters = DriftParameters(**drift_config["parameters"])
    drift_result = simulate(
        position.lat, position.lon, start, samples, drift_parameters, end_time=end
    )
    write_track_csv(results_dir / "drift_track.csv", drift_result, decimals=decimals)
    sensitivity = sensitivity_runs(
        position.lat,
        position.lon,
        start,
        samples,
        drift_parameters,
        start_uncertainty_km=drift_config["start_uncertainty_km"],
    )
    write_sensitivity_csv(
        results_dir / "drift_sensitivity.csv", sensitivity, decimals=decimals
    )
    write_public_geojson(
        results_dir / "drift_positions.geojson",
        drift_geojson(drift_result, drift_config["uncertainty_radius_km"], decimals=decimals),
        max_decimals=decimals,
    )

    map_points = [
        MapPoint(reference.lat, reference.lon, f"{reference.name} (reference)", "reference"),
        MapPoint(
            position.lat, position.lon, f"Reconstructed centre ±{position.uncertainty_radius_km:.1f} km",
            "reconstructed",
        ),
    ]
    for item in breakdowns:
        candidate = next(c for c in candidates if c.candidate_id == item.candidate_id)
        distance = haversine_km(position.lat, position.lon, candidate.lat, candidate.lon)
        suffix = " (eliminated)" if item.eliminated else ""
        map_points.append(
            MapPoint(
                candidate.lat,
                candidate.lon,
                f"{candidate.name or candidate.candidate_id} {distance:.1f} km{suffix}",
                "candidate",
            )
        )
    write_svg_map(
        output / figure_rel,
        title=map_title,
        subtitle=label,
        center_lat=position.lat,
        center_lon=position.lon,
        extent_km=45,
        points=map_points,
        polygons=[
            MapPolygon(
                position.uncertainty_polygon,
                f"bearing/distance uncertainty (±{position.uncertainty_radius_km:.1f} km radius)",
                "uncertainty",
            )
        ],
        rays=[
            MapRay(reference.lat, reference.lon, observation.bearing_deg, 45, _optional_config_string(config, "compass_label", f"compass {observation.bearing_deg:g}° (uncorrected)")),
            MapRay(
                reference.lat, reference.lon, position.true_bearing_deg, 45,
                f"true {position.true_bearing_deg:.1f}° (declination {declination.value_deg:+.1f}°)",
            ),
        ],
        caption=(
            "SYNTHETIC data, not a real place or wreck. The shaded area is a search-priority "
            "area, not a discovered location. Public coordinates are rounded."
            if synthetic
            else "The shaded area is a search-priority area, not a discovered "
            "location. Public coordinates are rounded."
        ),
    )

    print(f"Reconstructed centre (public): {center_lat}, {center_lon} ±{position.uncertainty_radius_km:.2f} km")
    print("Ranking:")
    for item in breakdowns:
        print(
            f"  {item.rank}. {item.candidate_id}: {item.total:.2f}"
            f"{' ELIMINATED' if item.eliminated else ''}"
        )
    print(f"Drift endpoint (public): {redact_latlon(drift_result.endpoint_lat, drift_result.endpoint_lon, decimals)}")
    print(f"Sensitivity endpoint spread: {sensitivity.max_endpoint_separation_km:.2f} km")
    print(f"Outputs written under {output}")
    return 0
