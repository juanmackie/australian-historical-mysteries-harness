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

from src.benchmark import build_report, main  # noqa: E402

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
        self.assertEqual(self.manifest["version"], 1)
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

    def test_measurement_is_explicitly_not_yet_possible(self):
        self.assertEqual(
            self.report["measurement"], "not_yet_measurable_no_model_outputs"
        )
        self.assertIn("no model outputs", self.report["measurement_detail"])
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


if __name__ == "__main__":
    unittest.main()
