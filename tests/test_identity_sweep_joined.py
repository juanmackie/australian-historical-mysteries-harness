"""Tests for joined-compound matching.

A register that writes ``Goldfields`` and one that writes ``Gold Fields``
mean the same vessel. Joining the tokens for comparison covers that
without loosening the token rule for anything else.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.identity_sweep import find_identity_pairs  # noqa: E402


def row(source, entry_id, name, vessel_type="", year=None, tonnage=None):
    return {
        "source": source,
        "entry_id": entry_id,
        "vessel_name": name,
        "vessel_type": vessel_type,
        "year": year,
        "tonnage": tonnage,
    }


class JoinedCompoundTests(unittest.TestCase):
    def test_one_word_and_two_words_are_one_name(self):
        pairs = find_identity_pairs(
            [
                row("A", "1", "Goldfields", "steamer", 1897, 1100),
                row("B", "2", "Gold Fields", "steamer", 1897, 1100),
            ]
        )
        self.assertEqual(len(pairs), 1)
        self.assertAlmostEqual(pairs[0].name_similarity, 1.0)

    def test_extra_word_is_still_not_a_join(self):
        # "gold" + "fields" + "east" is a different vessel, not a spelling.
        rows = [
            row("A", "1", "Goldfields", "steamer", 1897, 1100),
            row("B", "2", "Gold Fields East", "steamer", 1897, 1100),
        ]
        self.assertEqual(find_identity_pairs(rows), [])

    def test_different_compounds_do_not_join(self):
        rows = [
            row("A", "1", "Goldfields", "steamer", 1897, 1100),
            row("B", "2", "Gold Field", "steamer", 1897, 1100),
        ]
        self.assertEqual(find_identity_pairs(rows), [])

    def test_short_initials_are_not_glued(self):
        rows = [
            row("A", "1", "ab", "steamer", 1897, 1100),
            row("B", "2", "a b", "steamer", 1897, 1100),
        ]
        self.assertEqual(find_identity_pairs(rows), [])


if __name__ == "__main__":
    unittest.main()
