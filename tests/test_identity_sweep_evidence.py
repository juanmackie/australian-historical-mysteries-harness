"""Tests for the two-field evidence veto.

A contradiction is normally reported, not acted on: registers copy rows
with a stale year or a wrong tonnage. The veto only fires when two
fields with unambiguous scales disagree at once -- a sailing vessel
against a steamer, with tonnages apart by a factor of two or more.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.identity_sweep import (  # noqa: E402
    SEVERE_TONNAGE_RATIO,
    find_identity_pairs,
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


class EvidenceVetoTests(unittest.TestCase):
    def test_type_and_tonnage_together_veto_the_pair(self):
        rows = [
            row("A", "1", "Redwater", "steamer", None, 60),
            row("B", "2", "Redwater", "barque", 1901, 900),
        ]
        self.assertEqual(find_identity_pairs(rows), [])

    def test_one_type_contradiction_is_still_reported(self):
        rows = [
            row("A", "1", "Iron Crown", "barque", 1942, 1000),
            row("B", "2", "Iron Crown", "steamer", 1942, 1000),
        ]
        pairs = find_identity_pairs(rows)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].contradictions, ("type: barque vs steamer",))

    def test_one_tonnage_contradiction_is_still_reported(self):
        rows = [
            row("A", "1", "Iron Crown", "steamer", 1905, 900),
            row("B", "2", "Iron Crown", "steamer", 1911, 1500),
        ]
        pairs = find_identity_pairs(rows)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(
            pairs[0].contradictions,
            ("year: 1905 vs 1911", "tonnage: 900 vs 1500"),
        )

    def test_type_contradiction_with_a_compatible_tonnage_is_kept(self):
        rows = [
            row("A", "1", "Iron Duke", "barque", 1900, 400),
            row("B", "2", "Iron  Duke", "steamer", 1900, 420),
        ]
        pairs = find_identity_pairs(rows)
        self.assertEqual(len(pairs), 1)
        self.assertIn("tonnage", pairs[0].agreements)

    def test_tonnage_only_known_on_one_side_does_not_veto(self):
        rows = [
            row("A", "1", "Flint Shoal", "steamer", 1900, None),
            row("B", "2", "Flint Shoal", "barque", 1909, 320),
        ]
        pairs = find_identity_pairs(rows)
        self.assertEqual(len(pairs), 1)
        self.assertNotIn("tonnage", pairs[0].agreements)

    def test_threshold_is_documented(self):
        self.assertEqual(SEVERE_TONNAGE_RATIO, 2.0)


if __name__ == "__main__":
    unittest.main()
