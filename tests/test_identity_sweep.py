"""Tests for the cross-register identity sweep (synthetic rows only).

Measured name similarities (token-set Jaccard after normalization):

- "SS Iron Crown" vs "iron crown": both {iron, crown} -> 1.0
- "Iron Crown" vs "Iron Duke": 1 shared / 3 union -> 0.3333...
- "Iron Crown" vs "Iron Crown Wreck": 2 shared / 3 union -> 0.6666...

All rows are synthetic register entries; no real vessel data is used.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.identity_sweep import (  # noqa: E402
    IdentityPair,
    find_identity_pairs,
    name_similarity,
    normalize_vessel_name,
    sweep_summary,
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


class NormalizeVesselNameTests(unittest.TestCase):
    def test_case_and_prefix_variants(self):
        self.assertEqual(normalize_vessel_name("SS Iron Crown"), "iron crown")
        self.assertEqual(normalize_vessel_name("  iron   crown "), "iron crown")

    def test_dotted_and_repeated_prefixes(self):
        self.assertEqual(normalize_vessel_name("H.M.A.S. Sydney"), "sydney")
        self.assertEqual(normalize_vessel_name("HMAS Sydney"), "sydney")
        self.assertEqual(normalize_vessel_name("HMS HMS Victory"), "victory")

    def test_punctuation_is_a_token_boundary(self):
        self.assertEqual(normalize_vessel_name("Iron-Crown's Mate"), "iron crown s mate")

    def test_empty_inputs(self):
        self.assertEqual(normalize_vessel_name(""), "")
        self.assertEqual(normalize_vessel_name("   "), "")
        self.assertEqual(normalize_vessel_name(None), "")


class NameSimilarityTests(unittest.TestCase):
    def test_identical_after_normalization(self):
        self.assertAlmostEqual(name_similarity("SS Iron Crown", "iron crown"), 1.0)

    def test_order_insensitive(self):
        self.assertAlmostEqual(name_similarity("Iron Crown", "Crown Iron"), 1.0)

    def test_partial_overlap(self):
        # {iron, crown} vs {iron, duke}: 1 shared / 3 union.
        self.assertAlmostEqual(name_similarity("Iron Crown", "Iron Duke"), 1 / 3)
        # {iron, crown} vs {iron, crown, wreck}: 2 shared / 3 union.
        self.assertAlmostEqual(
            name_similarity("Iron Crown", "Iron Crown Wreck"), 2 / 3
        )

    def test_both_empty_is_zero_by_convention(self):
        self.assertEqual(name_similarity("", ""), 0.0)
        self.assertEqual(name_similarity(None, "  "), 0.0)


class FindIdentityPairsTests(unittest.TestCase):
    def test_conflicting_register_entries(self):
        rows = [
            row("AUCHD", "A-1", "SS Iron Crown", "steamer", "1905", "900"),
            row("VIC-REG", "V-7", "Iron Crown", "steamer", 1911, 1500),
        ]
        pairs = find_identity_pairs(rows)
        self.assertEqual(len(pairs), 1)
        pair = pairs[0]
        # Canonical order by (source, entry_id), not input order.
        self.assertEqual((pair.source_a, pair.entry_a), ("AUCHD", "A-1"))
        self.assertEqual((pair.source_b, pair.entry_b), ("VIC-REG", "V-7"))
        self.assertAlmostEqual(pair.name_similarity, 1.0)
        self.assertIn("name", pair.agreements)
        self.assertIn("type", pair.agreements)
        self.assertEqual(
            pair.contradictions,
            ("year: 1905 vs 1911", "tonnage: 900 vs 1500"),
        )
        self.assertNotIn("year", pair.agreements)
        self.assertNotIn("tonnage", pair.agreements)

    def test_prefix_variant_pairs(self):
        rows = [
            row("A", "1", "SS Iron Crown", year=1900),
            row("B", "2", "iron crown", year=1900),
        ]
        pairs = find_identity_pairs(rows)
        self.assertEqual(len(pairs), 1)
        self.assertAlmostEqual(pairs[0].name_similarity, 1.0)
        self.assertIn("year", pairs[0].agreements)

    def test_type_classes_match_scoring_sets(self):
        # Cross-check the locally mirrored type sets against scoring.py:
        # sailing words agree with 'barque'; steam/small/site words do not.
        from src import scoring

        def type_contradiction(word):
            rows = [
                row("A", "1", "Iron Crown", "barque", 1942, 1000),
                row("B", "2", "Iron Crown", word, 1942, 1000),
            ]
            pairs = find_identity_pairs(rows)
            self.assertEqual(len(pairs), 1, word)
            return any(c.startswith("type:") for c in pairs[0].contradictions)

        for word in sorted(scoring._SAILING):
            self.assertFalse(type_contradiction(word), word)
        for word in sorted(scoring._STEAM | scoring._SMALL_CRAFT | scoring._SITE):
            self.assertTrue(type_contradiction(word), word)

    def test_era_ruleout_skips_distant_years(self):
        rows = [
            row("A", "1", "Iron Crown", year=1850),
            row("B", "2", "Iron Crown", year=1911),
        ]
        self.assertEqual(find_identity_pairs(rows), [])

    def test_era_ruleout_boundary(self):
        # Exactly 25 years apart: still a candidate (with a year contradiction).
        boundary = find_identity_pairs(
            [row("A", "1", "Iron Crown", year=1886), row("B", "2", "Iron Crown", year=1911)]
        )
        self.assertEqual(len(boundary), 1)
        self.assertEqual(boundary[0].contradictions, ("year: 1886 vs 1911",))
        # 26 years apart: ruled out entirely.
        beyond = find_identity_pairs(
            [row("A", "1", "Iron Crown", year=1885), row("B", "2", "Iron Crown", year=1911)]
        )
        self.assertEqual(beyond, [])

    def test_different_names_never_pair(self):
        rows = [
            row("A", "1", "Iron Crown", year=1900),
            row("B", "2", "Cerberus", year=1900),
        ]
        self.assertEqual(find_identity_pairs(rows), [])

    def test_same_source_never_pairs(self):
        rows = [
            row("A", "1", "Iron Crown", year=1900),
            row("A", "2", "Iron Crown", year=1900),
        ]
        self.assertEqual(find_identity_pairs(rows), [])

    def test_type_class_conflict_is_flagged(self):
        pairs = find_identity_pairs(
            [
                row("A", "1", "Iron Crown", "barque"),
                row("B", "2", "Iron Crown", "steamer"),
            ]
        )
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].contradictions, ("type: barque vs steamer",))
        self.assertEqual(pairs[0].agreements, ("name",))

    def test_compatible_type_synonyms_agree(self):
        # barque and bark are both in the sailing class.
        pairs = find_identity_pairs(
            [
                row("A", "1", "Iron Crown", "barque"),
                row("B", "2", "Iron Crown", "bark"),
            ]
        )
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].contradictions, ())
        self.assertIn("type", pairs[0].agreements)

    def test_unknown_type_makes_no_type_claim(self):
        pairs = find_identity_pairs(
            [
                row("A", "1", "Iron Crown", "barque"),
                row("B", "2", "Iron Crown", "mystery"),
            ]
        )
        self.assertEqual(len(pairs), 1)
        self.assertNotIn("type", pairs[0].agreements)
        self.assertEqual(pairs[0].contradictions, ())

    def test_missing_or_unparseable_fields_make_no_claim(self):
        pairs = find_identity_pairs(
            [
                row("A", "1", "Iron Crown", year=None, tonnage="unknown"),
                row("B", "2", "Iron Crown", year="n/a", tonnage=None),
            ]
        )
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].agreements, ("name",))
        self.assertEqual(pairs[0].contradictions, ())

    def test_one_sided_year_makes_no_claim(self):
        pairs = find_identity_pairs(
            [
                row("A", "1", "Iron Crown", year=1905),
                row("B", "2", "Iron Crown", year=None),
            ]
        )
        self.assertEqual(len(pairs), 1)
        self.assertNotIn("year", pairs[0].agreements)
        self.assertEqual(pairs[0].contradictions, ())

    def test_name_threshold_boundary(self):
        rows = [
            row("A", "1", "Iron Crown"),
            row("B", "2", "Iron Crown Wreck"),
        ]
        # Measured similarity is exactly 2/3.
        self.assertEqual(find_identity_pairs(rows), [])
        pairs = find_identity_pairs(rows, name_threshold=2 / 3)
        self.assertEqual(len(pairs), 1)
        self.assertAlmostEqual(pairs[0].name_similarity, 2 / 3)

    def test_year_diff_boundary(self):
        within = find_identity_pairs(
            [row("A", "1", "Iron Crown", year=1905), row("B", "2", "Iron Crown", year=1907)]
        )
        self.assertIn("year", within[0].agreements)
        self.assertEqual(within[0].contradictions, ())
        beyond = find_identity_pairs(
            [row("A", "1", "Iron Crown", year=1905), row("B", "2", "Iron Crown", year=1908)]
        )
        self.assertEqual(beyond[0].contradictions, ("year: 1905 vs 1908",))

    def test_tonnage_ratio_boundary(self):
        # 720 / 600 == 1.2 exactly: within the default ratio, so agreement.
        within = find_identity_pairs(
            [row("A", "1", "Iron Crown", tonnage=600), row("B", "2", "Iron Crown", tonnage=720)]
        )
        self.assertIn("tonnage", within[0].agreements)
        self.assertEqual(within[0].contradictions, ())
        beyond = find_identity_pairs(
            [row("A", "1", "Iron Crown", tonnage=600), row("B", "2", "Iron Crown", tonnage=721)]
        )
        self.assertEqual(beyond[0].contradictions, ("tonnage: 600 vs 721",))

    def test_deterministic_under_shuffled_input(self):
        rows = [
            row("A", "1", "Iron Crown", "steamer", 1905, 900),
            row("B", "1", "Iron Crown", "steamer", 1911, 1500),
            row("C", "1", "SS Ruby", "schooner", 1900, 500),
            row("D", "1", "Ruby", "schooner", 1901, 510),
            row("E", "1", "Foo", "barque", 1880, 300),
            row("F", "1", "Foo", "barque", 1890, 310),
        ]
        expected = find_identity_pairs(rows)
        self.assertEqual(len(expected), 3)
        self.assertEqual(find_identity_pairs(list(reversed(rows))), expected)
        self.assertEqual(
            find_identity_pairs([rows[3], rows[0], rows[5], rows[2], rows[4], rows[1]]),
            expected,
        )

    def test_duplicate_entry_ids_are_deduped(self):
        rows = [
            row("A", "dup", "Iron Crown", year=1905, tonnage=900),
            row("A", "dup", "Iron Crown", year=1905, tonnage=9000),
            row("B", "1", "Iron Crown", year=1905, tonnage=900),
        ]
        pairs = find_identity_pairs(rows)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(
            (pairs[0].source_a, pairs[0].entry_a, pairs[0].source_b, pairs[0].entry_b),
            ("A", "dup", "B", "1"),
        )
        self.assertIn("tonnage", pairs[0].agreements)
        self.assertEqual(pairs[0].contradictions, ())

    def test_invalid_arguments_raise(self):
        with self.assertRaises(ValueError):
            find_identity_pairs([], name_threshold=-0.1)
        with self.assertRaises(ValueError):
            find_identity_pairs([], name_threshold=1.1)
        with self.assertRaises(ValueError):
            find_identity_pairs([], max_year_diff=-1)
        with self.assertRaises(ValueError):
            find_identity_pairs([], max_tonnage_ratio=0.9)


class SweepSummaryTests(unittest.TestCase):
    def test_counts(self):
        rows = [
            row("A", "1", "Iron Crown", "steamer", 1905, 900),
            row("B", "1", "Iron Crown", "steamer", 1911, 1500),
            row("C", "1", "SS Ruby", "schooner", 1900, 500),
            row("D", "1", "Ruby", "schooner", 1901, 510),
            row("E", "1", "Foo", "barque", 1880, 300),
            row("F", "1", "Foo", "barque", 1890, 310),
        ]
        pairs = find_identity_pairs(rows)
        self.assertEqual(
            sweep_summary(pairs),
            {
                "pairs": 3,
                "with_contradictions": 2,
                "by_contradiction_kind": {"tonnage": 1, "year": 2},
            },
        )

    def test_empty(self):
        self.assertEqual(
            sweep_summary([]),
            {"pairs": 0, "with_contradictions": 0, "by_contradiction_kind": {}},
        )

    def test_summary_accepts_any_iterable(self):
        pair = IdentityPair(
            "A", "1", "B", "2", 1.0,
            ("year: 1900 vs 1910", "year: 1901 vs 1912"),
            ("name",),
        )
        summary = sweep_summary(iter([pair]))
        self.assertEqual(summary["pairs"], 1)
        self.assertEqual(summary["by_contradiction_kind"], {"year": 2})


if __name__ == "__main__":
    unittest.main()
