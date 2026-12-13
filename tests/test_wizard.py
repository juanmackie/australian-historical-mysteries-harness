"""Tests for the case intake wizard."""

import csv
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.wizard import (  # noqa: E402
    CaseReference,
    IntakeAnswers,
    create_case,
    next_steps,
    parse_reference,
    resolve_case,
    run,
    slugify,
)

TODAY = "2026-12-12"


class ReferenceTests(unittest.TestCase):
    def test_vhr_reference(self):
        reference = parse_reference("VHR S766")
        self.assertEqual(reference.kind, "vhr")
        self.assertEqual(reference.identifier, "S766")
        self.assertEqual(reference.title, "VHR S766")
        self.assertTrue(reference.record_url.endswith("/766"))

    def test_vhr_variants(self):
        for text in ("vhr 766", "VHD S766", "VHR:S766", "  VHR   S766  "):
            with self.subTest(text=text):
                self.assertEqual(parse_reference(text).identifier, "S766")

    def test_auchd_reference(self):
        reference = parse_reference("AUCHD 12345")
        self.assertEqual(reference.kind, "auchd")
        self.assertEqual(reference.identifier, "AUCHD 12345")
        self.assertIn("underwater-heritage", reference.record_url)

    def test_plain_name(self):
        reference = parse_reference("SS Marrabool")
        self.assertEqual(reference.kind, "name")
        self.assertIsNone(reference.record_url)
        self.assertEqual(slugify(reference.title), "ss-marrabool")

    def test_empty_reference_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_reference("   ")

    def test_slugify(self):
        self.assertEqual(slugify("VHR S766"), "vhr-s766")
        self.assertEqual(slugify("  weird / name!! "), "weird-name")


class CreateCaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cases = Path(self.tmp.name) / "cases"
        self.reference = parse_reference("VHR S766")
        self.answers = IntakeAnswers(
            title="VHR S766",
            kind="wreck-matching",
            event_date="1912-03-20",
            reference_point="Bedout Island",
            heritage_gate="clear",
            note="Synthetic intake test.",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_skeleton_is_written(self):
        case_dir = create_case(self.reference, self.answers, self.cases, today=TODAY)
        self.assertEqual(case_dir.name, "000-vhr-s766")
        for relative in (
            "claim.md",
            "research-trail.md",
            "hypotheses.md",
            "assumptions-log.md",
            "sources.csv",
            "candidates.csv",
            "results/README.md",
            "figures/README.md",
            "verification/README.md",
        ):
            self.assertTrue((case_dir / relative).is_file(), relative)

    def test_no_source_or_candidate_is_invented(self):
        case_dir = create_case(self.reference, self.answers, self.cases, today=TODAY)
        for name in ("sources.csv", "candidates.csv"):
            with (case_dir / name).open(newline="", encoding="utf-8") as handle:
                self.assertEqual(list(csv.DictReader(handle)), [], name)

    def test_no_coordinate_is_invented(self):
        case_dir = create_case(self.reference, self.answers, self.cases, today=TODAY)
        for path in case_dir.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                self.assertIsNone(
                    re.search(r"\b-?\d{1,3}\.\d{3,}\b", text), f"coordinate-like value in {path}"
                )

    def test_register_url_and_open_questions_are_recorded(self):
        case_dir = create_case(self.reference, self.answers, self.cases, today=TODAY)
        claim = (case_dir / "claim.md").read_text(encoding="utf-8")
        trail = (case_dir / "research-trail.md").read_text(encoding="utf-8")
        self.assertIn("https://vhd.heritagecouncil.vic.gov.au/shipwrecks/766", claim)
        self.assertIn("blocks automated fetch", claim)
        self.assertIn("## Open search questions", trail)
        self.assertIn(TODAY, claim)

    def test_consultation_gate_is_recorded(self):
        answers = IntakeAnswers(title="VHR S766", heritage_gate="consultation")
        case_dir = create_case(self.reference, answers, self.cases, today=TODAY)
        claim = (case_dir / "claim.md").read_text(encoding="utf-8")
        self.assertIn("CONSULTATION REQUIRED", claim)
        self.assertIn("Do not research beyond public bibliographic scoping", " ".join(next_steps(case_dir)))

    def test_cases_are_numbered(self):
        first = create_case(self.reference, self.answers, self.cases, today=TODAY)
        second_reference = parse_reference("SS Marrabool")
        second = create_case(second_reference, IntakeAnswers(title="SS Marrabool"), self.cases, today=TODAY)
        self.assertEqual(first.name, "000-vhr-s766")
        self.assertEqual(second.name, "001-ss-marrabool")

    def test_duplicate_slug_is_refused(self):
        create_case(self.reference, self.answers, self.cases, today=TODAY)
        with self.assertRaises(FileExistsError):
            create_case(self.reference, self.answers, self.cases, today=TODAY)


class NextStepsTests(unittest.TestCase):
    def test_fresh_case_lists_setup_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = create_case(
                parse_reference("VHR S766"),
                IntakeAnswers(title="VHR S766"),
                Path(tmp),
                today=TODAY,
            )
            steps = next_steps(case_dir)
            self.assertTrue(any("sources.csv" in step for step in steps))
            self.assertTrue(any("case-config.json" in step for step in steps))
            self.assertEqual(steps[-1], "Verify: python methodology/verify.py")

    def test_fully_populated_case_only_needs_verification(self):
        steps = next_steps(ROOT / "cases" / "000-synthetic-test-case")
        self.assertEqual(steps, ["Verify: python methodology/verify.py"])

    def test_ranked_step_names_the_type_own_output(self):
        # A dating-provenance case writes results/dating_ranked.csv, not
        # results/ranked.csv, so the advice must follow the declared type.
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "009-dating-case"
            (case_dir / "inputs").mkdir(parents=True)
            (case_dir / "verification").mkdir()
            (case_dir / "claim.md").write_text("# Claim\n\nQuestion.\n", encoding="utf-8")
            (case_dir / "sources.csv").write_text("source_id\nSRC-1\n", encoding="utf-8")
            (case_dir / "candidates.csv").write_text("candidate_id\nCND-1\n", encoding="utf-8")
            (case_dir / "case-config.json").write_text(
                '{"type": "dating-provenance"}', encoding="utf-8"
            )
            self.assertTrue(
                any("dating_ranked.csv" in step for step in next_steps(case_dir))
            )
            (case_dir / "results").mkdir()
            (case_dir / "results" / "dating_ranked.csv").write_text(
                "rank,item_id\n1,ITEM-1\n", encoding="utf-8"
            )
            (case_dir / "verification" / "sceptic-report.md").write_text(
                "finding", encoding="utf-8"
            )
            self.assertEqual(next_steps(case_dir), ["Verify: python methodology/verify.py"])

    def test_resolve_case_rejects_traversal(self):
        for name in ("../README.md", "..", "", ".git"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    resolve_case(name)


class RunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cases = Path(self.tmp.name) / "cases"
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def output(self, text):
        self.lines.append(str(text))

    def test_yes_mode_creates_case_as_json(self):
        code = run(
            ["VHR S766", "--yes", "--json"],
            cases_dir=self.cases,
            output=self.output,
        )
        self.assertEqual(code, 0)
        payload = json.loads("\n".join(self.lines))
        self.assertEqual(payload["case"], "000-vhr-s766")
        self.assertEqual(payload["heritage_gate"], "unassessed")
        self.assertFalse(any("STOP: consultation" in step for step in payload["steps"]))
        self.assertTrue((self.cases / "000-vhr-s766" / "claim.md").is_file())

    def test_interactive_questions(self):
        replies = iter(["", "1", "1912-03-20", "Bedout Island", "n", "A test note", "y"])
        code = run(
            ["VHR S766"],
            cases_dir=self.cases,
            input_fn=lambda prompt: next(replies),
            output=self.output,
        )
        self.assertEqual(code, 0)
        claim = (self.cases / "000-vhr-s766" / "claim.md").read_text(encoding="utf-8")
        self.assertIn("1912-03-20", claim)
        self.assertIn("Bedout Island", claim)
        self.assertIn("A test note", claim)

    def test_next_mode(self):
        run(["VHR S766", "--yes"], cases_dir=self.cases, output=self.output)
        self.lines.clear()
        code = run(["--next", "000-vhr-s766"], cases_dir=self.cases, output=self.output)
        self.assertEqual(code, 0)
        text = "\n".join(self.lines)
        self.assertIn("Case 000-vhr-s766", text)
        self.assertIn("Verify", text)


if __name__ == "__main__":
    unittest.main()
