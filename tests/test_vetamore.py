"""Tests for the Vetamore multi-observation technique (synthetic geometry)."""

import csv
import json
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.navigation import (  # noqa: E402
    CandidatePosition,
    Declination,
    ReferencePoint,
    haversine_km,
    initial_bearing_deg,
)
from src.vetamore import DirectionReport, analyse_reports, parse_observations  # noqa: E402

REF_A = ReferencePoint("Ref A", 0.0, 0.0)
REF_B = ReferencePoint("Ref B", 0.0, 2.0)
TRUE_POINT = (1.0, 1.0)
DECLINATION = Declination(
    value_deg=-10.0,
    uncertainty_deg=0.5,
    source="synthetic test declination",
    date="1917-02-07",
)


def exact_reports(unit="km"):
    """Unrounded reports from both refs to TRUE_POINT (unit=km)."""
    reports = []
    for ref in (REF_A, REF_B):
        bearing = initial_bearing_deg(ref.lat, ref.lon, *TRUE_POINT)
        distance = haversine_km(ref.lat, ref.lon, *TRUE_POINT)
        reports.append(DirectionReport(ref, bearing, distance, unit))
    return reports


def rounded_magnetic_reports():
    """Whole-degree magnetic bearings + whole nautical miles to TRUE_POINT."""
    reports = []
    for ref in (REF_A, REF_B):
        true_bearing = initial_bearing_deg(ref.lat, ref.lon, *TRUE_POINT)
        magnetic = round(true_bearing - DECLINATION.value_deg) % 360
        distance_nm = round(haversine_km(ref.lat, ref.lon, *TRUE_POINT) / 1.852)
        reports.append(
            DirectionReport(ref, float(magnetic), float(distance_nm), "nautical")
        )
    return reports


CANDIDATES = [
    CandidatePosition("NEAR", 1.01, 1.01),
    CandidatePosition("FAR", 2.0, 2.0),
    CandidatePosition("OTHER", 0.2, 1.8),
]


class ExactGeometryTests(unittest.TestCase):
    def test_all_three_modes_recover_the_true_point(self):
        analysis = analyse_reports(exact_reports(), {}, CANDIDATES)
        self.assertEqual(len(analysis.results), 1)  # true/km only
        result = analysis.results[0]
        self.assertLess(result.endpoint_gap_km, 0.5)
        for estimate in result.estimates:
            self.assertLess(haversine_km(estimate.lat, estimate.lon, *TRUE_POINT), 1.0)
        self.assertEqual(analysis.consistent_winner_id, "NEAR")
        self.assertEqual(analysis.winner_id, "NEAR")
        self.assertEqual(analysis.winner_fraction, 1.0)
        self.assertEqual(analysis.winner_wins, analysis.winner_total)

    def test_single_report_and_single_reference_are_rejected(self):
        with self.assertRaises(ValueError):
            analyse_reports(exact_reports()[:1])
        same_ref = [
            DirectionReport(REF_A, 10.0, 5.0),
            DirectionReport(REF_A, 80.0, 5.0),
        ]
        with self.assertRaises(ValueError):
            analyse_reports(same_ref)


class ConventionSelectionTests(unittest.TestCase):
    def test_magnetic_nautical_wins_by_gap_closure(self):
        declinations = {"Ref A": DECLINATION, "Ref B": DECLINATION}
        analysis = analyse_reports(rounded_magnetic_reports(), declinations, CANDIDATES)
        self.assertEqual(analysis.best_convention, "magnetic")
        self.assertEqual(analysis.best_unit, "nautical")
        gaps = {(r.convention, r.unit): r.endpoint_gap_km for r in analysis.results}
        self.assertLess(gaps[("magnetic", "nautical")], gaps[("true", "nautical")])
        self.assertLess(gaps[("magnetic", "nautical")], gaps[("magnetic", "statute")])
        self.assertLess(
            haversine_km(analysis.primary_lat, analysis.primary_lon, *TRUE_POINT),
            15.0,
        )
        self.assertEqual(analysis.consistent_winner_id, "NEAR")

    def test_optimal_rotation_recovers_declination_on_true_reading(self):
        declinations = {"Ref A": DECLINATION, "Ref B": DECLINATION}
        analysis = analyse_reports(rounded_magnetic_reports(), declinations, CANDIDATES)
        true_nautical = next(
            r
            for r in analysis.results
            if r.convention == "true" and r.unit == "nautical"
        )
        self.assertAlmostEqual(true_nautical.optimal_rotation_deg, -10.0, delta=3.0)

    def test_magnetic_combo_omitted_without_full_declinations(self):
        analysis = analyse_reports(rounded_magnetic_reports(), {}, CANDIDATES)
        self.assertEqual({r.convention for r in analysis.results}, {"true"})

    def test_comparison_rows_cover_every_combination_and_mode(self):
        declinations = {"Ref A": DECLINATION, "Ref B": DECLINATION}
        analysis = analyse_reports(rounded_magnetic_reports(), declinations, CANDIDATES)
        rows = analysis.comparison_rows()
        # 2 conventions x 2 units x 3 modes x 3 candidates
        self.assertEqual(len(rows), 36)
        ranks = sorted(
            r["rank"]
            for r in rows
            if r["convention"] == "magnetic"
            and r["unit"] == "nautical"
            and r["mode"] == "midpoint"
        )
        self.assertEqual(ranks, [1, 2, 3])


class SolverRobustnessTests(unittest.TestCase):
    def test_traced_diverging_geometry_converges(self):
        # Regression: undamped Gauss-Newton oscillated to ±89° latitude
        # on exactly this geometry (reviewer-traced seed case).
        reports = [
            DirectionReport(
                ReferencePoint("A", -35.038, 148.556), 264.866, 17.748, "nautical"
            ),
            DirectionReport(
                ReferencePoint("B", -35.62, 148.389), 357.816, 63.224, "nautical"
            ),
        ]
        analysis = analyse_reports(reports, {}, [CandidatePosition("X", -35.0, 148.5)])
        ray = next(
            e for e in analysis.results[0].estimates if e.mode == "ray_intersection"
        )
        for report in reports:
            actual = initial_bearing_deg(
                report.reference.lat, report.reference.lon, ray.lat, ray.lon
            )
            diff = abs((actual - report.bearing_deg + 180.0) % 360.0 - 180.0)
            self.assertLess(diff, 0.05)

    def test_seeded_geometries_solve_or_degrade_gracefully(self):
        # Honest coverage: midpoint and ray estimates are exact by
        # construction here and must always land on the true point;
        # reciprocal estimates legitimately shift with meridian
        # convergence at these separations, so they are only required
        # to be present in nearly all cases (degradation is allowed).
        rng = random.Random(20261213)
        evaluated = 0
        reciprocal_present = 0
        for case in range(30):
            with self.subTest(case=case):
                refs = [
                    ReferencePoint(
                        f"R{i}", rng.uniform(-39, -33), rng.uniform(147, 153)
                    )
                    for i in range(2)
                ]
                point = (rng.uniform(-39, -33), rng.uniform(147, 153))
                if (
                    haversine_km(refs[0].lat, refs[0].lon, refs[1].lat, refs[1].lon)
                    < 20
                ):
                    continue
                reports = [
                    DirectionReport(
                        ref,
                        initial_bearing_deg(ref.lat, ref.lon, *point),
                        haversine_km(ref.lat, ref.lon, *point),
                        "km",
                    )
                    for ref in refs
                ]
                evaluated += 1
                analysis = analyse_reports(
                    reports, {}, [CandidatePosition("P", *point)]
                )
                self.assertLess(
                    haversine_km(analysis.primary_lat, analysis.primary_lon, *point),
                    2.0,
                )
                estimates = {e.mode: e for e in analysis.results[0].estimates}
                ray = estimates["ray_intersection"]
                self.assertLess(haversine_km(ray.lat, ray.lon, *point), 2.0)
                if "reciprocal" in estimates:
                    reciprocal_present += 1
        self.assertGreaterEqual(reciprocal_present, evaluated - 1)

    def test_antipodal_endpoints_degrade_to_first_endpoint(self):
        quarter = 10007.0
        reports = [
            DirectionReport(ReferencePoint("A", 0.0, 0.0), 90.0, quarter, "km"),
            DirectionReport(ReferencePoint("B", 0.0, 180.0), 90.0, quarter, "km"),
        ]
        analysis = analyse_reports(reports, {}, [CandidatePosition("X", 0.0, 90.0)])
        self.assertAlmostEqual(analysis.primary_lat, 0.0, delta=1.0)
        self.assertAlmostEqual(analysis.primary_lon, 90.0, delta=1.0)

    def test_winner_total_counts_only_available_modes(self):
        reports = [
            DirectionReport(ReferencePoint("A", 0.0, 0.0), 90.0, 50.0, "km"),
            DirectionReport(ReferencePoint("B", 0.0, 10.0), 90.0, 50.0, "km"),
        ]
        analysis = analyse_reports(reports, {}, [CandidatePosition("X", 0.0, 5.45)])
        expected_total = sum(len(r.estimates) for r in analysis.results)
        self.assertEqual(analysis.winner_total, expected_total)
        self.assertLessEqual(analysis.winner_fraction, 1.0)
        self.assertEqual(
            analysis.winner_fraction,
            analysis.winner_wins / analysis.winner_total
            if analysis.winner_total
            else 0.0,
        )


class ParseObservationsTests(unittest.TestCase):
    def _spec(self):
        return {
            "declinations": {
                "Ref A": {
                    "value_deg": -10.0,
                    "uncertainty_deg": 0.5,
                    "source": "synthetic",
                    "date": "1917-02-07",
                    "source_id": "SRC-1",
                }
            },
            "observations": [
                {
                    "reference": {"name": "Ref A", "lat": 0.0, "lon": 0.0},
                    "bearing_deg": 90.0,
                    "distance": 20.0,
                    "distance_unit": "nautical",
                    "source_id": "SRC-1",
                },
                {
                    "reference": {"name": "Ref B", "lat": 0.0, "lon": 2.0},
                    "bearing_deg": 270.0,
                    "distance": 20.0,
                    "distance_unit": "nautical",
                    "source_id": "SRC-2",
                },
            ],
        }

    def test_valid_spec_parses(self):
        reports, declinations = parse_observations(self._spec(), {"SRC-1", "SRC-2"})
        self.assertEqual(len(reports), 2)
        self.assertEqual(declinations["Ref A"].value_deg, -10.0)
        self.assertIn("SRC-1", declinations["Ref A"].source)

    def test_missing_and_unknown_source_ids_rejected(self):
        spec = self._spec()
        del spec["observations"][0]["source_id"]
        with self.assertRaises(ValueError) as caught:
            parse_observations(spec, {"SRC-1", "SRC-2"})
        self.assertIn("observations.json", str(caught.exception))
        spec = self._spec()
        spec["observations"][1]["source_id"] = "SRC-404"
        with self.assertRaises(ValueError):
            parse_observations(spec, {"SRC-1", "SRC-2"})

    def test_unused_declinations_rejected(self):
        spec = self._spec()
        spec["declinations"]["Ref C"] = dict(spec["declinations"]["Ref A"])
        with self.assertRaises(ValueError) as caught:
            parse_observations(spec, {"SRC-1", "SRC-2"})
        self.assertIn("match no observation", str(caught.exception))
        spec = self._spec()
        spec["declinations"] = {"Ref Z": spec["declinations"]["Ref A"]}
        with self.assertRaises(ValueError):
            parse_observations(spec, {"SRC-1", "SRC-2"})

    def test_non_finite_values_rejected_by_report(self):
        with self.assertRaises(ValueError):
            DirectionReport(REF_A, float("nan"), 10.0)
        with self.assertRaises(ValueError):
            DirectionReport(REF_A, 90.0, float("inf"))

    def test_too_many_reports_rejected(self):
        spec = self._spec()
        spec["observations"] = spec["observations"] * 11
        with self.assertRaises(ValueError):
            parse_observations(spec, {"SRC-1", "SRC-2"})


class RunnerIntegrationTests(unittest.TestCase):
    def test_multi_observation_case_runs_end_to_end(self):
        fixture = ROOT / "cases" / "000-synthetic-test-case"
        with tempfile.TemporaryDirectory() as tmp:
            case_copy = Path(tmp) / fixture.name
            shutil.copytree(
                fixture, case_copy, ignore=shutil.ignore_patterns("__pycache__")
            )
            config = json.loads(
                (case_copy / "case-config.json").read_text(encoding="utf-8")
            )
            with (case_copy / "candidates.csv").open(encoding="utf-8") as handle:
                rows = {r["candidate_id"]: r for r in csv.DictReader(handle)}
            alpha = rows["SYN-CAND-01"]
            echo = rows["SYN-CAND-05"]
            true_point = (float(alpha["position_lat"]), float(alpha["position_lon"]))
            declination = config["declination"]
            refs = [
                config["reference"],
                {
                    "name": echo["candidate_name_if_any"],
                    "lat": float(echo["position_lat"]),
                    "lon": float(echo["position_lon"]),
                },
            ]
            observations = []
            for ref in refs:
                true_bearing = initial_bearing_deg(ref["lat"], ref["lon"], *true_point)
                magnetic = round(true_bearing - declination["value_deg"]) % 360
                distance_nm = round(
                    haversine_km(ref["lat"], ref["lon"], *true_point) / 1.852
                )
                observations.append(
                    {
                        "reference": ref,
                        "bearing_deg": float(magnetic),
                        "distance": float(distance_nm),
                        "distance_unit": "nautical",
                        "source_id": "SRC-0001",
                    }
                )
            (case_copy / "inputs" / "observations.json").write_text(
                json.dumps(
                    {
                        "date": config["observation"]["date"],
                        "declinations": {
                            ref["name"]: {**declination, "source_id": "SRC-0002"}
                            for ref in refs
                        },
                        "observations": observations,
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, "-m", "src.run", str(case_copy)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            comparison = case_copy / "results" / "vetamore_comparison.csv"
            self.assertTrue(comparison.is_file())
            with comparison.open(encoding="utf-8") as handle:
                self.assertGreater(len(list(csv.DictReader(handle))), 0)
            reconstruction = json.loads(
                (case_copy / "results" / "reconstruction.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(reconstruction["best_convention"], "magnetic")
            self.assertEqual(reconstruction["best_unit"], "nautical")
            self.assertEqual(reconstruction["winner_id"], "SYN-CAND-01")
            self.assertEqual(reconstruction["consistent_winner_id"], "SYN-CAND-01")
            self.assertEqual(reconstruction["winner_fraction"], 1.0)
            self.assertTrue((case_copy / "results" / "ranked.csv").is_file())
            self.assertTrue((case_copy / "figures" / "case000_map.svg").is_file())
            # The verifier's path-aware compare list accepts this case.
            verify = subprocess.run(
                [
                    sys.executable,
                    "methodology/verify.py",
                    "--case-path",
                    str(case_copy),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=300,
            )
            self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)
            self.assertIn("0 failed", verify.stdout)


if __name__ == "__main__":
    unittest.main()
