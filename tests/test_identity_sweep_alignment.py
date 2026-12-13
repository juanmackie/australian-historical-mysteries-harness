"""Tests for the Jaro-Winkler token alignment used to rescue typo variants.

The reference values below are the published Jaro-Winkler similarities for
these pairs (Winkler's string comparator as used in Fellegi-Sunter record
linkage), so this pins the implementation to the standard, not to itself.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.identity_sweep import (  # noqa: E402
    find_identity_pairs,
    jaro_winkler_similarity,
    token_alignment_similarity,
)


def row(source, entry_id, name, vessel_type="", year=None, tonnage=None):
    return {
        "source": source,
        "entry_id": entry_id,
        "vessel_name": name,
        "vessel_type": vessel_type,
        "year": year,
        "tonnage": tonnage,
    }


class JaroWinklerTests(unittest.TestCase):
    def test_published_reference_values(self):
        cases = (
            ("martha", "marhta", 0.961111),
            ("dixon", "dicksonx", 0.813333),
            ("dwayne", "duane", 0.840000),
            ("jellyfish", "smellyfish", 0.896296),
        )
        for a, b, expected in cases:
            self.assertAlmostEqual(
                jaro_winkler_similarity(a, b), expected, places=5, msg=f"{a}/{b}"
            )

    def test_identical_and_empty(self):
        self.assertEqual(jaro_winkler_similarity("keel", "keel"), 1.0)
        self.assertEqual(jaro_winkler_similarity("", "keel"), 0.0)
        self.assertEqual(jaro_winkler_similarity("keel", ""), 0.0)

    def test_no_common_character_is_zero(self):
        self.assertEqual(jaro_winkler_similarity("abc", "xyz"), 0.0)

    def test_shared_prefix_scores_higher_than_a_late_match(self):
        self.assertGreater(
            jaro_winkler_similarity("harbour", "harbor"),
            jaro_winkler_similarity("harbour", "arbou"),
        )


class TokenAlignmentTests(unittest.TestCase):
    def test_same_count_typo_is_a_variant(self):
        score = token_alignment_similarity(
            ("ironbrak", "reach"), ("ironbark", "reach"), 0.8
        )
        self.assertIsNotNone(score)
        self.assertGreater(score, 0.9)

    def test_different_token_counts_are_not_a_variant(self):
        # An extra distinguishing word means a different name, not a typo.
        self.assertIsNone(
            token_alignment_similarity(("iron", "crown"), ("crown", "iron", "wreck"), 0.8)
        )

    def test_one_unrelated_token_blocks_the_match(self):
        self.assertIsNone(
            token_alignment_similarity(("amber", "gull"), ("amber", "petrel"), 0.8)
        )

    def test_empty_side_is_not_a_variant(self):
        self.assertIsNone(token_alignment_similarity((), (), 0.8))


class FindPairsWithAlignmentTests(unittest.TestCase):
    def test_typo_variant_is_rescued(self):
        pairs = find_identity_pairs(
            [
                row("A", "1", "Tallow Creek", "schooner", 1872, 98),
                row("B", "2", "Tallwo Creek", "schooner", 1872, 98),
            ]
        )
        self.assertEqual(len(pairs), 1)
        self.assertGreater(pairs[0].name_similarity, 0.8)
        self.assertIn("year", pairs[0].agreements)

    def test_extended_name_is_still_not_a_variant(self):
        rows = [row("A", "1", "Iron Crown"), row("B", "2", "Iron Crown Wreck")]
        self.assertEqual(find_identity_pairs(rows), [])
        self.assertEqual(len(find_identity_pairs(rows, name_threshold=2 / 3)), 1)

    def test_unrelated_same_length_names_stay_apart(self):
        rows = [
            row("A", "1", "Yarrow Vale", "barque", 1884, 190),
            row("B", "2", "Tamarind Sky", "barque", 1884, 190),
        ]
        self.assertEqual(find_identity_pairs(rows), [])

    def test_era_ruleout_survives_the_rescue(self):
        rows = [
            row("A", "1", "Copper Kettle", "steamer", 1840, 200),
            row("B", "2", "Copper Kettel", "steamer", 1902, 900),
        ]
        self.assertEqual(find_identity_pairs(rows), [])


if __name__ == "__main__":
    unittest.main()
