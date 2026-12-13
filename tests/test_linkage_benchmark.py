"""Tests for the synthetic linkage benchmark (the answer key and its scorer).

The corpus and the scorer are the ruler for cross-register identity
resolution, so these tests guard the ruler itself: a well-formed answer
key, a correct precision/recall computation, and a stable measurement.
They do not assert any particular identity-resolution quality; that
number belongs in the score report, not in a pass/fail gate.
"""

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINKAGE = ROOT / "benchmark" / "linkage"
sys.path.insert(0, str(ROOT))


def _load(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


corpus = _load("linkage_corpus_under_test", LINKAGE / "corpus.py")


class CorpusTests(unittest.TestCase):
    def test_case_ids_and_row_ids_are_unique(self):
        case_ids = [case["case_id"] for case in corpus.CASES]
        self.assertEqual(len(case_ids), len(set(case_ids)))
        entry_ids = [row["entry_id"] for row in corpus.rows()]
        self.assertEqual(len(entry_ids), len(set(entry_ids)))

    def test_every_case_has_one_row_per_register(self):
        self.assertEqual(len(corpus.CASES) * 2, len(corpus.rows()))
        sources = [row["source"] for row in corpus.rows()]
        self.assertEqual(set(sources), {corpus.SOURCE_A, corpus.SOURCE_B})
        per_source = {source: sources.count(source) for source in set(sources)}
        self.assertEqual(per_source[corpus.SOURCE_A], len(corpus.CASES))
        self.assertEqual(per_source[corpus.SOURCE_B], len(corpus.CASES))

    def test_rows_carry_only_the_documented_schema(self):
        expected = {
            "source",
            "entry_id",
            "vessel_name",
            "vessel_type",
            "year",
            "tonnage",
        }
        for row in corpus.rows():
            self.assertEqual(set(row), expected, row["entry_id"])

    def test_truth_and_negatives_are_disjoint_and_named(self):
        truth = corpus.truth()
        negatives = corpus.negative_pairs()
        self.assertEqual(truth & negatives, frozenset())
        named = {row["entry_id"] for row in corpus.rows()}
        for a_entry, b_entry in truth | negatives:
            self.assertIn(a_entry, named)
            self.assertIn(b_entry, named)

    def test_every_family_appears_and_has_truth(self):
        families = {case["family"] for case in corpus.CASES}
        truth_families = {
            case["family"] for case in corpus.CASES if case["pair"]
        }
        self.assertEqual(
            families,
            {
                "exact",
                "prefix",
                "order",
                "typo-multi",
                "typo-single",
                "diacritic",
                "lure-era",
                "lure-token",
                "lure-qualifier",
                "lure-unrelated",
                "lure-compound",
                "numeral",
                "split",
                "translation",
            },
        )
        self.assertEqual(len(families - truth_families), 5)  # the lure families

    def test_positive_and_lure_counts_are_as_documented(self):
        self.assertEqual(len(corpus.truth()), 35)
        self.assertEqual(len(corpus.negative_pairs()), 12)

    def test_control_pair_is_a_true_pair(self):
        self.assertIn(("A01", "B01"), corpus.truth())


class ScorerTests(unittest.TestCase):
    def setUp(self):
        self.scorer = _load("linkage_score_under_test", LINKAGE / "score.py")

    def test_perfect_match_scores_one(self):
        truth = frozenset({("A", "B"), ("C", "D")})
        scores = self.scorer._prf(set(truth), truth)
        self.assertEqual(scores["f1"], 1.0)
        self.assertEqual(scores["precision"], 1.0)
        self.assertEqual(scores["recall"], 1.0)

    def test_empty_prediction_scores_zero_without_dividing(self):
        scores = self.scorer._prf(set(), frozenset({("A", "B")}))
        self.assertEqual(scores["f1"], 0.0)
        self.assertEqual(scores["predicted"], 0)

    def test_precision_and_recall_are_counted_on_pairs(self):
        truth = frozenset({("A", "B"), ("C", "D")})
        predicted = {("A", "B"), ("E", "F")}
        scores = self.scorer._prf(predicted, truth)
        self.assertEqual(scores["true_positive"], 1)
        self.assertAlmostEqual(scores["precision"], 0.5)
        self.assertAlmostEqual(scores["recall"], 0.5)
        self.assertAlmostEqual(scores["f1"], 0.5)

    def test_report_is_stable_across_runs(self):
        first = self.scorer.build_report()
        second = self.scorer.build_report()
        self.assertEqual(first, second)
        self.assertTrue(first["control_ok"])
        self.assertEqual(first["scores"]["truth"], 35)

    def test_metric_line_is_the_last_line_and_reports_the_f1(self):
        import subprocess

        completed = subprocess.run(
            [sys.executable, str(LINKAGE / "score.py")],
            capture_output=True,
            text=True,
            check=True,
        )
        last = completed.stdout.strip().splitlines()[-1]
        self.assertTrue(last.startswith("METRIC linkage_f1="), last)
        value = float(last.split("=", 1)[1])
        # The printed metric carries six decimals.
        self.assertAlmostEqual(
            value, self.scorer.build_report()["scores"]["f1"], places=5
        )

    def test_json_mode_is_parseable_and_carries_the_metric(self):
        import json
        import subprocess

        completed = subprocess.run(
            [sys.executable, str(LINKAGE / "score.py"), "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        report = json.loads(completed.stdout)
        self.assertEqual(report["metric"]["name"], "linkage_f1")
        self.assertAlmostEqual(
            report["metric"]["value"], self.scorer.build_report()["scores"]["f1"]
        )

    def test_report_records_false_pairs_by_design(self):
        report = self.scorer.build_report()
        self.assertTrue(
            set(report["false_positives_named_by_design"])
            <= set(report["false_positives"])
        )


if __name__ == "__main__":
    unittest.main()
