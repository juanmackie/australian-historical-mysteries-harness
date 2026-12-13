"""Tests for the quote-verification benchmark (the corpus and its scorer).

The corpus is the ruler for quote provenance, so these tests guard the
ruler: a well-formed answer key, correct precision/recall arithmetic, the
policy boundary pinned case by case, and a stable metric.
"""

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUOTES = ROOT / "benchmark" / "quotes"
sys.path.insert(0, str(ROOT))

from src.quote_verifier import quote_matches  # noqa: E402


def _load(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


corpus = _load("quote_corpus_under_test", QUOTES / "corpus.py")
scorer = _load("quote_score_under_test", QUOTES / "score.py")


class CorpusTests(unittest.TestCase):
    def test_case_ids_are_unique(self):
        ids = [case["case_id"] for case in corpus.CASES]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_case_names_a_verdict_and_a_class(self):
        for case in corpus.CASES:
            self.assertIn(case["verdict"], {"accept", "reject"}, case["case_id"])
            self.assertTrue(case["class"], case["case_id"])
            self.assertTrue(case["note"], case["case_id"])
            self.assertIsInstance(case["excerpt"], str)
            self.assertIsInstance(case["quote"], str)

    def test_both_verdicts_have_plenty_of_cases(self):
        self.assertGreaterEqual(len(corpus.accept_cases()), 12)
        self.assertGreaterEqual(len(corpus.reject_cases()), 10)

    def test_dangerous_reject_classes_are_present(self):
        classes = {case["class"] for case in corpus.CASES if case["verdict"] == "reject"}
        for required in ("digit", "negation", "name", "letter", "word", "empty"):
            self.assertIn(required, classes)


class PolicyBoundaryTests(unittest.TestCase):
    """The rule the project relies on, pinned directly."""

    def test_typography_is_tolerated(self):
        self.assertTrue(
            quote_matches(
                'The master called her "the finest ketch".',
                "The master called her \u201cthe finest ketch\u201d.",
            )
        )

    def test_line_break_hyphenation_is_tolerated(self):
        self.assertTrue(
            quote_matches(
                "the following morning",
                "the following morn-\ning",
            )
        )

    def test_changed_digit_is_refused(self):
        self.assertFalse(
            quote_matches("lost on 9 July 1904", "lost on 8 July 1904")
        )

    def test_removed_negation_is_refused(self):
        self.assertFalse(
            quote_matches("the vessel was sighted", "the vessel was not sighted")
        )

    def test_added_hyphen_without_a_line_break_is_refused(self):
        self.assertFalse(
            quote_matches("the in-quiry", "the inquiry")
        )

    def test_truncated_fragment_is_refused(self):
        self.assertFalse(
            quote_matches(
                "The survivors were rescued after",
                "The survivors were rescued after thirty-six hours.",
            )
        )

    def test_a_complete_sentence_ending_on_a_function_word_still_matches(self):
        self.assertTrue(
            quote_matches(
                "gathered the night before.",
                "observations gathered the night before. The flight was lost.",
            )
        )


class ScorerTests(unittest.TestCase):
    def test_metric_is_the_f1_of_the_report(self):
        report = scorer.build_report()
        scores = report["scores"]
        self.assertEqual(report["metric"]["name"], "quote_f1")
        self.assertAlmostEqual(report["metric"]["value"], scores["f1"])

    def test_report_is_stable(self):
        self.assertEqual(scorer.build_report(), scorer.build_report())

    def test_false_accepts_and_rejects_are_listed(self):
        report = scorer.build_report()
        self.assertEqual(
            len(report["false_accepts"]) + len(report["false_rejects"]),
            report["scores"]["false_positive"] + report["scores"]["false_negative"],
        )

    def test_the_ruler_is_not_saturated_by_mistake(self):
        # Every case must be decided by the policy, not ignored: a case that
        # neither matches nor is expected to is a silent no-op.
        report = scorer.build_report()
        self.assertEqual(len(report["cases"]), len(corpus.CASES))


if __name__ == "__main__":
    unittest.main()
