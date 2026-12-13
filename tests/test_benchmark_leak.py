"""Tests for the benchmark leak check, freeze state and review packet.

A retrodiction label is only evidence if it was written before the
discovery it claims to predict. These tests pin that rule, including the
deliberate case where a post-cutoff row is planted into an otherwise clean
case and the check must catch it.
"""

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.benchmark import (  # noqa: E402
    FREEZE_BLOCKED,
    build_measurement_report,
    circularity_check,
    FREEZE_READY,
    FREEZE_SIGNED,
    LEAK_FAIL,
    LEAK_PASS,
    LEAK_UNKNOWN,
    build_report,
    build_review,
    exceeds_cutoff,
    freeze_assessment,
    leak_check,
    label_provenance,
    render_review,
)

BENCHMARK = ROOT / "benchmark"
MANIFEST = BENCHMARK / "manifest.json"
CASES_DIR = BENCHMARK / "cases"
PACKET = BENCHMARK / "freeze-review.md"

FIELDS = [
    "source_id",
    "case_id",
    "date",
    "place",
    "observer_or_publication",
    "verbatim_quote",
    "locator",
    "archive_or_library",
    "url_or_reference",
    "accessed_date",
    "file_hash_sha256",
    "reliability_notes",
    "rights_or_access_notes",
]


def write_case(base: Path, case_id: str, rows: list[dict]) -> Path:
    case_dir = base / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    with (case_dir / "sources.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})
    return case_dir


def row(source_id: str, date: str, notes: str = "") -> dict:
    return {
        "source_id": source_id,
        "case_id": "x",
        "date": date,
        "locator": "p 1",
        "url_or_reference": f"evidence/{source_id}.txt",
        "accessed_date": "2026-12-13",
        "reliability_notes": notes,
    }


class ExceedsCutoffTests(unittest.TestCase):
    def test_year_month_day_precision(self):
        self.assertFalse(exceeds_cutoff("1999", "2000"))
        self.assertFalse(exceeds_cutoff("2000", "2000"))
        self.assertTrue(exceeds_cutoff("2001", "2000"))
        self.assertFalse(exceeds_cutoff("2022-05", "2022-05"))
        self.assertTrue(exceeds_cutoff("2022-06", "2022-05"))
        self.assertFalse(exceeds_cutoff("2019-04-23", "2019-04-23"))
        self.assertTrue(exceeds_cutoff("2019-04-24", "2019-04-23"))

    def test_a_month_cutoff_accepts_any_day_in_that_month(self):
        self.assertFalse(exceeds_cutoff("2022-05-31", "2022-05"))
        self.assertFalse(exceeds_cutoff("1958-10-29", "1958-10"))

    def test_unparseable_row_date_is_after_the_cutoff(self):
        for value in ("", "unknown", "c. 1904", "1904-13-01"):
            self.assertTrue(exceeds_cutoff(value, "2000"), value)

    def test_unparseable_cutoff_treats_the_row_as_after(self):
        self.assertTrue(exceeds_cutoff("1904", "not-a-date"))


class LeakCheckTests(unittest.TestCase):
    def test_planted_post_cutoff_row_fails_the_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = write_case(
                Path(tmp),
                "case-a",
                [row("SRC-1", "1904-07-08"), row("SRC-2", "2024")],
            )
            report = leak_check(case_dir, "2019-04-23")
        self.assertEqual(report["verdict"], LEAK_FAIL)
        self.assertEqual(report["scored_rows"], 1)
        self.assertEqual(
            report["excluded_rows"], [{"source_id": "SRC-2", "reason": "post_cutoff_or_undated"}]
        )
        self.assertIn("SRC-2", " ".join(report["reasons"]))

    def test_provisional_row_is_excluded_without_failing_the_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = write_case(
                Path(tmp),
                "case-a",
                [row("SRC-1", "1988-06"), row("SRC-2", "1904", "PROVISIONAL: modern page")],
            )
            report = leak_check(case_dir, "2009-12-20")
        self.assertEqual(report["verdict"], LEAK_PASS)
        self.assertEqual(report["scored_rows"], 1)
        self.assertEqual(report["excluded_rows"][0]["reason"], "provisional")

    def test_all_provisional_rows_leave_nothing_to_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = write_case(
                Path(tmp),
                "case-a",
                [row("SRC-1", "1904", "MODERN SUMMARY (PROVISIONAL): page")],
            )
            report = leak_check(case_dir, "2022-05")
        self.assertEqual(report["verdict"], LEAK_FAIL)
        self.assertEqual(report["scored_rows"], 0)
        self.assertIn("no pre-cutoff row can be scored", " ".join(report["reasons"]))

    def test_missing_cutoff_is_unknown_not_a_guess(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = write_case(Path(tmp), "case-a", [row("SRC-1", "1904")])
            report = leak_check(case_dir, None)
        self.assertEqual(report["verdict"], LEAK_UNKNOWN)
        self.assertIn("no cutoff_date", " ".join(report["reasons"]))

    def test_missing_sources_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "case-a"
            case_dir.mkdir()
            report = leak_check(case_dir, "2000")
        self.assertEqual(report["verdict"], LEAK_FAIL)

    def test_undated_row_fails_because_it_cannot_be_ordered(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = write_case(Path(tmp), "case-a", [row("SRC-1", "unknown")])
            report = leak_check(case_dir, "2000")
        self.assertEqual(report["verdict"], LEAK_FAIL)


class LabelProvenanceTests(unittest.TestCase):
    def test_clean_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = write_case(Path(tmp), "case-a", [row("SRC-1", "1942-06-04")])
            report = label_provenance(case_dir, ["SRC-1"], "2019-04-23")
        self.assertTrue(report["clean"])
        self.assertEqual(report["rows"], [{"source_id": "SRC-1", "status": "ok"}])

    def test_provisional_late_and_missing_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = write_case(
                Path(tmp),
                "case-a",
                [row("SRC-P", "1904", "PROVISIONAL: page"), row("SRC-L", "2024")],
            )
            report = label_provenance(
                case_dir, ["SRC-P", "SRC-L", "SRC-GONE"], "2019-04-23"
            )
        statuses = {item["source_id"]: item["status"] for item in report["rows"]}
        self.assertEqual(
            statuses,
            {"SRC-P": "provisional", "SRC-L": "post_cutoff", "SRC-GONE": "missing_row"},
        )
        self.assertFalse(report["clean"])
        self.assertEqual(report["usable"], 0)

    def test_no_source_rows_is_not_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = write_case(Path(tmp), "case-a", [])
            report = label_provenance(case_dir, [], "2019-04-23")
        self.assertFalse(report["clean"])


class RealBenchmarkStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = build_report(MANIFEST, CASES_DIR)
        cls.entries = {entry["case_id"]: entry for entry in cls.report["entries"]}

    def test_freeze_states_are_computed_not_asserted(self):
        summary = self.report["summary"]
        self.assertEqual(summary["frozen"], 0)
        self.assertEqual(summary["freeze_ready_pending_signoff"], 1)
        self.assertEqual(summary["not_freezable"], 6)
        self.assertEqual(
            summary["freeze_ready_pending_signoff"]
            + summary["not_freezable"]
            + summary["frozen"],
            summary["cases"],
        )

    def test_iron_crown_is_the_only_case_ready_for_signature(self):
        entry = self.entries["1942-ss-iron-crown"]
        self.assertEqual(entry["freeze"]["state"], FREEZE_READY)
        self.assertEqual(entry["freeze"]["blockers"], [])
        self.assertTrue(entry["leak"]["verdict"] == LEAK_PASS)
        self.assertEqual(entry["leak"]["scored_rows"], 5)

    def test_southern_cloud_and_nemesis_have_nothing_to_score(self):
        for case_id in ("1931-southern-cloud", "1904-ss-nemesis"):
            with self.subTest(case_id=case_id):
                entry = self.entries[case_id]
                self.assertEqual(entry["freeze"]["state"], FREEZE_BLOCKED)
                self.assertEqual(entry["leak"]["scored_rows"], 0)
                self.assertEqual(entry["leak"]["verdict"], LEAK_FAIL)

    def test_centaur_label_and_observation_rows_are_provisional(self):
        entry = self.entries["1943-ahs-centaur"]
        self.assertEqual(entry["freeze"]["state"], FREEZE_BLOCKED)
        self.assertIn(
            "SRC-CT07=provisional",
            " ".join(entry["freeze"]["blockers"]),
        )

    def test_ae1_has_no_label_source_row(self):
        entry = self.entries["1914-hmas-ae1"]
        self.assertEqual(entry["freeze"]["state"], FREEZE_BLOCKED)
        self.assertEqual(entry["label"]["provenance"]["source_ids"], [])
        self.assertIn("source_ids", " ".join(entry["freeze"]["blockers"]))

    def test_no_entry_is_signed_by_the_harness(self):
        for entry in self.report["entries"]:
            self.assertFalse(entry["freeze"]["signed"], entry["case_id"])


class CircularityTests(unittest.TestCase):
    def test_distinct_rows_are_independent(self):
        report = circularity_check(["SRC-LABEL"], ["SRC-OBS"])
        self.assertTrue(report["independent"])
        self.assertEqual(report["overlap"], [])

    def test_a_shared_row_is_circular(self):
        report = circularity_check(["SRC-A", "SRC-B"], ["SRC-B"])
        self.assertFalse(report["independent"])
        self.assertEqual(report["overlap"], ["SRC-B"])

    def test_southern_cloud_is_flagged_circular(self):
        # Its label locality and its route evidence are the same row.
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entry = {item["case_id"]: item for item in report["entries"]}[
            "1931-southern-cloud"
        ]
        self.assertFalse(entry["leak"]["circularity"]["independent"])
        self.assertFalse(entry["leak_clean"])

    def test_iron_crown_is_independent_and_consistency_based(self):
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entry = {item["case_id"]: item for item in report["entries"]}[
            "1942-ss-iron-crown"
        ]
        self.assertTrue(entry["leak"]["circularity"]["independent"])
        self.assertEqual(entry["label_basis"], "consistency")
        self.assertEqual(report["validated"]["measured"], 1)
        self.assertEqual(report["validated"]["consistency_only"], 1)
        self.assertEqual(report["validated"]["covered"], 0)


class FreezeAssessmentTests(unittest.TestCase):
    def _clean(self):
        return {
            "source_ids": ["SRC-1"],
            "rows": [{"source_id": "SRC-1", "status": "ok"}],
            "usable": 1,
            "clean": True,
        }

    def _label(self):
        return {"clean": True, "problems": [], "provenance": self._clean()}

    def _leak(self):
        return {"verdict": LEAK_PASS, "reasons": [], "scored_rows": 3}

    def test_human_signoff_is_the_only_way_to_frozen(self):
        entry = {
            "freeze_status": "frozen",
            "signoff": {"frozen_by": "A reviewer", "frozen_at": "2026-12-13"},
        }
        report = freeze_assessment(entry, self._leak(), self._label(), True)
        self.assertEqual(report["state"], FREEZE_SIGNED)
        self.assertTrue(report["signed"])

    def test_status_alone_does_not_freeze_a_case(self):
        entry = {"freeze_status": "frozen", "signoff": {}}
        report = freeze_assessment(entry, self._leak(), self._label(), True)
        self.assertEqual(report["state"], FREEZE_READY)
        self.assertFalse(report["signed"])

    def test_a_blocker_prevents_a_freeze_even_when_signed(self):
        entry = {
            "freeze_status": "frozen",
            "signoff": {"frozen_by": "A reviewer", "frozen_at": "2026-12-13"},
        }
        leak = {"verdict": LEAK_FAIL, "reasons": ["planted row"], "scored_rows": 0}
        report = freeze_assessment(entry, leak, self._label(), True)
        self.assertNotEqual(report["state"], FREEZE_SIGNED)
        self.assertIn("planted row", " ".join(report["blockers"]))


class PrivateLabelTests(unittest.TestCase):
    """A held-out precise label turns a consistency check into accuracy."""

    def setUp(self):
        import os

        self.os = os
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.private = self.dir / "benchmark-labels.json"
        self._previous = os.environ.get("MH_PRIVATE_DIR")
        os.environ["MH_PRIVATE_DIR"] = str(self.dir)

    def tearDown(self):
        if self._previous is None:
            self.os.environ.pop("MH_PRIVATE_DIR", None)
        else:
            self.os.environ["MH_PRIVATE_DIR"] = self._previous
        self.tmp.cleanup()

    def _write(self, payload) -> None:
        self.private.write_text(
            payload if isinstance(payload, str) else json.dumps(payload),
            encoding="utf-8",
        )

    def test_absent_file_keeps_the_public_consistency_label(self):
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entry = {e["case_id"]: e for e in report["entries"]}["1942-ss-iron-crown"]
        self.assertEqual(entry["label_basis"], "consistency")
        self.assertEqual(entry["label_source"], "public_model_input")

    def test_private_point_replaces_the_label_and_changes_the_score(self):
        self._write(
            {
                "version": 1,
                "cases": {
                    "1942-ss-iron-crown": {
                        "point_lat": -38.2412,
                        "point_lon": 149.5123,
                        "tolerance_km": 5.0,
                        "provenance": "test fixture only",
                    }
                },
            }
        )
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entry = {e["case_id"]: e for e in report["entries"]}["1942-ss-iron-crown"]
        self.assertEqual(entry["label_basis"], "independent_position")
        self.assertEqual(entry["label_source"], "private_heldout")
        self.assertNotEqual(entry["miss_km"], 103.54)
        self.assertEqual(report["validated"]["independent_labels"], 1)
        self.assertEqual(report["validated"]["consistency_only"], 0)

    def test_precise_point_never_appears_in_the_report(self):
        self._write(
            {
                "cases": {
                    "1942-ss-iron-crown": {
                        "point_lat": -38.2412,
                        "point_lon": 149.5123,
                    }
                }
            }
        )
        report = build_measurement_report(MANIFEST, CASES_DIR)
        payload = json.dumps(report)
        self.assertNotIn("149.5123", payload)
        self.assertNotIn("-38.2412", payload)

    def test_malformed_file_raises_naming_the_path(self):
        self._write("{not json")
        with self.assertRaises(ValueError) as raised:
            build_measurement_report(MANIFEST, CASES_DIR)
        self.assertIn("benchmark-labels.json", str(raised.exception))

    def test_out_of_range_point_raises(self):
        self._write({"cases": {"1942-ss-iron-crown": {"point_lat": 91, "point_lon": 0}}})
        with self.assertRaises(ValueError) as raised:
            build_measurement_report(MANIFEST, CASES_DIR)
        self.assertIn("point_lat", str(raised.exception))

    def test_a_case_without_a_private_label_stays_public(self):
        self._write({"cases": {"some-other-case": {"point_lat": 0, "point_lon": 0}}})
        report = build_measurement_report(MANIFEST, CASES_DIR)
        entry = {e["case_id"]: e for e in report["entries"]}["1942-ss-iron-crown"]
        self.assertEqual(entry["label_source"], "public_model_input")


class ReviewPacketTests(unittest.TestCase):
    def test_packet_names_every_case_and_its_state(self):
        packet = render_review(build_review(MANIFEST, CASES_DIR))
        for case_id in (
            "1942-ss-iron-crown",
            "1931-southern-cloud",
            "1914-hmas-ae1",
            "1943-ahs-centaur",
            "1941-hmas-sydney-ii",
            "1941-hsk-kormoran",
            "1904-ss-nemesis",
        ):
            self.assertIn(f"## {case_id}", packet)
        self.assertIn("freeze_ready_pending_signoff", packet)
        self.assertIn("not_freezable", packet)

    def test_committed_packet_matches_the_generator(self):
        self.assertTrue(PACKET.is_file(), "benchmark/freeze-review.md is missing")
        self.assertEqual(
            PACKET.read_text(encoding="utf-8"),
            render_review(build_review(MANIFEST, CASES_DIR)),
        )

    def test_packet_carries_the_human_checks(self):
        report = build_review(MANIFEST, CASES_DIR)
        self.assertGreater(report["summary"]["human_check_rows"], 30)
        # The rows whose own notes name a before-freeze check are the
        # retrieval tasks, so the packet must list them by id.
        self.assertEqual(report["summary"]["freeze_check_rows"], 35)
        for entry in report["entries"]:
            self.assertTrue(entry["human_checks"], entry["case_id"])

    def test_measurement_status_is_derived_from_the_leak_check(self):
        report = build_review(MANIFEST, CASES_DIR)
        entries = {entry["case_id"]: entry for entry in report["entries"]}
        self.assertEqual(
            entries["1942-ss-iron-crown"]["measurement"]["status"], "measured"
        )
        self.assertEqual(
            entries["1943-ahs-centaur"]["measurement"]["status"], "measured_leaked"
        )
        self.assertEqual(
            entries["1914-hmas-ae1"]["measurement"]["status"], "not_measurable"
        )


if __name__ == "__main__":
    unittest.main()
