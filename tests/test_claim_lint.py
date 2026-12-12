"""Tests for the claim-language lint (positive and negative controls)."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.claim_lint import Finding, main, scan_case, scan_file, scan_text  # noqa: E402


class FlagPatternTests(unittest.TestCase):
    def assert_flagged(self, text, label, line_number=2):
        padded = "A neutral first line.\n" + text + "\n"
        findings = scan_text(padded, source_name="claim.md")
        matches = [f for f in findings if f.pattern == label]
        self.assertTrue(matches, f"expected {label!r} in {findings!r} for {text!r}")
        self.assertEqual(matches[0].line_number, line_number)
        self.assertEqual(matches[0].source_name, "claim.md")
        self.assertEqual(matches[0].path, "claim.md")
        self.assertEqual(matches[0].label, label)

    def test_identified_the_object(self):
        self.assert_flagged("The team identified the wreck in 2020.", "identified-the-object")

    def test_object_passive_discovery(self):
        self.assert_flagged(
            "The wreck was identified in 2020.", "object-passive-discovery"
        )
        self.assert_flagged(
            "The aircraft has been located.", "object-passive-discovery"
        )
        self.assert_flagged("The vessel is found offshore.", "object-passive-discovery")

    def test_located_the_object(self):
        self.assert_flagged("They located the vessel that spring.", "located-the-object")

    def test_found_the_object(self):
        self.assert_flagged("Divers found the site last year.", "found-the-object")

    def test_discovered_the_object(self):
        self.assert_flagged("They discovered the wreck in 2020.", "discovered-the-object")
        self.assert_flagged(
            "The wreck has been discovered.", "object-passive-discovery"
        )

    def test_passive_has_now_been_found(self):
        self.assert_flagged(
            "The site has now been found.", "object-passive-discovery"
        )

    def test_unrelated_leading_no_does_not_suppress(self):
        # A confident claim stays flagged; only direct negation suppresses.
        self.assert_flagged(
            "No doubt the wreck was identified.", "object-passive-discovery"
        )

    def test_we_solved(self):
        self.assert_flagged("We solved it at last.", "we-solved")

    def test_case_solved(self):
        self.assert_flagged("The case was solved in 2020.", "case-solved")

    def test_solved_the_mystery(self):
        self.assert_flagged("She solved the mystery alone.", "solved-the-mystery")

    def test_mystery_solved(self):
        self.assert_flagged("The mystery is solved.", "mystery-solved")

    def test_case_insensitive_and_line_number(self):
        findings = scan_text("clean\n\nTHE WRECK WAS LOCATED.", source_name="x.md")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].line_number, 3)

    def test_snippet_is_stripped_and_truncated(self):
        long_line = "   The wreck was identified " + ("x" * 300) + "   "
        findings = scan_text(long_line, source_name="x.md")
        self.assertEqual(len(findings), 1)
        self.assertLessEqual(len(findings[0].snippet), 200)
        self.assertTrue(findings[0].snippet.endswith("..."))
        self.assertEqual(findings[0].snippet, findings[0].snippet.strip())

    def test_finding_aliases_stay_in_sync(self):
        by_path = Finding(path="a.md", line_number=4, label="we-solved", snippet="s")
        self.assertEqual(by_path.source_name, "a.md")
        self.assertEqual(by_path.pattern, "we-solved")
        by_name = Finding(source_name="b.md", line_number=1, pattern="case-solved", snippet="s")
        self.assertEqual(by_name.path, "b.md")
        self.assertEqual(by_name.label, "case-solved")


class NegativeControlTests(unittest.TestCase):
    def assert_clean(self, text):
        self.assertEqual(scan_text(text, source_name="x.md"), [], text)

    def test_negated_claims_not_flagged(self):
        for text in [
            "No real wreck has been identified.",
            "No real wreck has been identified, located or solved in this repository.",
            "The wreck was not identified.",
            "The site has not been identified.",
            "They never located the wreck.",
            "The vessel was never located.",
            "We have not solved the mystery.",
            "Not identified: no candidate matches.",
        ]:
            with self.subTest(text=text):
                self.assert_clean(text)

    def test_readme_style_disclaimers_not_flagged(self):
        for text in [
            "A model output is a search-priority hypothesis, not a confirmed discovery.",
            "This is not a confirmed discovery.",
            "It is not an identification of any real shipwreck.",
            "A reconstructed position does not identify a wreck.",
        ]:
            with self.subTest(text=text):
                self.assert_clean(text)

    def test_blockquotes_not_flagged(self):
        self.assert_clean("> the wreck was identified in 1911")
        self.assert_clean("   > We solved the mystery.")
        self.assert_clean("> **SYNTHETIC - NOT A REAL CLAIM.** We found the wreck.\n")

    def test_innocent_found_and_located_not_flagged(self):
        for text in [
            "The letter was found in the archives at the State Library.",
            "The report was found in the archive.",
            "The record is located in Trove.",
            "The file is located in the archive.",
            "None found in this synthetic case.",
            "A high score is a property of the invented data, not a discovery.",
        ]:
            with self.subTest(text=text):
                self.assert_clean(text)

    def test_own_source_has_no_literal_triggers(self):
        # No meta exception exists; the module docstring is worded so the
        # lint does not flag its own pattern descriptions.
        self.assertEqual(scan_file(ROOT / "src" / "claim_lint.py"), [])


class ScanFileAndCaseTests(unittest.TestCase):
    def test_scan_file_reads_utf8_with_line_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claim.md"
            path.write_text("clean line\nThe mystery is solved.\n", encoding="utf-8")
            findings = scan_file(path)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].source_name, str(path))
            self.assertEqual(findings[0].line_number, 2)
            self.assertEqual(findings[0].pattern, "mystery-solved")

    def test_scan_case_000_synthetic_is_clean(self):
        self.assertEqual(scan_case(ROOT / "cases" / "000-synthetic-test-case"), [])

    def test_scan_case_is_non_recursive_md_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "claim.md").write_text("The wreck was identified.\n", encoding="utf-8")
            (case / "notes.txt").write_text("The wreck was identified.\n", encoding="utf-8")
            results = case / "results"
            results.mkdir()
            (results / "ranked.md").write_text(
                "The wreck was identified.\n", encoding="utf-8"
            )
            evidence = case / "evidence"
            evidence.mkdir()
            (evidence / "excerpt.md").write_text(
                "The wreck was identified.\n", encoding="utf-8"
            )
            findings = scan_case(case)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].source_name, str(case / "claim.md"))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "src.claim_lint", *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )

    def test_cli_clean_file_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clean.md"
            path.write_text("The record is located in Trove.\n", encoding="utf-8")
            result = self.run_cli(str(path))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("OK", result.stdout)

    def test_cli_violating_file_exits_one_and_prints_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claim.md"
            path.write_text("clean\nThe wreck was identified.\n", encoding="utf-8")
            result = self.run_cli(str(path))
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn(f"{path}:2: [object-passive-discovery]", result.stdout)

    def test_cli_directory_scans_md_directly_inside(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "claim.md").write_text("We solved it.\n", encoding="utf-8")
            (case / "data.txt").write_text("We solved it.\n", encoding="utf-8")
            result = self.run_cli(str(case))
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn(":1: [we-solved]", result.stdout)
            self.assertNotIn("data.txt", result.stdout)

    def test_main_return_codes_match_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean = Path(tmp) / "clean.md"
            clean.write_text("Nothing here.\n", encoding="utf-8")
            bad = Path(tmp) / "bad.md"
            bad.write_text("The case is solved.\n", encoding="utf-8")
            self.assertEqual(main([str(clean)]), 0)
            self.assertEqual(main([str(bad)]), 1)

    def test_cli_binary_file_exits_two_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.md"
            path.write_bytes(b"\xff\xfe not utf-8\x00")
            result = self.run_cli(str(path))
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("cannot read", result.stderr)
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
