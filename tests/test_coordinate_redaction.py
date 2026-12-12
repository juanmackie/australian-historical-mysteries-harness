"""Tests for coordinate redaction and public GeoJSON export."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.geo_output import (  # noqa: E402
    MapPoint,
    PublicCoordinateError,
    assert_public_safe,
    decimal_places,
    point_feature,
    public_candidate_rows,
    redact_latlon,
    uncertainty_circle,
    write_public_geojson,
    write_svg_map,
)


class RoundingTests(unittest.TestCase):
    def test_redact_latlon_rounds_to_two_places(self):
        self.assertEqual(redact_latlon(-33.123456, 151.987654), (-33.12, 151.99))

    def test_sensitive_rounding_is_coarser(self):
        self.assertEqual(redact_latlon(-33.123456, 151.987654, decimals=1), (-33.1, 152.0))

    def test_decimal_places(self):
        self.assertEqual(decimal_places(151.0), 1)
        self.assertEqual(decimal_places(151.1234), 4)
        self.assertEqual(decimal_places(151), 0)


class PublicSafetyTests(unittest.TestCase):
    def test_rounded_payload_passes(self):
        assert_public_safe(
            {"features": [{"geometry": {"coordinates": [151.99, -33.12]}}]}
        )

    def test_precise_coordinate_is_rejected(self):
        with self.assertRaises(PublicCoordinateError):
            assert_public_safe({"center_lat": -33.1234})

    def test_forbidden_precise_field_is_rejected(self):
        with self.assertRaises(PublicCoordinateError):
            assert_public_safe({"position_lat": -33.12, "position_lon": 151.99})

    def test_non_coordinate_keys_are_not_false_positives(self):
        assert_public_safe({"plate": "ABC-123", "template": 1.234567, "relation": "x"})

    def test_nested_coordinates_are_checked(self):
        with self.assertRaises(PublicCoordinateError):
            assert_public_safe({"a": [{"b": {"longitude": 151.12345}}]})


class GeoJSONTests(unittest.TestCase):
    def test_point_feature_rounds_coordinates(self):
        feature = point_feature(-33.123456, 151.987654, {"candidate_id": "SYN-1"})
        self.assertEqual(feature["geometry"]["coordinates"], [151.99, -33.12])

    def test_public_geojson_write_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "public.geojson"
            payload = {
                "type": "FeatureCollection",
                "features": [point_feature(-33.12, 151.99, {"candidate_id": "SYN-1"})],
            }
            write_public_geojson(path, payload)
            self.assertEqual(json.loads(path.read_text()), payload)

    def test_public_geojson_rejects_precise_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PublicCoordinateError):
                write_public_geojson(
                    Path(tmp) / "bad.geojson",
                    {"type": "Feature", "properties": {"position_lat": -33.1}},
                )

    def test_uncertainty_circle_is_closed_and_rounded(self):
        ring = uncertainty_circle(-33.0, 151.0, 5.0, points=16)
        self.assertEqual(ring[0], ring[-1])
        for lon, lat in ring:
            self.assertLessEqual(decimal_places(lon), 2)
            self.assertLessEqual(decimal_places(lat), 2)


class CandidateExportTests(unittest.TestCase):
    def test_precise_fields_are_dropped(self):
        rows = public_candidate_rows(
            [
                {
                    "candidate_id": "SYN-1",
                    "candidate_name_if_any": "SYNTHETIC site",
                    "date_event": "1910",
                    "type_or_rig": "barque",
                    "position_lat": -33.123456,
                    "position_lon": 151.987654,
                    "source_ids": "SRC-1",
                }
            ]
        )
        self.assertNotIn("position_lat", rows[0])
        self.assertNotIn("position_lon", rows[0])
        self.assertEqual(rows[0]["public_lat"], -33.1)
        self.assertEqual(rows[0]["public_lon"], 152.0)


class MapTests(unittest.TestCase):
    def test_svg_map_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "map.svg"
            write_svg_map(
                path,
                title="SYNTHETIC map",
                subtitle="SYNTHETIC - NOT A REAL CLAIM",
                center_lat=-33.0,
                center_lon=151.0,
                extent_km=40,
                points=[MapPoint(-33.0, 151.0, "Cape Fictitious", "reference")],
            )
            content = path.read_text()
            self.assertIn("<svg", content)
            self.assertIn("Cape Fictitious", content)


if __name__ == "__main__":
    unittest.main()
