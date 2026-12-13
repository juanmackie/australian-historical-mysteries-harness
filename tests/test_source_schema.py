"""Tests for sources.csv validation and claim-to-source links."""

import csv
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.source_table import (  # noqa: E402
    SOURCE_FIELDS,
    extract_citations,
    validate_case,
    validate_sources,
)


def base_row(**overrides):
    row = {
        "source_id": "SRC-1",
        "case_id": "999-test-case",
        "date": "1911-06-14",
        "place": "Cape Fictitious (fictional)",
        "observer_or_publication": "SYNTHETIC observer",
        "verbatim_quote": "SYNTHETIC quoted evidence.",
        "locator": "SYNTHETIC box 1, page 2",
        "archive_or_library": "SYNTHETIC archive",
        "url_or_reference": "evidence/note.txt",
        "accessed_date": "2026-12-12",
        "file_hash_sha256": "",
        "reliability_notes": "SYNTHETIC; invented for a schema test.",
        "rights_or_access_notes": "SYNTHETIC; no real rights apply.",
    }
    row.update(overrides)
    return row


class SourceSchemaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.case = Path(self.tmp.name) / "999-test-case"
        self.case.mkdir()
        (self.case / "evidence").mkdir()
        (self.case / "evidence/note.txt").write_text("SYNTHETIC evidence file.\n")
        self.digest = hashlib.sha256((self.case / "evidence/note.txt").read_bytes()).hexdigest()
        self.claim = "A claim citing [S:SRC-1]."
        (self.case / "claim.md").write_text(self.claim)

    def tearDown(self):
        self.tmp.cleanup()

    def write_sources(self, rows):
        with (self.case / "sources.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=SOURCE_FIELDS)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)

    def test_valid_case_passes(self):
        self.write_sources([base_row(file_hash_sha256=self.digest)])
        report = validate_case(self.case)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.errors, [])

    def test_unknown_citation_fails(self):
        self.write_sources([base_row(source_id="SRC-2")])
        report = validate_case(self.case)
        self.assertFalse(report.ok)
        self.assertTrue(any("SRC-1" in error for error in report.errors))

    def test_missing_required_field_fails(self):
        self.write_sources([base_row(locator="")])
        report = validate_case(self.case)
        self.assertFalse(report.ok)
        self.assertTrue(any("locator" in error for error in report.errors))

    def test_bad_date_fails(self):
        self.write_sources([base_row(date="14 June 1911")])
        report = validate_case(self.case)
        self.assertFalse(report.ok)
        self.assertTrue(any("date" in error for error in report.errors))

    def test_key_evidence_needs_a_quote(self):
        self.write_sources([base_row(verbatim_quote="")])
        report = validate_case(self.case)
        self.assertFalse(report.ok)
        self.assertTrue(any("verbatim quote" in error for error in report.errors))

    def test_hash_mismatch_fails(self):
        self.write_sources([base_row(file_hash_sha256="0" * 64)])
        report = validate_case(self.case)
        self.assertFalse(report.ok)
        self.assertTrue(any("SHA-256 mismatch" in error for error in report.errors))

    def test_duplicate_source_id_fails(self):
        self.write_sources([base_row(), base_row()])
        report = validate_case(self.case)
        self.assertFalse(report.ok)
        self.assertTrue(any("duplicate" in error for error in report.errors))

    def test_bad_accessed_date_fails(self):
        self.write_sources([base_row(accessed_date="12/12/2026")])
        report = validate_case(self.case)
        self.assertFalse(report.ok)
        self.assertTrue(any("accessed_date" in error for error in report.errors))

    def test_citation_extraction(self):
        self.assertEqual(extract_citations("See [S:A-1] and [S:B.2]."), {"A-1", "B.2"})


class DirectValidationTests(unittest.TestCase):
    def test_remote_hash_is_a_warning_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=SOURCE_FIELDS)
                writer.writeheader()
                writer.writerow(
                    base_row(
                        url_or_reference="https://example.invalid/record",
                        file_hash_sha256="0" * 64,
                    )
                )
            report = validate_sources(path, case_dir=tmp)
            self.assertTrue(report.ok, report.errors)
            self.assertTrue(any("not a local file" in warning for warning in report.warnings))


class CaseCsvShapeTests(unittest.TestCase):
    """Every case CSV row must fill exactly its declared columns.

    A row with one extra value is silently read by csv.DictReader under a
    ``None`` key, which shifts every later field (a proponent name can land
    in ``source_ids``). Nothing downstream fails, so the shape is checked
    here for every tracked case.
    """

    CASES = ROOT / "cases"

    def _check(self, path, fieldnames):
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(tuple(reader.fieldnames or ()), tuple(fieldnames), path)
            for line, row in enumerate(reader, start=2):
                with self.subTest(path=path, line=line):
                    self.assertNotIn(None, row, f"{path}:{line} has extra values")

    def test_every_case_candidates_csv_has_the_declared_columns(self):
        from src.connectors.shipwreck_register_import import CANDIDATE_FIELDS

        for path in sorted(self.CASES.glob("*/candidates.csv")):
            self._check(path, CANDIDATE_FIELDS)

    def test_every_case_sources_csv_has_the_declared_columns(self):
        for path in sorted(self.CASES.glob("*/sources.csv")):
            self._check(path, SOURCE_FIELDS)


if __name__ == "__main__":
    unittest.main()
