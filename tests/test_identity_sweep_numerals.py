"""Tests for numeral canonicalization in name tokens.

Registers write the same number three ways: digits, spelled words and
roman numerals. Canonicalizing the token avoids a false difference; it
must not rewrite ordinary name words or single-letter initials.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.identity_sweep import (  # noqa: E402
    _name_tokens,
    find_identity_pairs,
    name_similarity,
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


class NumeralTokenTests(unittest.TestCase):
    def test_spelled_cardinal_becomes_digits(self):
        self.assertEqual(_name_tokens("Swan Twelve"), frozenset({"swan", "12"}))

    def test_tens_and_unit_merge_into_one_token(self):
        self.assertEqual(_name_tokens("Alert Forty Seven"), frozenset({"alert", "47"}))

    def test_roman_numeral_becomes_digits(self):
        self.assertEqual(_name_tokens("Queenscliff IX"), frozenset({"queenscliff", "9"}))

    def test_teens_are_canonicalized(self):
        self.assertEqual(_name_tokens("Kestrel Nineteen"), frozenset({"kestrel", "19"}))

    def test_single_letter_roman_is_left_alone(self):
        # "V" is a plausible initial, so it is not read as a number.
        self.assertEqual(_name_tokens("Lady V"), frozenset({"lady", "v"}))

    def test_ordinary_words_are_untouched(self):
        self.assertEqual(_name_tokens("Onefold Bay"), frozenset({"onefold", "bay"}))
        self.assertEqual(_name_tokens("Iron Crown"), frozenset({"iron", "crown"}))


class NumeralPairTests(unittest.TestCase):
    def test_digits_and_words_pair(self):
        pairs = find_identity_pairs(
            [
                row("A", "1", "Alert 47", "steamer", 1902, 780),
                row("B", "2", "Alert Forty Seven", "steamer", 1902, 780),
            ]
        )
        self.assertEqual(len(pairs), 1)
        self.assertAlmostEqual(pairs[0].name_similarity, 1.0)

    def test_roman_and_word_pair(self):
        pairs = find_identity_pairs(
            [
                row("A", "1", "Queenscliff IX", "ketch", 1889, 58),
                row("B", "2", "Queenscliff Nine", "ketch", 1889, 58),
            ]
        )
        self.assertEqual(len(pairs), 1)

    def test_two_numbers_still_differ(self):
        self.assertLess(name_similarity("Alert 47", "Alert 74"), 0.8)
        self.assertEqual(
            find_identity_pairs(
                [
                    row("A", "1", "Alert 47", "steamer", 1902, 780),
                    row("B", "2", "Alert 74", "steamer", 1902, 780),
                ]
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
