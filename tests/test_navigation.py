"""Tests for navigation primitives using a fictional, synthetic example."""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.navigation import (  # noqa: E402
    BearingDistance,
    CandidatePosition,
    Declination,
    GUFM1Model,
    ReferencePoint,
    compass_to_true,
    destination_point,
    haversine_km,
    initial_bearing_deg,
    nautical_miles_to_km,
    rank_candidates,
    reconstruct,
    true_to_compass,
)

# All place names and values below are fictional. They are not a real wreck claim.
CAPE_FICTITIOUS = ReferencePoint("Cape Fictitious (fictional)", -33.0, 151.0)
SYNTHETIC_DECLINATION = Declination(
    value_deg=8.5,
    uncertainty_deg=0.5,
    source="SYNTHETIC almanac note, invented for this test",
    date="1911-06-14",
    place="Cape Fictitious (fictional)",
)


class DeclinationTests(unittest.TestCase):
    def test_east_declination_is_added_to_magnetic_bearing(self):
        self.assertAlmostEqual(compass_to_true(245.0, SYNTHETIC_DECLINATION), 253.5)

    def test_west_declination_is_subtracted(self):
        west = Declination(-19.0, 0.5, "SYNTHETIC west value", "1917-02-07")
        self.assertAlmostEqual(compass_to_true(270.0, west), 251.0)
        self.assertAlmostEqual(true_to_compass(251.0, west), 270.0)

    def test_declination_requires_source_and_date(self):
        with self.assertRaises(ValueError):
            Declination(8.5, 0.5, "  ", "1911-06-14")
        with self.assertRaises(ValueError):
            Declination(8.5, 0.5, "SYNTHETIC", "")

    def test_negative_uncertainty_is_rejected(self):
        with self.assertRaises(ValueError):
            Declination(8.5, -0.1, "SYNTHETIC", "1911")


class GeometryTests(unittest.TestCase):
    def test_destination_east_along_equator(self):
        lat, lon = destination_point(0.0, 0.0, 90.0, 111.1949)
        self.assertAlmostEqual(lat, 0.0, places=6)
        self.assertAlmostEqual(lon, 1.0, places=4)

    def test_distance_and_bearing_round_trip(self):
        lat, lon = destination_point(-33.0, 151.0, 253.5, 33.336)
        self.assertAlmostEqual(haversine_km(-33.0, 151.0, lat, lon), 33.336, places=6)
        self.assertAlmostEqual(initial_bearing_deg(-33.0, 151.0, lat, lon), 253.5, places=4)

    def test_invalid_latitude_is_rejected(self):
        with self.assertRaises(ValueError):
            destination_point(-91.0, 0.0, 0.0, 1.0)

    def test_nautical_mile_conversion(self):
        self.assertAlmostEqual(nautical_miles_to_km(18), 33.336)


class ReconstructionTests(unittest.TestCase):
    def setUp(self):
        self.observation = BearingDistance(
            reference=CAPE_FICTITIOUS,
            bearing_deg=245.0,
            distance_km=nautical_miles_to_km(18),
            bearing_type="magnetic",
            bearing_uncertainty_deg=5.0,
            distance_uncertainty_km=0.9,
        )
        self.position = reconstruct(self.observation, SYNTHETIC_DECLINATION)

    def test_true_bearing_is_declination_corrected(self):
        self.assertAlmostEqual(self.position.true_bearing_deg, 253.5)

    def test_position_lies_at_stated_distance_and_bearing(self):
        self.assertAlmostEqual(
            haversine_km(
                CAPE_FICTITIOUS.lat,
                CAPE_FICTITIOUS.lon,
                self.position.lat,
                self.position.lon,
            ),
            self.observation.distance_km,
            places=6,
        )
        self.assertAlmostEqual(
            initial_bearing_deg(
                CAPE_FICTITIOUS.lat,
                CAPE_FICTITIOUS.lon,
                self.position.lat,
                self.position.lon,
            ),
            self.position.true_bearing_deg,
            places=4,
        )

    def test_uncertainty_radius_includes_bearing_arc_and_distance(self):
        expected = 0.9 + self.observation.distance_km * (5.5 * 3.141592653589793 / 180.0)
        self.assertAlmostEqual(self.position.uncertainty_radius_km, expected, places=6)

    def test_uncertainty_polygon_brackets_the_centre(self):
        lats = [point[0] for point in self.position.uncertainty_polygon]
        lons = [point[1] for point in self.position.uncertainty_polygon]
        self.assertGreater(len(self.position.uncertainty_polygon), 8)
        self.assertLessEqual(min(lats), self.position.lat)
        self.assertGreaterEqual(max(lats), self.position.lat)
        self.assertLessEqual(min(lons), self.position.lon)
        self.assertGreaterEqual(max(lons), self.position.lon)

    def test_magnetic_bearing_requires_declination(self):
        with self.assertRaises(ValueError):
            reconstruct(self.observation)

    def test_true_bearing_rejects_nonzero_declination(self):
        true_observation = BearingDistance(CAPE_FICTITIOUS, 253.5, 33.336, "true")
        with self.assertRaises(ValueError):
            reconstruct(true_observation, SYNTHETIC_DECLINATION)

    def test_true_bearing_without_declination_is_accepted(self):
        true_observation = BearingDistance(CAPE_FICTITIOUS, 253.5, 33.336, "true")
        self.assertAlmostEqual(reconstruct(true_observation).true_bearing_deg, 253.5)


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.observation = BearingDistance(
            reference=CAPE_FICTITIOUS,
            bearing_deg=245.0,
            distance_km=nautical_miles_to_km(18),
            bearing_type="magnetic",
        )
        self.position = reconstruct(self.observation, SYNTHETIC_DECLINATION)

    def test_candidates_are_ranked_by_distance(self):
        near = destination_point(
            self.position.lat, self.position.lon, 90.0, 2.0
        )
        far = destination_point(self.position.lat, self.position.lon, 90.0, 25.0)
        ranked = rank_candidates(
            self.position,
            [
                CandidatePosition("synthetic-far", far[0], far[1]),
                CandidatePosition("synthetic-near", near[0], near[1]),
            ],
            radius_km=5.0,
        )
        self.assertEqual([row.candidate_id for row in ranked], ["synthetic-near", "synthetic-far"])
        self.assertTrue(ranked[0].within_radius)
        self.assertFalse(ranked[1].within_radius)

    def test_ties_break_by_candidate_id(self):
        ranked = rank_candidates(
            self.position,
            [CandidatePosition("b", self.position.lat, self.position.lon),
             CandidatePosition("a", self.position.lat, self.position.lon)],
        )
        self.assertEqual([row.candidate_id for row in ranked], ["a", "b"])


class ModelInterfaceTests(unittest.TestCase):
    def test_gufm1_stub_never_invents_a_value(self):
        with self.assertRaises(NotImplementedError):
            GUFM1Model().declination(-33.0, 151.0, date(1911, 6, 14))


if __name__ == "__main__":
    unittest.main()
