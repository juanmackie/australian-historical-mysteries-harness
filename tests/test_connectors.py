"""Tests for the archive/data connectors and their explicit stubs."""

import csv
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.connectors.ausseabed_import import (  # noqa: E402
    download_survey_stub,
    parse_survey_metadata_csv,
    summarise_surveys,
)
from src.connectors.shipwreck_register_import import (  # noqa: E402
    CANDIDATE_FIELDS,
    normalise_register_csv,
    parse_coordinate,
)
from src.connectors.trove_stub import (  # noqa: E402
    LiveApiNotImplemented,
    MissingCredentials,
    TroveQuery,
    search,
    trove_api_key,
)
from src.connectors.weather_import import (  # noqa: E402
    fetch_bom_stub,
    normalise_bom_observations,
    normalise_reanalysis_components,
)


class TroveTests(unittest.TestCase):
    def test_query_builder(self):
        query = TroveQuery(("Marrabool", "wreck"), date_from="1911-01-01", date_to="1911-12-31")
        self.assertEqual(query.q, "Marrabool wreck")
        params = query.params()
        self.assertEqual(params["zone"], "newspaper")
        self.assertIn("q", params)
        self.assertTrue(query.plan().startswith("# Trove search plan"))

    def test_env_file_is_read_without_echoing_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("TROVE_API_KEY=secret-value\n")
            self.assertEqual(trove_api_key(env), "secret-value")

    def test_search_without_key_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(MissingCredentials):
                search(TroveQuery(("test",)), env_path=Path(tmp) / ".env")

    def test_search_with_key_is_still_an_explicit_stub(self):
        with self.assertRaises(LiveApiNotImplemented):
            search(TroveQuery(("test",)), api_key="not-a-real-key")


class RegisterImportTests(unittest.TestCase):
    def test_parse_decimal_and_dms(self):
        self.assertAlmostEqual(parse_coordinate("-33.8688", "lat"), -33.8688)
        self.assertAlmostEqual(parse_coordinate("33 51 30 S", "lat"), -33.8583, places=4)
        self.assertAlmostEqual(parse_coordinate("151°12'00\"E", "lon"), 151.2)

    def test_invalid_coordinate_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_coordinate("not a coordinate", "lat")

    def test_public_output_never_contains_precise_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            input_path = directory / "register.csv"
            with input_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["name", "lat", "lon", "date", "type"])
                writer.writerow(["SYNTHETIC wreck", "-33.123456", "151.987654", "1910", "barque"])
            public_path = directory / "candidates.csv"
            private_path = directory / "private.csv"
            rows = normalise_register_csv(
                input_path, "999-test", public_path, private_path, source_prefix="SYN"
            )
            self.assertEqual(rows[0]["position_lat"], "")
            self.assertEqual(rows[0]["position_lon"], "")
            self.assertEqual(rows[0]["public_lat"], "-33.1")
            public_text = public_path.read_text()
            self.assertNotIn("33.123456", public_text)
            self.assertIn("33.123456", private_path.read_text())
            with public_path.open(newline="", encoding="utf-8") as handle:
                self.assertEqual(tuple(csv.DictReader(handle).fieldnames), CANDIDATE_FIELDS)

    def test_missing_position_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "register.csv"
            input_path.write_text("name,lat,lon\nSYNTHETIC,,\n")
            with self.assertRaises(ValueError):
                normalise_register_csv(input_path, "999-test", Path(tmp) / "out.csv")


class WeatherImportTests(unittest.TestCase):
    def test_bom_kmh_converted_to_ms(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "bom.csv"
            source.write_text(
                "Date/Time,Wind speed (km/h),Wind direction (deg true)\n"
                "1911-06-14T00:00:00,36,270\n"
            )
            rows = normalise_bom_observations(source, Path(tmp) / "environment.csv")
            self.assertAlmostEqual(float(rows[0]["wind_speed_ms"]), 10.0)
            self.assertEqual(rows[0]["wind_from_deg"], "270")

    def test_reanalysis_components_convert_to_from_direction(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "reanalysis.csv"
            source.write_text("time,u10,v10\n1911-06-14T00:00:00,10,0\n")
            rows = normalise_reanalysis_components(source, Path(tmp) / "environment.csv")
            self.assertAlmostEqual(float(rows[0]["wind_speed_ms"]), 10.0)
            self.assertAlmostEqual(float(rows[0]["wind_from_deg"]), 270.0)

    def test_live_fetch_is_a_stub(self):
        with self.assertRaises(NotImplementedError):
            fetch_bom_stub("station-id")


class AusSeabedTests(unittest.TestCase):
    def test_metadata_parsing_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "surveys.csv"
            source.write_text(
                "survey_id,title,state,data_type,resolution\n"
                "SYN-1,SYNTHETIC survey,VIC,multibeam,5\n"
                "SYN-2,SYNTHETIC survey,VIC,bathymetry,10\n"
            )
            surveys = parse_survey_metadata_csv(source)
            self.assertEqual(len(surveys), 2)
            self.assertEqual(surveys[0].region, "VIC")
            summary = summarise_surveys(surveys)
            self.assertEqual(summary["count"], 2)
            self.assertEqual(summary["regions"], {"VIC": 2})

    def test_download_is_a_stub(self):
        with self.assertRaises(NotImplementedError):
            download_survey_stub("SYN-1")


if __name__ == "__main__":
    unittest.main()
