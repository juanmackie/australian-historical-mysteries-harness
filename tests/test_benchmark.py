"""Tests for the retrodiction benchmark readiness harness (src/benchmark.py)."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.benchmark import (  # noqa: E402
    build_measurement_report,
    build_report,
    main,
)
from src.navigation import destination_point  # noqa: E402

BENCHMARK = ROOT / "benchmark"
MANIFEST = BENCHMARK / "manifest.json"
CASES_DIR = BENCHMARK / "cases"
CASE_IDS = {
    "1904-ss-nemesis",
    "1914-hmas-ae1",
    "1931-southern-cloud",
    "1941-hmas-sydney-ii",
    "1941-hsk-kormoran",
    "1942-ss-iron-crown",
    "1943-ahs-centaur",
}


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.raw = MANIFEST.read_text(encoding="utf-8")
        self.manifest = json.loads(self.raw)
        self.cases = {case["case_id"]: case for case in self.manifest["cases"]}

    def test_version_and_seven_proposed_cases(self):
        # version 2 added the label, measurement and signoff blocks.
        self.assertEqual(self.manifest["version"], 2)
        self.assertEqual(set(self.cases), CASE_IDS)
        for case in self.cases.values():
            self.assertEqual(case["split"], "heldout_proposed")
            self.assertEqual(case["freeze_status"], "proposed_not_frozen")
            self.assertTrue(case["label_coarse"])
            self.assertTrue(case["label_source_urls"])
            self.assertTrue(case["human_checks"])

    def test_cutoffs_are_the_sourced_dates(self):
        self.assertEqual(self.cases["1904-ss-nemesis"]["cutoff_date"], "2022-05")
        self.assertEqual(self.cases["1942-ss-iron-crown"]["cutoff_date"], "2019-04-23")
        # Month bound only: the exact encounter day is not sourced.
        self.assertEqual(self.cases["1931-southern-cloud"]["cutoff_date"], "1958-10")
        self.assertEqual(self.cases["1914-hmas-ae1"]["cutoff_date"], "2017-12-20")
        self.assertEqual(self.cases["1943-ahs-centaur"]["cutoff_date"], "2009-12-20")
        self.assertEqual(self.cases["1941-hmas-sydney-ii"]["cutoff_date"], "2008-03-12")
        self.assertEqual(self.cases["1941-hsk-kormoran"]["cutoff_date"], "2008-03-12")

    def test_no_decimal_coordinates_or_depth_figures(self):
        # Same digit-dot-digit convention the case directories are scanned for.
        self.assertNotRegex(self.raw, r"\d\.\d")


class BuildReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = build_report(MANIFEST, CASES_DIR)
        cls.entries = {entry["case_id"]: entry for entry in cls.report["entries"]}

    def test_seven_entries_with_manifest_fields(self):
        self.assertEqual(len(self.report["entries"]), 7)
        self.assertEqual(set(self.entries), CASE_IDS)
        self.assertEqual(self.entries["1904-ss-nemesis"]["cutoff_date"], "2022-05")
        self.assertEqual(self.entries["1942-ss-iron-crown"]["cutoff_date"], "2019-04-23")
        self.assertEqual(self.entries["1931-southern-cloud"]["cutoff_date"], "1958-10")
        self.assertEqual(self.entries["1914-hmas-ae1"]["cutoff_date"], "2017-12-20")
        self.assertEqual(self.entries["1943-ahs-centaur"]["cutoff_date"], "2009-12-20")
        self.assertEqual(self.entries["1941-hmas-sydney-ii"]["cutoff_date"], "2008-03-12")
        self.assertEqual(self.entries["1941-hsk-kormoran"]["cutoff_date"], "2008-03-12")
        for entry in self.entries.values():
            self.assertEqual(entry["split"], "heldout_proposed")
            self.assertEqual(entry["freeze_status"], "proposed_not_frozen")

    def test_each_case_is_sourced_and_ready_for_review(self):
        for case_id, entry in self.entries.items():
            with self.subTest(case_id=case_id):
                self.assertGreaterEqual(entry["maturity_level"], 2)
                self.assertEqual(entry["maturity_name"], "Sourced")
                self.assertTrue(entry["quotes"]["ok"])
                self.assertGreater(entry["quotes"]["rows"], 0)
                self.assertTrue(entry["validate_ok"])
                self.assertTrue(entry["claim_lint_clean"])
                self.assertTrue(entry["ready_for_freeze_review"])

    def test_provisional_counts(self):
        # Strict prefix counter: Southern Cloud all-provisional; Iron
        # Crown carries no prefix (its freeze checks are counted
        # separately below); AE1 mixes three prefixed rows with three
        # dated rows; Centaur mixes six prefixed modern summaries with
        # one dated 1988 publication; Nemesis has five prefixed modern
        # summaries and no dated row; Sydney II mixes four prefixed
        # modern summaries with two dated pre-cutoff publications;
        # Kormoran mixes three prefixed modern summaries with three
        # dated pre-cutoff publications.
        self.assertEqual(self.entries["1931-southern-cloud"]["provisional_rows"], 3)
        self.assertEqual(self.entries["1942-ss-iron-crown"]["provisional_rows"], 0)
        self.assertEqual(self.entries["1914-hmas-ae1"]["provisional_rows"], 3)
        self.assertEqual(self.entries["1914-hmas-ae1"]["dated_rows"], 3)
        self.assertEqual(self.entries["1943-ahs-centaur"]["provisional_rows"], 6)
        self.assertEqual(self.entries["1943-ahs-centaur"]["dated_rows"], 1)
        self.assertEqual(self.entries["1904-ss-nemesis"]["provisional_rows"], 5)
        self.assertEqual(self.entries["1904-ss-nemesis"]["dated_rows"], 0)
        self.assertEqual(self.entries["1941-hmas-sydney-ii"]["provisional_rows"], 4)
        self.assertEqual(self.entries["1941-hmas-sydney-ii"]["dated_rows"], 2)
        self.assertEqual(self.entries["1941-hsk-kormoran"]["provisional_rows"], 3)
        self.assertEqual(self.entries["1941-hsk-kormoran"]["dated_rows"], 3)
        self.assertGreaterEqual(
            self.entries["1942-ss-iron-crown"]["freeze_check_rows"], 1
        )
        self.assertGreaterEqual(
            self.entries["1914-hmas-ae1"]["freeze_check_rows"], 1
        )
        self.assertGreaterEqual(
            self.entries["1943-ahs-centaur"]["freeze_check_rows"], 1
        )
        self.assertGreaterEqual(
            self.entries["1904-ss-nemesis"]["freeze_check_rows"], 1
        )
        self.assertGreaterEqual(
            self.entries["1941-hmas-sydney-ii"]["freeze_check_rows"], 1
        )
        self.assertGreaterEqual(
            self.entries["1941-hsk-kormoran"]["freeze_check_rows"], 1
        )
        for entry in self.entries.values():
            self.assertEqual(
                entry["provisional_rows"] + entry["dated_rows"],
                entry["quotes"]["rows"],
            )

    def test_summary_reports_nothing_frozen(self):
        self.assertEqual(self.report["summary"]["cases"], 7)
        self.assertEqual(self.report["summary"]["ready_for_freeze_review"], 7)
        self.assertEqual(self.report["summary"]["frozen"], 0)

    def test_readiness_report_carries_no_model_numbers(self):
        self.assertEqual(self.report["measurement"], "readiness_report_only")
        self.assertIn("--measure", self.report["measurement_detail"])
        # No coverage/rank/area numbers are fabricated.
        self.assertNotIn("coverage", self.report)
        self.assertNotIn("rank", self.report)
        self.assertNotIn("area", self.report)

    def test_missing_case_directory_raises_value_error_naming_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "cases": [{"case_id": "does-not-exist"}],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as raised:
                build_report(manifest, CASES_DIR)
            self.assertIn("does-not-exist", str(raised.exception))

    def test_missing_cases_directory_raises_value_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                build_report(MANIFEST, Path(tmp) / "no-cases")


class MeasurementReportTests(unittest.TestCase):
    @staticmethod
    def _model_input(observation: dict, label: dict) -> dict:
        return {"source_id": "SRC-T01", "observation": observation, "label": label}

    @staticmethod
    def _observation(**overrides) -> dict:
        observation = {
            "reference_lat": 0.0,
            "reference_lon": 0.0,
            "bearing_deg_true": 90.0,
            "distance_km": 100.0,
            "bearing_uncertainty_deg": 0.0,
            "distance_uncertainty_km": 0.0,
        }
        observation.update(overrides)
        return observation

    def _write_fixture(self, tmp: str, model_input: dict | None) -> tuple[Path, Path]:
        base = Path(tmp)
        case_dir = base / "cases" / "synthetic-case"
        case_dir.mkdir(parents=True)
        if model_input is not None:
            (case_dir / "model-input.json").write_text(
                json.dumps(model_input), encoding="utf-8"
            )
        manifest = base / "manifest.json"
        manifest.write_text(
            json.dumps({"version": 1, "cases": [{"case_id": "synthetic-case"}]}),
            encoding="utf-8",
        )
        return manifest, base / "cases"

    def test_covered_case(self):
        # Label point is exactly the predicted centre, with 1 km tolerance.
        point = destination_point(0.0, 0.0, 90.0, 100.0)
        model_input = self._model_input(
            self._observation(),
            {
                "point_lat": point[0],
                "point_lon": point[1],
                "tolerance_km": 1.0,
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, model_input)
            report = build_measurement_report(manifest, cases_dir)
        entry = report["entries"][0]
        self.assertTrue(entry["measured"])
        self.assertTrue(entry["covered"])
        self.assertEqual(entry["miss_km"], 0.0)
        self.assertEqual(entry["radius_km"], 0.0)
        self.assertEqual(report["coverage"], {"measured": 1, "covered": 1})

    def test_uncovered_case(self):
        # Label point sits about 200 km beyond a zero-radius prediction.
        point = destination_point(0.0, 0.0, 90.0, 300.0)
        model_input = self._model_input(
            self._observation(),
            {
                "point_lat": point[0],
                "point_lon": point[1],
                "tolerance_km": 0.0,
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, model_input)
            report = build_measurement_report(manifest, cases_dir)
        entry = report["entries"][0]
        self.assertTrue(entry["measured"])
        self.assertFalse(entry["covered"])
        self.assertGreater(entry["miss_km"], 190.0)
        self.assertEqual(report["coverage"], {"measured": 1, "covered": 0})

    @staticmethod
    def _corridor_input(**overrides) -> dict:
        model_input = {
            "model": "route_corridor",
            "source_id": "SRC-T02",
            "basis": "synthetic test corridor",
            "route": {
                "from_name": "A",
                "from_lat": 0.0,
                "from_lon": 0.0,
                "to_name": "B",
                "to_lat": 0.0,
                "to_lon": 2.0,
            },
            "corridor_width_km": 10.0,
            "label": {
                "source_id": "SRC-T03",
                "locality_text": "synthetic label",
                "point_lat": 0.0,
                "point_lon": 1.0,
                "tolerance_km": 0.0,
            },
        }
        model_input.update(overrides)
        return model_input

    def test_corridor_covered_case(self):
        # Label point sits on the route centreline: zero miss, covered.
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, self._corridor_input())
            report = build_measurement_report(manifest, cases_dir)
        entry = report["entries"][0]
        self.assertTrue(entry["measured"])
        self.assertTrue(entry["covered"])
        self.assertEqual(entry["miss_km"], 0.0)
        self.assertEqual(entry["radius_km"], 10.0)
        self.assertEqual(entry["predicted_centre"], {"lat": 0.0, "lon": 1.0})
        self.assertEqual(report["coverage"], {"measured": 1, "covered": 1})

    def test_corridor_uncovered_case(self):
        # Label point is about 111 km north of the route, far outside a
        # 10 km corridor.
        model_input = self._corridor_input()
        model_input["label"]["point_lat"] = 1.0
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, model_input)
            report = build_measurement_report(manifest, cases_dir)
        entry = report["entries"][0]
        self.assertTrue(entry["measured"])
        self.assertFalse(entry["covered"])
        self.assertGreater(entry["miss_km"], 100.0)
        self.assertEqual(report["coverage"], {"measured": 1, "covered": 0})

    def test_corridor_negative_width_raises_value_error_naming_case(self):
        model_input = self._corridor_input(corridor_width_km=-1.0)
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, model_input)
            with self.assertRaises(ValueError) as raised:
                build_measurement_report(manifest, cases_dir)
        self.assertIn("synthetic-case", str(raised.exception))
        self.assertIn("corridor_width_km", str(raised.exception))

    def test_real_southern_cloud_is_measured_with_public_safe_numbers(self):
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entries = {entry["case_id"]: entry for entry in report["entries"]}
        entry = entries["1931-southern-cloud"]
        self.assertTrue(entry["measured"])
        self.assertIsInstance(entry["miss_km"], float)
        self.assertIsInstance(entry["radius_km"], float)
        centre = entry["predicted_centre"]
        self.assertEqual(centre["lat"], round(centre["lat"], 2))
        self.assertEqual(centre["lon"], round(centre["lon"], 2))
        # Deterministic v1 corridor inputs: Kiandra label point is
        # 26.63 km from the Sydney-Melbourne segment, inside the 75 km
        # corridor half-width (no label tolerance needed).
        self.assertEqual(entry["miss_km"], 26.63)
        self.assertEqual(entry["radius_km"], 75.0)
        self.assertTrue(entry["covered"])

    def test_unknown_model_raises_value_error(self):
        model_input = {
            "model": "bogus",
            **self._model_input(
                self._observation(),
                {"point_lat": 0.0, "point_lon": 1.0, "tolerance_km": 1.0},
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, model_input)
            with self.assertRaises(ValueError) as raised:
                build_measurement_report(manifest, cases_dir)
        self.assertIn("model", str(raised.exception))

    def test_corridor_lat_out_of_range_names_the_field(self):
        model_input = {
            "model": "route_corridor",
            "source_id": "SRC-T01",
            "route": {
                "from_lat": 91.0,
                "from_lon": 0.0,
                "to_lat": 1.0,
                "to_lon": 1.0,
            },
            "corridor_width_km": 10.0,
            "label": {"point_lat": 0.0, "point_lon": 0.5, "tolerance_km": 1.0},
        }
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, model_input)
            with self.assertRaises(ValueError) as raised:
                build_measurement_report(manifest, cases_dir)
        self.assertIn("from_lat", str(raised.exception))
        self.assertIn("model-input.json", str(raised.exception))

    def test_measured_entries_are_self_describing(self):
        report = build_measurement_report(MANIFEST, CASES_DIR)
        by_id = {entry["case_id"]: entry for entry in report["entries"]}
        southern = by_id["1931-southern-cloud"]
        self.assertEqual(southern["model"], "route_corridor")
        self.assertEqual(southern["label_tolerance_km"], 50.0)
        self.assertIn("closest_point", southern)
        iron = by_id["1942-ss-iron-crown"]
        self.assertEqual(iron["model"], "bearing_distance")
        self.assertEqual(iron["label_tolerance_km"], 30.0)
        self.assertEqual(iron["closest_point"], iron["predicted_centre"])

    def test_real_ae1_and_nemesis_are_not_measured(self):
        # Both cases are documented as not measurable at v1: no
        # bearing-distance observation and no route statement that one
        # corridor segment can represent (see each case README). This
        # test locks that finding in, so a future model input must be a
        # deliberate change that updates it.
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entries = {entry["case_id"]: entry for entry in report["entries"]}
        for case_id in ("1914-hmas-ae1", "1904-ss-nemesis"):
            with self.subTest(case_id=case_id):
                entry = entries[case_id]
                self.assertFalse(entry["measured"])
                self.assertEqual(entry["reason"], "no model-input.json")
                self.assertIsNone(entry["covered"])
                self.assertIsNone(entry["miss_km"])
                self.assertIsNone(entry["radius_km"])
                self.assertIsNone(entry["predicted_centre"])
                self.assertNotIn("model", entry)
                self.assertFalse(
                    (CASES_DIR / case_id / "model-input.json").exists()
                )

    def test_missing_model_input_is_not_measured(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, None)
            report = build_measurement_report(manifest, cases_dir)
        entry = report["entries"][0]
        self.assertFalse(entry["measured"])
        self.assertIsNone(entry["covered"])
        self.assertIsNone(entry["miss_km"])
        self.assertIsNone(entry["radius_km"])
        self.assertIsNone(entry["predicted_centre"])
        self.assertEqual(entry["reason"], "no model-input.json")
        self.assertEqual(report["coverage"], {"measured": 0, "covered": 0})

    def test_invalid_model_input_raises_value_error_naming_case(self):
        model_input = self._model_input(
            self._observation(bearing_deg_true="east"),
            {"point_lat": 0.0, "point_lon": 0.0, "tolerance_km": 1.0},
        )
        with tempfile.TemporaryDirectory() as tmp:
            manifest, cases_dir = self._write_fixture(tmp, model_input)
            with self.assertRaises(ValueError) as raised:
                build_measurement_report(manifest, cases_dir)
        self.assertIn("synthetic-case", str(raised.exception))
        self.assertIn("bearing_deg_true", str(raised.exception))

    def test_real_iron_crown_is_measured_with_public_safe_numbers(self):
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entries = {entry["case_id"]: entry for entry in report["entries"]}
        entry = entries["1942-ss-iron-crown"]
        self.assertTrue(entry["measured"])
        self.assertIsInstance(entry["miss_km"], float)
        self.assertIsInstance(entry["radius_km"], float)
        self.assertGreater(entry["miss_km"], 0.0)
        self.assertGreater(entry["radius_km"], 0.0)
        centre = entry["predicted_centre"]
        self.assertEqual(centre["lat"], round(centre["lat"], 2))
        self.assertEqual(centre["lon"], round(centre["lon"], 2))
        # Deterministic v1 inputs: miss 103.54 km is greater than
        # radius 40.69 km plus the 30 km label tolerance (70.69 km).
        self.assertFalse(entry["covered"])
        self.assertGreaterEqual(report["coverage"]["measured"], 1)

    def test_real_centaur_is_measured_with_public_safe_numbers(self):
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entries = {entry["case_id"]: entry for entry in report["entries"]}
        entry = entries["1943-ahs-centaur"]
        self.assertTrue(entry["measured"])
        self.assertEqual(entry["model"], "bearing_distance")
        self.assertTrue(entry["covered"])
        self.assertEqual(entry["label_tolerance_km"], 50.0)
        self.assertIsInstance(entry["miss_km"], float)
        self.assertIsInstance(entry["radius_km"], float)
        self.assertGreater(entry["miss_km"], 0.0)
        self.assertGreater(entry["radius_km"], 0.0)
        centre = entry["predicted_centre"]
        self.assertEqual(centre["lat"], round(centre["lat"], 2))
        self.assertEqual(centre["lon"], round(centre["lon"], 2))
        # Deterministic v1 inputs (reciprocal bearing applied from
        # Point Lookout): miss 58.62 km exceeds both the radius
        # (19.73 km) and the 50 km tolerance alone, but is inside
        # radius plus tolerance (69.73 km).
        self.assertEqual(entry["miss_km"], 58.62)
        self.assertEqual(entry["radius_km"], 19.73)
        self.assertEqual(centre, {"lat": -27.28, "lon": 153.96})


class CliTests(unittest.TestCase):
    def test_main_prints_report_json_and_exits_0(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(
                ["--manifest", str(MANIFEST), "--cases-dir", str(CASES_DIR)]
            )
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["summary"]["cases"], 7)
        self.assertEqual(parsed["summary"]["frozen"], 0)

    def test_main_measure_prints_measurement_report(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(
                [
                    "--measure",
                    "--manifest",
                    str(MANIFEST),
                    "--cases-dir",
                    str(CASES_DIR),
                ]
            )
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertIn("entries", parsed)
        self.assertIn("coverage", parsed)
        self.assertNotIn("summary", parsed)

    def test_main_measure_missing_manifest_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(
                    [
                        "--measure",
                        "--manifest",
                        str(Path(tmp) / "missing.json"),
                        "--cases-dir",
                        str(CASES_DIR),
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("missing.json", err.getvalue())

    def test_main_missing_manifest_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(
                    [
                        "--manifest",
                        str(Path(tmp) / "missing.json"),
                        "--cases-dir",
                        str(CASES_DIR),
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("missing.json", err.getvalue())

    def test_main_missing_entry_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(
                json.dumps({"version": 1, "cases": [{"case_id": "gone"}]}),
                encoding="utf-8",
            )
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(
                    ["--manifest", str(manifest), "--cases-dir", str(CASES_DIR)]
                )
        self.assertEqual(code, 2)
        self.assertIn("gone", err.getvalue())


# --- Paired Sydney II / Kormoran measurement verdicts (P3, tranche 18) ---
# Kept as a separate class at the end of the file so a parallel lane that
# edits this file can be merged without touching these assertions.


class PairedSydneyKormoranMeasurementTests(unittest.TestCase):
    """The paired 1941 cases are honestly not measurable at v1.

    Each case README records why: Sydney II has no pre-cutoff
    observation of its resting place, and neither case has a label
    point (the held-out label is coast-scale). No model-input.json is
    written, so the report must say measured=false instead of carrying
    a forced number.
    """

    CASE_IDS = ("1941-hmas-sydney-ii", "1941-hsk-kormoran")

    @classmethod
    def setUpClass(cls):
        report = build_measurement_report(MANIFEST, CASES_DIR)
        cls.entries = {entry["case_id"]: entry for entry in report["entries"]}

    def _assert_not_measured(self, case_id: str) -> None:
        entry = self.entries[case_id]
        self.assertFalse(entry["measured"])
        self.assertIsNone(entry["covered"])
        self.assertIsNone(entry["miss_km"])
        self.assertIsNone(entry["radius_km"])
        self.assertIsNone(entry["predicted_centre"])
        self.assertEqual(entry["reason"], "no model-input.json")
        self.assertFalse((CASES_DIR / case_id / "model-input.json").exists())

    def test_sydney_ii_is_not_measured_at_v1(self):
        self._assert_not_measured("1941-hmas-sydney-ii")

    def test_kormoran_is_not_measured_at_v1(self):
        self._assert_not_measured("1941-hsk-kormoran")

    def test_both_readmes_record_the_verdict(self):
        for case_id in self.CASE_IDS:
            with self.subTest(case_id=case_id):
                readme = (CASES_DIR / case_id / "README.md").read_text(
                    encoding="utf-8"
                )
                self.assertIn("not measurable at v1", readme)


if __name__ == "__main__":
    unittest.main()
