"""Tests for transparent candidate scoring."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.navigation import destination_point  # noqa: E402
from src.scoring import (  # noqa: E402
    Candidate,
    EvidenceProfile,
    ScoreWeights,
    rank_candidates,
    score_candidate,
)

POSITION = (-33.10, 150.68)
PROFILE = EvidenceProfile(
    event_date="1911-06-14",
    vessel_type="barque",
    length_m=45.0,
    tonnage=900.0,
    cargo_terms=("wool",),
    materials=("copper",),
)


def candidate_at(distance_km: float, candidate_id: str = "synthetic-alpha", **overrides) -> Candidate:
    lat, lon = destination_point(POSITION[0], POSITION[1], 90.0, distance_km)
    values = dict(
        candidate_id=candidate_id,
        lat=lat,
        lon=lon,
        name="SYNTHETIC candidate (fictional)",
        event_date="1910",
        site_type="barque",
        length_m=48.0,
        tonnage=950.0,
        cargo="wool",
        materials=("copper",),
        source_ids=("SYNTH-REG-1",),
    )
    values.update(overrides)
    return Candidate(**values)


class DistanceTests(unittest.TestCase):
    def test_near_candidate_scores_higher_than_far(self):
        near = score_candidate(candidate_at(2.0), *POSITION, PROFILE)
        far = score_candidate(candidate_at(40.0, "synthetic-far"), *POSITION, PROFILE)
        self.assertGreater(near.component("distance").score, far.component("distance").score)
        self.assertGreater(near.total, far.total)


class DateTests(unittest.TestCase):
    def test_candidate_lost_after_target_is_eliminated(self):
        late = score_candidate(candidate_at(2.0, event_date="1913"), *POSITION, PROFILE)
        self.assertTrue(late.eliminated)
        self.assertIn("candidate_lost_after_target", [item.code for item in late.contradictions])

    def test_date_within_tolerance_scores_full(self):
        close = score_candidate(candidate_at(2.0, event_date="1911"), *POSITION, PROFILE)
        self.assertEqual(close.component("date").score, 1.0)


class BreakdownTests(unittest.TestCase):
    def test_components_sum_to_positive_total(self):
        result = score_candidate(candidate_at(4.0), *POSITION, PROFILE)
        self.assertAlmostEqual(
            sum(item.contribution for item in result.components), result.positive_total
        )

    def test_total_is_positive_minus_penalty(self):
        result = score_candidate(candidate_at(4.0, event_date="1915"), *POSITION, PROFILE)
        self.assertAlmostEqual(result.total, max(0.0, result.positive_total - result.penalty_total))

    def test_contradiction_reduces_total(self):
        clean = score_candidate(candidate_at(2.0), *POSITION, PROFILE)
        contradicted = score_candidate(candidate_at(2.0, event_date="1915"), *POSITION, PROFILE)
        self.assertGreater(contradicted.penalty_total, 0)
        self.assertLess(contradicted.total, clean.total)

    def test_unknown_fields_are_neutral_not_zero(self):
        unknown = score_candidate(
            candidate_at(2.0, event_date="", site_type="", length_m=None, tonnage=None, cargo="", materials=()),
            *POSITION,
            PROFILE,
        )
        self.assertEqual(unknown.component("date").score, 0.5)
        self.assertEqual(unknown.component("cargo").score, 0.5)

    def test_row_exposes_every_component(self):
        row = score_candidate(candidate_at(2.0), *POSITION, PROFILE).to_row()
        for name in ("distance", "date", "type_size", "cargo"):
            self.assertIn(f"{name}_score", row)
            self.assertIn(f"{name}_contribution", row)
        self.assertIn("breakdown", row)


class RankingTests(unittest.TestCase):
    def test_eliminated_candidates_rank_last(self):
        results = [
            score_candidate(candidate_at(2.0, "synthetic-alpha"), *POSITION, PROFILE),
            score_candidate(candidate_at(2.0, "synthetic-late", event_date="1913"), *POSITION, PROFILE),
            score_candidate(candidate_at(8.0, "synthetic-bravo", site_type="steamer", cargo="coal"), *POSITION, PROFILE),
        ]
        ranked = rank_candidates(results)
        self.assertEqual(ranked[-1].candidate_id, "synthetic-late")
        self.assertTrue(ranked[-1].eliminated)
        self.assertEqual([item.rank for item in ranked], [1, 2, 3])

    def test_ranking_is_deterministic_for_ties(self):
        weights = ScoreWeights()
        first = rank_candidates(
            [
                score_candidate(candidate_at(2.0, "b"), *POSITION, PROFILE, weights),
                score_candidate(candidate_at(2.0, "a"), *POSITION, PROFILE, weights),
            ]
        )
        second = rank_candidates(
            [
                score_candidate(candidate_at(2.0, "a"), *POSITION, PROFILE, weights),
                score_candidate(candidate_at(2.0, "b"), *POSITION, PROFILE, weights),
            ]
        )
        self.assertEqual([item.candidate_id for item in first], [item.candidate_id for item in second])


class MappingTests(unittest.TestCase):
    def test_candidate_from_csv_mapping(self):
        candidate = Candidate.from_mapping(
            {
                "candidate_id": "SYN-1",
                "candidate_name_if_any": "SYNTHETIC site",
                "type_or_rig": "barque",
                "date_event": "1910",
                "tonnage_or_size": "900 tons",
                "cargo_or_materials": "wool",
                "position_lat": "-33.1",
                "position_lon": "150.68",
                "source_ids": "SRC-1;SRC-2",
            }
        )
        self.assertEqual(candidate.tonnage, 900.0)
        self.assertEqual(candidate.source_ids, ("SRC-1", "SRC-2"))

    def test_missing_position_is_rejected(self):
        with self.assertRaises(ValueError):
            Candidate.from_mapping({"candidate_id": "SYN-2"})


if __name__ == "__main__":
    unittest.main()
