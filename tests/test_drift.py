"""Tests for the drift interface and its sensitivity runs."""

import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.drift import (  # noqa: E402
    DriftParameters,
    EnvironmentSample,
    drift_geojson,
    fetch_reanalysis_stub,
    load_environment_csv,
    sensitivity_runs,
    simulate,
)
from src.geo_output import decimal_places  # noqa: E402
from src.navigation import haversine_km  # noqa: E402

START = (-33.0, 151.0)
T0 = datetime(1911, 6, 14, 0, 0)
T2 = T0 + timedelta(hours=2)


def constant_samples(wind_from=270.0, wind_speed=10.0, current_toward=None, current_speed=None):
    return [
        EnvironmentSample(T0, wind_speed, wind_from, current_speed, current_toward),
        EnvironmentSample(T2, wind_speed, wind_from, current_speed, current_toward),
    ]


class LoaderTests(unittest.TestCase):
    def test_aliases_are_normalised_and_rows_sorted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "environment.csv"
            path.write_text(
                "time,wind_speed,wind_direction,current_speed,current_direction\n"
                "1911-06-14T02:00:00,10,270,0.5,0\n"
                "1911-06-14T00:00:00,8,260,0.4,10\n"
            )
            samples = load_environment_csv(path)
            self.assertEqual([sample.time for sample in samples], [T0, T2])
            self.assertEqual(samples[0].wind_speed_ms, 8.0)
            self.assertEqual(samples[0].wind_from_deg, 260.0)
            self.assertEqual(samples[1].current_toward_deg, 0.0)

    def test_missing_time_column_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.csv"
            path.write_text("wind_speed_ms,wind_from_deg\n10,270\n")
            with self.assertRaises(ValueError):
                load_environment_csv(path)

    def test_invalid_direction_is_rejected(self):
        with self.assertRaises(ValueError):
            EnvironmentSample(T0, 10.0, 400.0)


class SimulationTests(unittest.TestCase):
    def test_wind_from_west_moves_east(self):
        result = simulate(*START, T0, constant_samples(), DriftParameters(leeway_fraction=0.03))
        self.assertGreater(result.endpoint_lon, START[1])
        self.assertAlmostEqual(result.endpoint_lat, START[0], places=3)
        self.assertAlmostEqual(result.total_distance_km, 0.3 * 3.6 * 2.0, places=4)
        self.assertAlmostEqual(
            haversine_km(START[0], START[1], result.endpoint_lat, result.endpoint_lon),
            result.total_distance_km,
            places=6,
        )

    def test_current_toward_north_moves_north(self):
        result = simulate(
            *START,
            T0,
            constant_samples(wind_speed=None, wind_from=None, current_toward=0.0, current_speed=0.5),
            DriftParameters(),
        )
        self.assertGreater(result.endpoint_lat, START[0])
        self.assertAlmostEqual(result.endpoint_lon, START[1], places=4)
        self.assertAlmostEqual(result.total_distance_km, 0.5 * 3.6 * 2.0, places=4)

    def test_empty_environment_is_rejected(self):
        with self.assertRaises(ValueError):
            simulate(*START, T0, [])


class SensitivityTests(unittest.TestCase):
    def test_endpoint_moves_when_inputs_change(self):
        result = sensitivity_runs(*START, T0, constant_samples())
        self.assertGreater(result.max_endpoint_separation_km, 0.0)
        self.assertTrue(any(run.parameter == "start_time" for run in result.runs))
        self.assertTrue(any(run.parameter == "wind_factor" for run in result.runs))
        self.assertTrue(any(run.parameter == "leeway_fraction" for run in result.runs))
        self.assertTrue(any(run.parameter == "start_position" for run in result.runs))
        min_lat, min_lon, max_lat, max_lon = result.endpoint_bbox
        self.assertLessEqual(min_lat, result.baseline_lat)
        self.assertGreaterEqual(max_lat, result.baseline_lat)
        self.assertLessEqual(min_lon, result.baseline_lon)
        self.assertGreaterEqual(max_lon, result.baseline_lon)


class GeoJSONTests(unittest.TestCase):
    def test_track_and_uncertainty_are_public_safe(self):
        result = simulate(*START, T0, constant_samples())
        payload = drift_geojson(result, uncertainty_radius_km=5.0)
        kinds = [feature["geometry"]["type"] for feature in payload["features"]]
        self.assertEqual(kinds, ["LineString", "Polygon"])
        for feature in payload["features"]:
            for coordinate in _walk_coordinates(feature["geometry"]):
                self.assertLessEqual(decimal_places(coordinate), 2)


class StubTests(unittest.TestCase):
    def test_reanalysis_stub_does_not_invent_weather(self):
        with self.assertRaises(NotImplementedError):
            fetch_reanalysis_stub("ERA5", 1911)


def _walk_coordinates(geometry):
    if geometry["type"] == "LineString":
        for lon, lat in geometry["coordinates"]:
            yield lon
            yield lat
    elif geometry["type"] == "Polygon":
        for ring in geometry["coordinates"]:
            for lon, lat in ring:
                yield lon
                yield lat


if __name__ == "__main__":
    unittest.main()
