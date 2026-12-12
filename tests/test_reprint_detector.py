"""Tests for the advisory reprint/independence detector (synthetic text only).

Measured similarity values used below (word 5-shingles, Jaccard):
- LONG_TEXT vs LONG_VARIANT (one mid-text word changed, wednesday ->
  thursday): 48 shingles each, 43 shared, 53 in union -> 43/53 = 0.8113...
- BOUNDARY_TEXT vs BOUNDARY_VARIANT (same one-word change, shorter text):
  27 shingles each, 22 shared, 32 in union -> 22/32 = 0.6875.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.reprint_detector import (  # noqa: E402
    ReprintPair,
    find_reprint_groups,
    find_reprint_pairs,
    jaccard,
    similarity,
    word_shingles,
)

LONG_TEXT = (
    "the harbour master reported that the barque marrabool sailed from "
    "port invention on wednesday morning bound for sydney with a cargo "
    "of wool and copper and general stores and she carried eleven crew "
    "aboard including the master mate cook and four able seamen plus a "
    "boy from the coastal village nearby town"
)
LONG_VARIANT = LONG_TEXT.replace("wednesday", "thursday")

BOUNDARY_TEXT = (
    "the harbour master reported that the barque marrabool sailed from "
    "port invention on wednesday morning bound for sydney with a cargo "
    "of wool and copper and general stores for the voyage"
)
BOUNDARY_VARIANT = BOUNDARY_TEXT.replace("wednesday", "thursday")

UNRELATED_TEXT = (
    "alpha bravo charlie delta echo foxtrot golf hotel india juliet "
    "kilo lima mike november oscar papa quebec romeo sierra tango"
)


def row(source_id, quote):
    return {"source_id": source_id, "verbatim_quote": quote}


class WordShinglesTests(unittest.TestCase):
    def test_empty_and_whitespace_give_no_shingles(self):
        self.assertEqual(word_shingles(""), set())
        self.assertEqual(word_shingles("  \n\t "), set())

    def test_short_text_is_single_whole_text_shingle(self):
        # Fewer words than shingle size (5): one whole-text shingle,
        # lowercased after normalization.
        self.assertEqual(
            word_shingles("Barque Marrabool lost"),
            {("barque", "marrabool", "lost")},
        )

    def test_consecutive_word_shingles(self):
        self.assertEqual(
            word_shingles("One TWO three four five six", size=5),
            {
                ("one", "two", "three", "four", "five"),
                ("two", "three", "four", "five", "six"),
            },
        )

    def test_invalid_size_raises(self):
        with self.assertRaises(ValueError):
            word_shingles("one two three", size=0)


class JaccardTests(unittest.TestCase):
    def test_both_empty_is_zero_by_convention(self):
        # Documented convention: 0/0 -> 0.0, so missing quotes are never
        # treated as identical reprints.
        self.assertEqual(jaccard(set(), set()), 0.0)

    def test_one_empty_is_zero(self):
        self.assertEqual(jaccard(set(), {"a"}), 0.0)
        self.assertEqual(jaccard({"a"}, set()), 0.0)

    def test_disjoint_and_identical(self):
        self.assertEqual(jaccard({"a", "b"}, {"c", "d"}), 0.0)
        self.assertEqual(jaccard({"a", "b"}, {"a", "b"}), 1.0)

    def test_partial_overlap(self):
        self.assertAlmostEqual(jaccard({"a", "b", "c"}, {"b", "c", "d"}), 0.5)


class SimilarityTests(unittest.TestCase):
    def test_identical_despite_case_and_whitespace(self):
        self.assertEqual(
            similarity(
                "The Barque Marrabool Sailed On Wednesday Morning",
                "the  barque\nmarrabool   sailed on wednesday morning",
            ),
            1.0,
        )

    def test_unrelated_quotes_have_zero_similarity(self):
        score = similarity(BOUNDARY_TEXT, UNRELATED_TEXT)
        self.assertLess(score, 0.8)
        self.assertEqual(score, 0.0)

    def test_near_duplicate_one_word_change_above_default_threshold(self):
        # Measured: 43 shared / 53 union shingles (see module docstring).
        score = similarity(LONG_TEXT, LONG_VARIANT)
        self.assertAlmostEqual(score, 43 / 53)
        self.assertGreater(score, 0.8)

    def test_boundary_pair_measured_below_default_threshold(self):
        # Measured: 22 shared / 32 union shingles (see module docstring).
        self.assertAlmostEqual(similarity(BOUNDARY_TEXT, BOUNDARY_VARIANT), 0.6875)

    def test_empty_texts_have_zero_similarity(self):
        self.assertEqual(similarity("", ""), 0.0)
        self.assertEqual(similarity("", LONG_TEXT), 0.0)
        self.assertEqual(similarity(LONG_TEXT, "  \n "), 0.0)

    def test_short_identical_quotes_match(self):
        # 4 words < shingle size 5: single whole-text shingle each.
        self.assertEqual(
            similarity("barque marrabool lost yesterday", "Barque  Marrabool\nlost yesterday"),
            1.0,
        )


class FindReprintPairsTests(unittest.TestCase):
    def test_identical_quotes_form_pair(self):
        rows = [
            row("SRC-B", "the  barque\nmarrabool sailed on wednesday morning"),
            row("SRC-A", "The Barque Marrabool Sailed On Wednesday Morning"),
        ]
        self.assertEqual(
            find_reprint_pairs(rows),
            [ReprintPair("SRC-A", "SRC-B", 1.0)],
        )

    def test_unrelated_quotes_form_no_pair(self):
        rows = [row("SRC-A", BOUNDARY_TEXT), row("SRC-B", UNRELATED_TEXT)]
        self.assertEqual(find_reprint_pairs(rows), [])

    def test_near_duplicate_detected_at_default_threshold(self):
        rows = [row("SRC-A", LONG_TEXT), row("SRC-B", LONG_VARIANT)]
        pairs = find_reprint_pairs(rows)
        self.assertEqual(len(pairs), 1)
        self.assertEqual((pairs[0].source_a, pairs[0].source_b), ("SRC-A", "SRC-B"))
        self.assertAlmostEqual(pairs[0].similarity, 43 / 53)
        self.assertGreater(pairs[0].similarity, 0.8)

    def test_below_default_threshold_pairs_only_at_lower_threshold(self):
        rows = [row("SRC-A", BOUNDARY_TEXT), row("SRC-B", BOUNDARY_VARIANT)]
        # Measured similarity 0.6875: below the 0.8 default...
        self.assertEqual(find_reprint_pairs(rows), [])
        self.assertEqual(find_reprint_pairs(rows, threshold=0.7), [])
        # ...included at a lower explicit threshold, including exactly
        # at its own similarity (>= threshold is inclusive).
        self.assertEqual(
            find_reprint_pairs(rows, threshold=0.5),
            [ReprintPair("SRC-A", "SRC-B", 0.6875)],
        )
        self.assertEqual(
            find_reprint_pairs(rows, threshold=0.6875),
            [ReprintPair("SRC-A", "SRC-B", 0.6875)],
        )

    def test_empty_and_missing_rows_ignored(self):
        rows = [
            row("SRC-A", ""),
            row("SRC-B", "  \n\t "),
            {"source_id": "SRC-C"},  # missing verbatim_quote
            {"verbatim_quote": LONG_TEXT},  # missing source_id
            row("   ", LONG_TEXT),  # blank source_id
            {},  # both missing
            row("SRC-D", LONG_TEXT),
        ]
        self.assertEqual(find_reprint_pairs(rows), [])
        self.assertEqual(find_reprint_groups(rows), [])

    def test_short_identical_pair_detected(self):
        rows = [
            row("SRC-A", "barque marrabool lost yesterday"),
            row("SRC-B", "Barque  Marrabool\nlost yesterday"),
        ]
        self.assertEqual(
            find_reprint_pairs(rows),
            [ReprintPair("SRC-A", "SRC-B", 1.0)],
        )

    def test_same_source_id_never_pairs_with_itself(self):
        rows = [row("SRC-A", LONG_TEXT), row("SRC-A", LONG_TEXT)]
        self.assertEqual(find_reprint_pairs(rows), [])

    def test_duplicate_source_id_cross_pairs_are_deduplicated(self):
        rows = [
            row("SRC-A", LONG_TEXT),
            row("SRC-A", LONG_TEXT),
            row("SRC-B", LONG_TEXT),
        ]
        self.assertEqual(
            find_reprint_pairs(rows),
            [ReprintPair("SRC-A", "SRC-B", 1.0)],
        )

    def test_output_independent_of_input_order(self):
        rows = [
            row("SRC-A", LONG_TEXT),
            row("SRC-B", LONG_TEXT),
            row("SRC-C", LONG_VARIANT),
            row("SRC-D", UNRELATED_TEXT),
        ]
        expected_pairs = find_reprint_pairs(rows)
        expected_groups = find_reprint_groups(rows)
        shuffled = [rows[2], rows[3], rows[0], rows[1]]
        self.assertEqual(find_reprint_pairs(shuffled), expected_pairs)
        self.assertEqual(find_reprint_groups(shuffled), expected_groups)
        self.assertEqual(find_reprint_pairs(list(reversed(rows))), expected_pairs)

    def test_pairs_sorted_by_similarity_then_ids(self):
        rows = [
            row("SRC-A", LONG_TEXT),
            row("SRC-B", LONG_TEXT),
            row("SRC-C", LONG_VARIANT),
        ]
        pairs = find_reprint_pairs(rows)
        self.assertEqual(
            [(pair.source_a, pair.source_b) for pair in pairs],
            [("SRC-A", "SRC-B"), ("SRC-A", "SRC-C"), ("SRC-B", "SRC-C")],
        )
        self.assertEqual(pairs[0].similarity, 1.0)

    def test_invalid_arguments_raise(self):
        with self.assertRaises(ValueError):
            find_reprint_pairs([], threshold=1.5)
        with self.assertRaises(ValueError):
            find_reprint_pairs([], threshold=-0.1)
        with self.assertRaises(ValueError):
            find_reprint_pairs([], shingle_size=0)


class FindReprintGroupsTests(unittest.TestCase):
    def test_identical_pair_is_one_group_of_two(self):
        rows = [
            row("SRC-A", "The Barque Marrabool Sailed On Wednesday Morning"),
            row("SRC-B", "the  barque\nmarrabool sailed on wednesday morning"),
        ]
        self.assertEqual(find_reprint_groups(rows), [("SRC-A", "SRC-B")])

    def test_unrelated_quotes_form_no_group(self):
        rows = [row("SRC-A", BOUNDARY_TEXT), row("SRC-B", UNRELATED_TEXT)]
        self.assertEqual(find_reprint_groups(rows), [])

    def test_three_way_syndication_is_one_group(self):
        rows = [
            row("SRC-A", LONG_TEXT),
            row("SRC-B", LONG_TEXT),
            row("SRC-C", LONG_VARIANT),
        ]
        self.assertEqual(
            find_reprint_groups(rows),
            [("SRC-A", "SRC-B", "SRC-C")],
        )

    def test_empty_quotes_do_not_join_group(self):
        rows = [
            row("SRC-A", LONG_TEXT),
            row("SRC-B", LONG_TEXT),
            row("SRC-C", ""),
            row("SRC-D", "   "),
        ]
        self.assertEqual(find_reprint_groups(rows), [("SRC-A", "SRC-B")])

    def test_groups_sorted_by_first_id(self):
        rows = [
            row("SRC-D", UNRELATED_TEXT.upper()),
            row("SRC-C", UNRELATED_TEXT),
            row("SRC-B", BOUNDARY_TEXT),
            row("SRC-A", BOUNDARY_TEXT),
        ]
        self.assertEqual(
            find_reprint_groups(rows),
            [("SRC-A", "SRC-B"), ("SRC-C", "SRC-D")],
        )

    def test_transitive_grouping_via_union_find(self):
        # A~B and B~C above threshold, A~C below it: still one group.
        text_c = LONG_VARIANT.replace("sydney", "melbourne")
        self.assertGreater(similarity(LONG_TEXT, LONG_VARIANT), 0.8)
        self.assertGreater(similarity(LONG_VARIANT, text_c), 0.8)
        self.assertLess(similarity(LONG_TEXT, text_c), 0.8)
        rows = [
            row("SRC-A", LONG_TEXT),
            row("SRC-B", LONG_VARIANT),
            row("SRC-C", text_c),
        ]
        self.assertEqual(
            find_reprint_groups(rows),
            [("SRC-A", "SRC-B", "SRC-C")],
        )


if __name__ == "__main__":
    unittest.main()
