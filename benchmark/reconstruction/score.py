#!/usr/bin/env python3
"""Score bearing reconstruction against generated positions of known truth.

Run: python3 benchmark/reconstruction/score.py [--json]

Each scenario was generated from a true position and then *reported* the way a
historical account does (compass-point bearings, whole miles, true or magnetic
convention). The function under test is
:func:`src.vetamore.analyse_reports`: does it recover the convention, the unit
and the position?

Output ends with exactly one metric line (``--json`` prints the report
instead, with the same number at ``metric.value``):

    METRIC reconstruction_median_km=<value>

Lower is better. The metric is the median great-circle distance, in km, from
the scenario truth to the estimate the module reports as its primary one. The
report also states each estimate mode separately, so a change of estimator can
be judged on the same corpus.

This is calibration on invented geometry, not a claim about any real case. The
historian's noise is worse than compass-point rounding; the corpus measures
the machinery, not the sea.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from src.navigation import Declination, ReferencePoint, haversine_km  # noqa: E402
from src.vetamore import DirectionReport, analyse_reports  # noqa: E402


def _load_corpus():
    spec = importlib.util.spec_from_file_location("reconstruction_corpus", HERE / "corpus.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


corpus = _load_corpus()


def _run_scenario(case: dict) -> dict:
    reports = [
        DirectionReport(
            reference=ReferencePoint(
                name=report["reference_name"],
                lat=report["reference_lat"],
                lon=report["reference_lon"],
            ),
            bearing_deg=report["bearing_deg"],
            distance=report["distance"],
            unit=report["unit"],
        )
        for report in case["reports"]
    ]
    declinations = {
        report["reference_name"]: Declination(
            value_deg=case["declination_deg"],
            uncertainty_deg=0.5,
            source="generated scenario",
            date="generated",
        )
        for report in case["reports"]
    }
    analysis = analyse_reports(reports, declinations)
    best = analysis.best_result()
    modes = {estimate.mode: estimate for estimate in best.estimates}
    errors = {
        mode: haversine_km(case["truth_lat"], case["truth_lon"], est.lat, est.lon)
        for mode, est in modes.items()
    }
    primary_error = haversine_km(
        case["truth_lat"], case["truth_lon"], analysis.primary_lat, analysis.primary_lon
    )
    return {
        "scenario_id": case["scenario_id"],
        "primary_km": primary_error,
        "mode_km": errors,
        "convention_recovered": (
            analysis.best_convention == case["reported_convention"]
            and analysis.best_unit == case["reported_unit"]
        ),
        "convention_ambiguous": analysis.convention_ambiguous,
        "gap_margin_ratio": analysis.gap_margin_ratio,
        "reported_convention": case["reported_convention"],
        "best_convention": analysis.best_convention,
        "reported_unit": case["reported_unit"],
        "best_unit": analysis.best_unit,
    }


def build_report() -> dict:
    rows = [_run_scenario(case) for case in corpus.CASES]
    primary = [row["primary_km"] for row in rows]
    mode_medians: dict[str, float] = {}
    for mode in ("midpoint", "ray_intersection", "reciprocal"):
        values = [row["mode_km"][mode] for row in rows if mode in row["mode_km"]]
        if values:
            mode_medians[mode] = statistics.median(values)
    recovered = sum(1 for row in rows if row["convention_recovered"])
    ambiguous = sum(1 for row in rows if row["convention_ambiguous"])
    decisive = [row for row in rows if not row["convention_ambiguous"]]
    decisive_recovered = sum(1 for row in decisive if row["convention_recovered"])
    return {
        "metric": {
            "name": "reconstruction_median_km",
            "value": statistics.median(primary),
        },
        "scores": {
            "median_km": statistics.median(primary),
            "max_km": max(primary),
            "median_by_mode_km": mode_medians,
            "convention_recovered": recovered,
            "convention_ambiguous": ambiguous,
            "decisive_scenarios": len(decisive),
            "decisive_recovered": decisive_recovered,
            "scenarios": len(rows),
        },
        "worst": sorted(rows, key=lambda row: -row["primary_km"])[:5],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="benchmark/reconstruction/score.py",
        description=(
            "Measure bearing reconstruction against generated truth and print "
            "METRIC reconstruction_median_km=<value>."
        ),
    )
    parser.add_argument("--json", action="store_true")
    options = parser.parse_args(argv)

    report = build_report()
    scores = report["scores"]

    if options.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0

    print(
        f"reconstruction corpus: {scores['scenarios']} scenarios, "
        f"{corpus.report_count()} reports"
    )
    print(
        f"  median error={scores['median_km']:.3f} km  "
        f"worst={scores['max_km']:.3f} km  "
        f"convention+unit recovered={scores['convention_recovered']}/"
        f"{scores['scenarios']}"
    )
    print(
        f"  convention ambiguous in {scores['convention_ambiguous']}/"
        f"{scores['scenarios']} scenarios; among the "
        f"{scores['decisive_scenarios']} decisive ones, recovered "
        f"{scores['decisive_recovered']}"
    )
    for mode, value in sorted(scores["median_by_mode_km"].items()):
        print(f"  mode {mode}: median {value:.3f} km")
    print(f"METRIC reconstruction_median_km={scores['median_km']:.6f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
