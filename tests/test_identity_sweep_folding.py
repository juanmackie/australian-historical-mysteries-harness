"""Tests for the accent and transliteration folding in name normalization.

ASCII-only register forms of an accented name are the same name: the
folding exists so that ``Mæander`` and ``Maeander`` reach the same
comparison key instead of scoring zero. Letters that NFKD leaves atomic
are covered by the transliteration table; other scripts must survive
folding unchanged.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.identity_sweep import (  # noqa: E402
    fold_accents,
    name_similarity,
    normalize_vessel_name,
)


class FoldAccentsTests(unittest.TestCase):
    def test_combining_accents_are_dropped(self):
        self.assertEqual(fold_accents("D\u00fan Aengus"), "Dun Aengus")
        self.assertEqual(fold_accents("Orn\u00e9n"), "Ornen")

    def test_atomic_letters_are_transliterated(self):
        self.assertEqual(fold_accents("M\u00e6ander"), "Maeander")
        self.assertEqual(fold_accents("K\u00f8benhavn"), "Kobenhavn")
        self.assertEqual(fold_accents("Adler Stra\u00dfe"), "Adler Strasse")
        self.assertEqual(fold_accents("\u00d6rnen"), "Ornen")
        self.assertEqual(fold_accents("Th\u00f3rsd\u00f3ttir"), "Thorsdottir")

    def test_plain_text_is_unchanged(self):
        self.assertEqual(fold_accents("Iron Crown"), "Iron Crown")
        self.assertEqual(fold_accents(""), "")

    def test_other_scripts_are_not_emptied(self):
        self.assertEqual(fold_accents("\u0412\u043e\u0441\u0442\u043e\u043a"), "\u0412\u043e\u0441\u0442\u043e\u043a")


class NormalizeWithFoldingTests(unittest.TestCase):
    def test_accented_and_plain_forms_normalize_alike(self):
        self.assertEqual(
            normalize_vessel_name("M\u00e6ander"), normalize_vessel_name("Maeander")
        )
        self.assertEqual(
            normalize_vessel_name("SS K\u00f8benhavn"),
            normalize_vessel_name("Kobenhavn"),
        )

    def test_folded_names_are_identical_not_merely_similar(self):
        self.assertAlmostEqual(
            name_similarity("Adler Stra\u00dfe", "Adler Strasse"), 1.0
        )

    def test_existing_normalization_is_preserved(self):
        self.assertEqual(normalize_vessel_name("Iron-Crown's Mate"), "iron crown s mate")
        self.assertEqual(normalize_vessel_name("H.M.A.S. Sydney"), "sydney")


if __name__ == "__main__":
    unittest.main()
