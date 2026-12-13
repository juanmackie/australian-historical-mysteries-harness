"""Tests for the quote-verifier provenance check (positive + negative controls)."""

import csv
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.quote_verifier import (  # noqa: E402
    normalize_text,
    quote_matches,
    verify_case_quotes,
    verify_quote,
)
from src.source_table import SOURCE_FIELDS, sha256_file  # noqa: E402

CASE_000 = ROOT / "cases" / "000-synthetic-test-case"
EXCERPT_TEXT = "The quick brown fox\njumps over the lazy dog.\n"
GOOD_QUOTE = "quick brown fox jumps over"


def base_row(**overrides):
    row = {name: "" for name in SOURCE_FIELDS}
    row.update(
        {
            "source_id": "SRC-1",
            "case_id": "999-test-case",
            "date": "1911-06-15",
            "place": "Cape Fictitious (fictional)",
            "observer_or_publication": "SYNTHETIC observer",
            "verbatim_quote": GOOD_QUOTE,
            "locator": "SYNTHETIC box 1, page 2",
            "url_or_reference": "evidence/note.txt",
            "accessed_date": "2026-12-12",
            "reliability_notes": "SYNTHETIC; invented for a verifier test.",
            "rights_or_access_notes": "SYNTHETIC; no real rights apply.",
        }
    )
    row.update(overrides)
    return row


class NormalizeTextTests(unittest.TestCase):
    def test_collapses_all_whitespace_and_line_endings(self):
        self.assertEqual(normalize_text("  A\r\nB\t C\n\nD  "), "A B C D")

    def test_nfkc_folds_compatibility_characters(self):
        # Full-width letters and a no-break space fold under NFKC.
        self.assertEqual(normalize_text("ＡＢ\u00a0C"), "AB C")

    def test_empty_and_none_normalize_to_empty(self):
        self.assertEqual(normalize_text(""), "")
        self.assertEqual(normalize_text(None), "")


class QuoteMatchesTests(unittest.TestCase):
    def test_substring_matches(self):
        self.assertTrue(quote_matches(GOOD_QUOTE, EXCERPT_TEXT))

    def test_fabricated_quote_does_not_match(self):
        self.assertFalse(
            quote_matches("the purple elephant danced at dawn", EXCERPT_TEXT)
        )

    def test_whitespace_and_newline_variant_still_matches(self):
        self.assertTrue(
            quote_matches("quick   brown\nfox\tjumps over", EXCERPT_TEXT)
        )
        self.assertTrue(
            quote_matches(GOOD_QUOTE, "The quick   brown\r\nfox jumps over.")
        )

    def test_empty_quote_never_matches(self):
        self.assertFalse(quote_matches("", EXCERPT_TEXT))
        self.assertFalse(quote_matches("   \n\t ", EXCERPT_TEXT))

    def test_case_difference_fails(self):
        # Normalisation does not fold case: a case-different quote fails.
        self.assertFalse(quote_matches("the quick brown fox", EXCERPT_TEXT))

    def test_punctuation_difference_fails(self):
        self.assertFalse(quote_matches("jumps over the lazy dog!", EXCERPT_TEXT))


class VerifyQuoteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.excerpt = Path(self.tmp.name) / "note.txt"
        self.excerpt.write_text(EXCERPT_TEXT, encoding="utf-8")
        self.digest = sha256_file(self.excerpt)

    def test_good_quote_with_correct_hash_passes(self):
        check = verify_quote(
            GOOD_QUOTE, self.excerpt, expected_sha256=self.digest, source_id="SRC-1"
        )
        self.assertTrue(check.ok, check.errors)
        self.assertEqual(check.errors, [])
        self.assertEqual(check.source_id, "SRC-1")
        self.assertEqual(check.excerpt_path, str(self.excerpt))

    def test_fabricated_quote_fails(self):
        check = verify_quote("an invented sentence about elephants", self.excerpt)
        self.assertFalse(check.ok)
        self.assertTrue(
            any("quote not found in excerpt" in e for e in check.errors),
            check.errors,
        )

    def test_tampered_hash_fails_even_when_quote_matches(self):
        check = verify_quote(
            GOOD_QUOTE, self.excerpt, expected_sha256="0" * 64
        )
        self.assertFalse(check.ok)
        self.assertTrue(
            any("hash mismatch" in e for e in check.errors), check.errors
        )
        self.assertFalse(
            any("quote not found" in e for e in check.errors), check.errors
        )

    def test_missing_excerpt_fails(self):
        check = verify_quote(GOOD_QUOTE, Path(self.tmp.name) / "absent.txt")
        self.assertFalse(check.ok)
        self.assertTrue(
            any("excerpt not found" in e for e in check.errors), check.errors
        )

    def test_empty_quote_fails(self):
        for quote in ("", "   \n\t "):
            with self.subTest(quote=repr(quote)):
                check = verify_quote(quote, self.excerpt)
                self.assertFalse(check.ok)
                self.assertTrue(
                    any("empty quote" in e for e in check.errors), check.errors
                )

    def test_non_utf8_excerpt_fails(self):
        self.excerpt.write_bytes(b"\xff\xfe quick brown fox jumps over")
        check = verify_quote(GOOD_QUOTE, self.excerpt)
        self.assertFalse(check.ok)
        self.assertTrue(
            any("not valid utf-8" in e for e in check.errors), check.errors
        )


class VerifyCaseQuotesTests(unittest.TestCase):
    def test_real_case_000_passes(self):
        report = verify_case_quotes(CASE_000)
        self.assertGreaterEqual(report.rows_checked, 3)
        self.assertTrue(report.ok, report.failures)
        self.assertEqual(report.failures, [])
        self.assertEqual(len(report.checks), report.rows_checked)
        self.assertTrue(all(check.ok for check in report.checks))

    def make_case(self, tmp, rows, excerpt_text=EXCERPT_TEXT):
        case = Path(tmp) / "999-test-case"
        (case / "evidence").mkdir(parents=True, exist_ok=True)
        excerpt = case / "evidence" / "note.txt"
        # The excerpt contract is LF on every platform: the recorded hash is taken
        # over these bytes, so a text-mode write must not translate newlines.
        excerpt.write_text(excerpt_text, encoding="utf-8", newline="\n")
        with (case / "sources.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=SOURCE_FIELDS)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        return case, excerpt

    def test_synthetic_case_passes_then_corruption_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            digest = hashlib.sha256(EXCERPT_TEXT.encode("utf-8")).hexdigest()
            case, excerpt = self.make_case(
                tmp, [base_row(file_hash_sha256=digest)]
            )
            report = verify_case_quotes(case)
            self.assertTrue(report.ok, report.failures)
            self.assertEqual(report.rows_checked, 1)

            excerpt.write_text("Completely different text.\n", encoding="utf-8")
            corrupted = verify_case_quotes(case)
            self.assertFalse(corrupted.ok)
            self.assertEqual(len(corrupted.failures), 1)
            errors = corrupted.failures[0].errors
            self.assertTrue(any("hash mismatch" in e for e in errors), errors)
            self.assertTrue(
                any("quote not found in excerpt" in e for e in errors), errors
            )

    def test_remote_reference_is_unverifiable_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            case, _excerpt = self.make_case(
                tmp,
                [
                    base_row(
                        url_or_reference="https://example.invalid/record",
                        file_hash_sha256="0" * 64,
                    )
                ],
            )
            report = verify_case_quotes(case)
            self.assertFalse(report.ok)
            self.assertEqual(report.rows_checked, 1)
            self.assertTrue(
                any(
                    "unverifiable: no local excerpt" in e
                    for e in report.failures[0].errors
                ),
                report.failures[0].errors,
            )

    def test_header_only_sources_is_vacuous_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            case, _excerpt = self.make_case(tmp, [])
            report = verify_case_quotes(case)
            self.assertEqual(report.rows_checked, 0)
            self.assertTrue(report.ok)

    def test_missing_hash_fails_even_when_quote_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            case, _excerpt = self.make_case(
                tmp, [base_row(file_hash_sha256="")]
            )
            report = verify_case_quotes(case)
            self.assertFalse(report.ok)
            self.assertTrue(
                any(
                    "missing file_hash_sha256" in e
                    for e in report.failures[0].errors
                ),
                report.failures[0].errors,
            )

    def test_raw_backed_row_is_unverifiable(self):
        # raw/ is leads-only (gitignored): even with the quote present
        # and the hash correct, a raw/ file cannot back a row — only a
        # hashed excerpt under evidence/ can.
        with tempfile.TemporaryDirectory() as tmp:
            digest = hashlib.sha256(EXCERPT_TEXT.encode("utf-8")).hexdigest()
            case, _excerpt = self.make_case(
                tmp,
                [
                    base_row(
                        url_or_reference="raw/lead.html",
                        file_hash_sha256=digest,
                    )
                ],
            )
            raw = case / "raw"
            raw.mkdir()
            (raw / "lead.html").write_text(EXCERPT_TEXT, encoding="utf-8")
            report = verify_case_quotes(case)
            self.assertFalse(report.ok)
            self.assertTrue(
                any(
                    "unverifiable: no local excerpt" in e
                    for e in report.failures[0].errors
                ),
                report.failures[0].errors,
            )

    def test_excerpt_escaping_case_dir_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside.txt"
            outside.write_text(EXCERPT_TEXT, encoding="utf-8")
            digest = sha256_file(outside)
            for reference in ("../outside.txt", str(outside)):
                with self.subTest(reference=reference):
                    case, _excerpt = self.make_case(
                        tmp,
                        [
                            base_row(
                                url_or_reference=reference,
                                file_hash_sha256=digest,
                            )
                        ],
                    )
                    report = verify_case_quotes(case)
                    self.assertFalse(report.ok, reference)
                    self.assertTrue(
                        any(
                            "unverifiable: no local excerpt" in e
                            for e in report.failures[0].errors
                        ),
                        report.failures[0].errors,
                    )

    def test_non_utf8_sources_csv_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            case, _excerpt = self.make_case(tmp, [base_row()])
            (case / "sources.csv").write_bytes(b"\xff\xfe not utf-8")
            report = verify_case_quotes(case)
            self.assertFalse(report.ok)
            self.assertEqual(report.rows_checked, 0)
            self.assertTrue(
                any(
                    "not valid utf-8" in e
                    for check in report.failures
                    for e in check.errors
                ),
                report.failures,
            )

    def test_missing_sources_csv_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = verify_case_quotes(Path(tmp) / "no-such-case")
            self.assertFalse(report.ok)
            self.assertEqual(report.rows_checked, 0)
            self.assertTrue(
                any("missing sources.csv" in e for e in report.failures[0].errors)
            )


if __name__ == "__main__":
    unittest.main()
