#!/usr/bin/env python3
"""Run SYNTHETIC Case 000 from committed inputs.

SYNTHETIC - NOT A REAL CLAIM. Every vessel, place and coordinate is invented.

Usage
-----
    python3 cases/000-synthetic-test-case/run_case.py
    python3 cases/000-synthetic-test-case/run_case.py --output-dir /tmp/case000

The runner validates sources and hashes, reconstructs the position, scores the
candidates, runs the drift and sensitivity interface, and writes public-safe
CSV, JSON, GeoJSON and an SVG map.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.drift import (  # noqa: E402
    DriftParameters,
    drift_geojson,
    load_environment_csv,
    sensitivity_runs,
    simulate,
    write_sensitivity_csv,
    write_track_csv,
)
from src.geo_output import (  # noqa: E402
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
from src.navigation import (  # noqa: E402
    BearingDistance,
    Declination,
    ReferencePoint,
    haversine_km,
    nautical_miles_to_km,
    reconstruct,
)
from src.scoring import (  # noqa: E402
    Candidate,
    EvidenceProfile,
    ScoreWeights,
    rank_candidates,
    score_candidate,
)
from src.source_table import validate_case  # noqa: E402

CASE_DIR = Path(__file__).resolve().parent
LABEL = "SYNTHETIC - NOT A REAL CLAIM"


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_ranked_markdown(path: Path, breakdowns) -> None:
    lines = [
        f"# Ranked candidates · {LABEL}",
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default=str(CASE_DIR))
    options = parser.parse_args(argv)
    output = Path(options.output_dir)
    results_dir = output / "results"
    figures_dir = output / "figures"
    results_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    config = json.loads((CASE_DIR / "case-config.json").read_text(encoding="utf-8"))
    decimals = int(config["public_precision"]["model_decimals"])
    candidate_decimals = int(config["public_precision"]["candidate_decimals"])

    print(f"Case 000 · {LABEL}")
    source_report = validate_case(CASE_DIR)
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

    candidate_rows = read_rows(CASE_DIR / "candidates.csv")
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
    write_ranked_markdown(results_dir / "ranked.md", breakdowns)

    reconstruction = {
        "case_id": config["case_id"],
        "synthetic": True,
        "label": LABEL,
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
        "note": "Search-priority area reconstructed from a synthetic report. Not a discovered location.",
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
    samples = load_environment_csv(CASE_DIR / drift_config["environment_csv"])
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
        figures_dir / "case000_map.svg",
        title="Case 000 · reconstructed position and candidates",
        subtitle=LABEL,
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
            MapRay(reference.lat, reference.lon, observation.bearing_deg, 45, "compass 245° (uncorrected)"),
            MapRay(
                reference.lat, reference.lon, position.true_bearing_deg, 45,
                f"true {position.true_bearing_deg:.1f}° (declination {declination.value_deg:+.1f}°)",
            ),
        ],
        caption=(
            "SYNTHETIC data, not a real place or wreck. The shaded area is a search-priority "
            "area, not a discovered location. Public coordinates are rounded."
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


if __name__ == "__main__":
    raise SystemExit(main())
