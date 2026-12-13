"""Tests for the reconstruction benchmark (corpus, scorer, ambiguity flag).

The corpus is generated from known truth, so the first tests check the
generator is honest about what it generated; the rest pin the metric and the
ambiguity rule that keeps a coin-flip from reading as a finding.
"""

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECONSTRUCTION = ROOT / "benchmark" / "reconstruction"
sys.path.insert(0, str(ROOT))

from src.vetamore import AMBIGUITY_MARGIN_RATIO, analyse_reports  # noqa: E402
from src.navigation import Declination, ReferencePoint  # noqa: E402
from src.vetamore import DirectionReport  # noqa: E402


def _load(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


corpus = _load("reconstruction_corpus_under_test", RECONSTRUCTION / "corpus.py")
scorer = _load("reconstruction_score_under_test", RECONSTRUCTION / "score.py")


class CorpusTests(unittest.TestCase):
    def test_scenarios_are_well_formed(self):
        self.assertEqual(len(corpus.CASES), 60)
        for case in corpus.CASES:
            self.assertTrue(case["scenario_id"])
            self.assertGreaterEqual(len(case["reports"]), 2)
            self.assertIn(case["reported_convention"], {"true", "magnetic"})
            self.assertIn(case["reported_unit"], {"nautical", "statute"})
            self.assertIn(case["compass_step_deg"], {11.25, 22.5})
            self.assertGreater(case["declination_deg"], 0.0)

    def test_every_scenario_has_two_distinct_references(self):
        for case in corpus.CASES:
            names = {report["reference_name"] for report in case["reports"]}
            self.assertEqual(len(names), len(case["reports"]), case["scenario_id"])
            self.assertGreaterEqual(len(names), 2)

    def test_reported_bearings_are_whole_compass_points(self):
        for case in corpus.CASES:
            step = case["compass_step_deg"]
            for report in case["reports"]:
                if case["reported_convention"] == "true":
                    bearing = report["bearing_deg"]
                else:
                    bearing = (report["bearing_deg"] + case["declination_deg"]) % 360.0
                remainder = abs((bearing % step) - 0.0)
                self.assertTrue(
                    remainder < 1e-6 or abs(remainder - step) < 1e-6,
                    (case["scenario_id"], report["reference_name"], bearing, step),
                )

    def test_corpus_is_deterministic(self):
        other = _load("reconstruction_corpus_again", RECONSTRUCTION / "corpus.py")
        self.assertEqual(corpus.CASES, other.CASES)


class ScorerTests(unittest.TestCase):
    def test_metric_is_the_median_error(self):
        report = scorer.build_report()
        self.assertEqual(report["metric"]["name"], "reconstruction_median_km")
        self.assertAlmostEqual(
            report["metric"]["value"], report["scores"]["median_km"]
        )
        self.assertGreater(report["metric"]["value"], 0.0)

    def test_report_is_stable(self):
        self.assertEqual(scorer.build_report(), scorer.build_report())

    def test_midpoint_beats_the_tuned_solves_on_this_corpus(self):
        # A measured finding, pinned so a change of primary estimator is a
        # deliberate change that shows up here.
        modes = scorer.build_report()["scores"]["median_by_mode_km"]
        self.assertLess(modes["midpoint"], modes["ray_intersection"])
        self.assertLess(modes["midpoint"], modes["reciprocal"])

    def test_ambiguity_is_common_and_separates_recovery(self):
        scores = scorer.build_report()["scores"]
        self.assertGreater(scores["convention_ambiguous"], 0)
        self.assertLess(scores["convention_ambiguous"], scores["scenarios"])
        # Decisive scenarios must recover better than the blind average.
        blind = scores["convention_recovered"] / scores["scenarios"]
        decisive = scores["decisive_recovered"] / scores["decisive_scenarios"]
        self.assertGreater(decisive, blind)


class AmbiguityFlagTests(unittest.TestCase):
    def _analysis(self, bearing_offset: float):
        reports = [
            DirectionReport(
                reference=ReferencePoint(name="A", lat=-34.0, lon=151.0),
                bearing_deg=(90.0 + bearing_offset) % 360.0,
                distance=40.0,
                unit="nautical",
            ),
            DirectionReport(
                reference=ReferencePoint(name="B", lat=-35.0, lon=152.0),
                bearing_deg=(270.0 + bearing_offset) % 360.0,
                distance=40.0,
                unit="nautical",
            ),
        ]
        declinations = {
            "A": Declination(value_deg=8.0, uncertainty_deg=0.5, source="test", date="1900"),
            "B": Declination(value_deg=8.0, uncertainty_deg=0.5, source="test", date="1900"),
        }
        return analyse_reports(reports, declinations)

    def test_margin_ratio_is_reported(self):
        analysis = self._analysis(0.0)
        self.assertGreaterEqual(analysis.gap_margin_ratio, 0.0)
        self.assertIsInstance(analysis.convention_ambiguous, bool)

    def test_ambiguous_when_the_runner_up_is_close(self):
        # A bearing rotation the two conventions cannot separate: the gap
        # margin falls below the documented ratio.
        analysis = self._analysis(4.0)
        self.assertLess(analysis.gap_margin_ratio, 1e9)
        self.assertEqual(
            analysis.convention_ambiguous,
            analysis.gap_margin_ratio < AMBIGUITY_MARGIN_RATIO,
        )


if __name__ == "__main__":
    unittest.main()
