"""Tests for filesystem-derived maturity (src/maturity.py) and metrics."""

import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import metrics  # noqa: E402
from src.maturity import assess_all, assess_case  # noqa: E402

SOURCE_HEADER = [
    "source_id",
    "observer_or_publication",
    "verbatim_quote",
    "locator",
]


def _row(source_id, observer, quote="A verbatim quote.", locator="page 1"):
    return {
        "source_id": source_id,
        "observer_or_publication": observer,
        "verbatim_quote": quote,
        "locator": locator,
    }


GOOD_ROWS = [
    _row("SRC-1", "Observer One"),
    _row("SRC-2", "Observer Two", locator="page 2"),
    _row("SRC-3", "Observer One", locator="page 3"),
]


def write_sources(case_dir, rows):
    with (case_dir / "sources.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=SOURCE_HEADER)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_claim(case_dir, text="Can this loss be matched to one candidate?"):
    (case_dir / "claim.md").write_text(f"# Claim\n\n{text}\n", encoding="utf-8")


def write_hypotheses(case_dir, text="Falsifier: a register date after the loss kills H-001."):
    (case_dir / "hypotheses.md").write_text(
        f"# Hypotheses\n\n## H-001\n\n{text}\n", encoding="utf-8"
    )


def write_modelled(case_dir, config='{"case_id": "999-test-case"}'):
    (case_dir / "case-config.json").write_text(config, encoding="utf-8")
    results = case_dir / "results"
    results.mkdir(exist_ok=True)
    (results / "ranked.csv").write_text(
        "rank,candidate_id\n1,CAND-1\n", encoding="utf-8"
    )


def write_sceptic(case_dir):
    verification = case_dir / "verification"
    verification.mkdir(exist_ok=True)
    (verification / "sceptic-report.md").write_text(
        "# Sceptic report\n\nNo finding kills the leading hypothesis.\n",
        encoding="utf-8",
    )


def build_full_case(case_dir, claim_text="Can this loss be matched to one candidate?"):
    write_claim(case_dir, claim_text)
    write_hypotheses(case_dir)
    write_sources(case_dir, GOOD_ROWS)
    write_modelled(case_dir)
    write_sceptic(case_dir)


class MaturityProgressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.case = Path(self.tmp.name) / "999-test-case"
        self.case.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_progression_l0_to_l4_stepwise(self):
        result = assess_case(self.case)
        self.assertEqual((result.level, result.level_name), (0, "Queued"))
        self.assertTrue(result.unmet)

        write_claim(self.case)
        result = assess_case(self.case)
        self.assertEqual(result.level, 0)  # no falsifier yet

        write_hypotheses(self.case)
        result = assess_case(self.case)
        self.assertEqual((result.level, result.level_name), (1, "Scoped"))

        write_sources(self.case, [])  # header only
        self.assertEqual(assess_case(self.case).level, 1)

        write_sources(self.case, GOOD_ROWS[:2])  # only 2 rows
        self.assertEqual(assess_case(self.case).level, 1)

        broken = [dict(row) for row in GOOD_ROWS]
        broken[0]["verbatim_quote"] = ""
        write_sources(self.case, broken)
        self.assertEqual(assess_case(self.case).level, 1)

        write_sources(self.case, GOOD_ROWS)
        result = assess_case(self.case)
        self.assertEqual((result.level, result.level_name), (2, "Sourced"))

        write_modelled(self.case, config="{not json")
        self.assertEqual(assess_case(self.case).level, 2)  # config must parse

        write_modelled(self.case)
        result = assess_case(self.case)
        self.assertEqual((result.level, result.level_name), (3, "Modelled"))

        write_sceptic(self.case)
        result = assess_case(self.case)
        self.assertEqual((result.level, result.level_name), (4, "Contested"))
        self.assertEqual(result.level_name, "Contested")
        self.assertEqual(result.unmet, [])  # auto cap: only human L5/L6 remain
        self.assertFalse(result.consultation_required)
        self.assertEqual(result.case_id, "999-test-case")

    def test_missing_directory_raises(self):
        with self.assertRaises(ValueError):
            assess_case(Path(self.tmp.name) / "no-such-case")

    def test_assess_all_sorted_and_levels(self):
        other = Path(self.tmp.name) / "000-empty-case"
        other.mkdir()
        results = assess_all(Path(self.tmp.name))
        self.assertEqual(
            [item.case_id for item in results],
            ["000-empty-case", "999-test-case"],
        )


class ConsultationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.case = Path(self.tmp.name) / "999-gated-case"
        self.case.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_consultation_caps_at_l0_despite_full_artifacts(self):
        build_full_case(
            self.case,
            claim_text="**CONSULTATION REQUIRED.** Heritage material is in scope.",
        )
        result = assess_case(self.case)
        self.assertEqual(result.level, 0)
        self.assertTrue(result.consultation_required)
        self.assertTrue(
            any("consultation" in reason.lower() for reason in result.unmet),
            result.unmet,
        )

    def test_prose_mention_does_not_gate(self):
        # Mirrors wizard.py: the Case 001 template explains that such
        # material "triggers `CONSULTATION REQUIRED`"; that is not a gate.
        write_claim(
            self.case,
            "Such material triggers `CONSULTATION REQUIRED` and stops the case.",
        )
        write_hypotheses(self.case)
        result = assess_case(self.case)
        self.assertFalse(result.consultation_required)
        self.assertEqual(result.level, 1)


class MetricsTests(unittest.TestCase):
    def test_real_repo_metrics_not_hardcoded(self):
        result = metrics.compute_metrics()
        self.assertGreaterEqual(result["cases_total"], 2)
        self.assertEqual(result["real_cases_at_l2_plus"], 0)  # today; see below
        self.assertEqual(result["live_connectors"], 0)
        self.assertGreaterEqual(result["connectors_total"], 4)
        self.assertGreaterEqual(result["cases_with_sources"], 1)
        self.assertEqual(
            sum(result["cases_by_level"].values()), result["cases_total"]
        )
        self.assertLessEqual(max(result["cases_by_level"]), 4)
        self.assertEqual(result["mystery_types"], sorted(result["mystery_types"]))
        self.assertIn("wreck-matching", result["mystery_types"])
        self.assertGreater(result["run_case_loc_total"], 0)
        self.assertAlmostEqual(
            result["loc_per_case"],
            result["run_case_loc_total"] / result["cases_total"],
        )

    def test_synthetic_case_excluded_from_real_at_l2_plus(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases = Path(tmp) / "cases"
            cases.mkdir()
            synthetic = cases / "000-synthetic-test-case"
            synthetic.mkdir()
            build_full_case(synthetic)
            (synthetic / "case-config.json").write_text(
                '{"synthetic": true, "label": "SYNTHETIC"}', encoding="utf-8"
            )

            real = cases / "001-real-case"
            real.mkdir()
            write_claim(real)
            write_hypotheses(real)
            write_sources(real, GOOD_ROWS)  # real case reaches L2 only

            empty_connectors = Path(tmp) / "connectors"
            empty_connectors.mkdir()
            result = metrics.compute_metrics(cases, empty_connectors)

            self.assertEqual(result["cases_total"], 2)
            self.assertEqual(assess_case(synthetic).level, 4)  # would qualify
            self.assertEqual(assess_case(real).level, 2)
            self.assertEqual(result["real_cases_at_l2_plus"], 1)  # synthetic excluded
            self.assertEqual(result["connectors_total"], 0)
            self.assertEqual(result["live_connectors"], 0)
            self.assertEqual(result["loc_per_case"], 0)

    def test_main_prints_one_json_object(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            exit_code = metrics.main()
        self.assertEqual(exit_code, 0)
        payload = json.loads(buffer.getvalue())
        for key in (
            "cases_total",
            "cases_with_sources",
            "real_cases_at_l2_plus",
            "cases_by_level",
            "mystery_types",
            "connectors_total",
            "live_connectors",
            "loc_per_case",
            "run_case_loc_total",
        ):
            self.assertIn(key, payload)
        self.assertEqual(payload["cases_total"], metrics.compute_metrics()["cases_total"])


if __name__ == "__main__":
    unittest.main()
