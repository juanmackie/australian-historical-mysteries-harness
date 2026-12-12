"""Tests for the offline register harvester (synthetic rows only).

Every register row here is invented to exercise header aliases and parsing;
no real vessel data is used. Real register schemas are unverified offline,
so these tests prove the documented alias tables, not any particular export.
"""

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.harvest import (  # noqa: E402
    HarvestResult,
    harvest_rows,
    load_harvest_csv,
    main,
    parse_tonnage,
    parse_year,
)
from src.identity_sweep import find_identity_pairs  # noqa: E402


class ParseYearTests(unittest.TestCase):
    def test_numeric_years(self):
        self.assertEqual(parse_year(1942), 1942)
        self.assertEqual(parse_year(1942.0), 1942)
        self.assertEqual(parse_year("1911"), 1911)

    def test_numeric_rejects_non_years(self):
        self.assertIsNone(parse_year(1942.5))
        self.assertIsNone(parse_year(42))
        self.assertIsNone(parse_year(9999))
        self.assertIsNone(parse_year(float("nan")))
        self.assertIsNone(parse_year(True))
        self.assertIsNone(parse_year(None))

    def test_text_extraction(self):
        self.assertEqual(parse_year("4 June 1942"), 1942)
        self.assertEqual(parse_year("1942-06-04"), 1942)
        self.assertEqual(parse_year("c.1911"), 1911)
        self.assertEqual(parse_year("lost about 1905, reported 1908"), 1905)

    def test_text_without_year(self):
        self.assertIsNone(parse_year("unknown"))
        self.assertIsNone(parse_year(""))
        self.assertIsNone(parse_year("no date"))
        self.assertIsNone(parse_year("42"))
        self.assertIsNone(parse_year("12345"))

    def test_out_of_range_digits_are_skipped(self):
        # The first standalone 4-digit run is out of range, the next is a year.
        self.assertEqual(parse_year("9999 then 1942"), 1942)


class ParseTonnageTests(unittest.TestCase):
    def test_numeric_tonnage(self):
        self.assertEqual(parse_tonnage(950), 950.0)
        self.assertEqual(parse_tonnage(950.5), 950.5)

    def test_numeric_rejects_non_tonnage(self):
        self.assertIsNone(parse_tonnage(0))
        self.assertIsNone(parse_tonnage(-5))
        self.assertIsNone(parse_tonnage(float("inf")))
        self.assertIsNone(parse_tonnage(True))
        self.assertIsNone(parse_tonnage(None))

    def test_text_extraction(self):
        self.assertEqual(parse_tonnage("3,353 tons"), 3353.0)
        self.assertEqual(parse_tonnage("950 tons"), 950.0)
        self.assertEqual(parse_tonnage("1,234.5 gross"), 1234.5)

    def test_range_takes_first_number_as_documented(self):
        self.assertEqual(parse_tonnage("900-950"), 900.0)

    def test_text_without_tonnage(self):
        self.assertIsNone(parse_tonnage("unknown"))
        self.assertIsNone(parse_tonnage(""))
        self.assertIsNone(parse_tonnage("0 tons"))
        self.assertIsNone(parse_tonnage("-5 tons"))


class HarvestRowsTests(unittest.TestCase):
    def test_auchd_style_headers(self):
        rows = [
            {
                "Vessel Name": "SS Iron Crown",
                "Site ID": "A-1",
                "Type or Rig": "steamer",
                "Year Lost": "4 June 1942",
                "Tonnage": "3,353 tons",
            }
        ]
        result = harvest_rows(rows, "AUCHD")
        self.assertEqual(
            result.records,
            [
                {
                    "source": "AUCHD",
                    "entry_id": "A-1",
                    "vessel_name": "SS Iron Crown",
                    "vessel_type": "steamer",
                    "year": 1942,
                    "tonnage": 3353.0,
                }
            ],
        )
        self.assertEqual(result.skipped, [])
        self.assertEqual(result.generated_ids, 0)

    def test_data_sa_style_headers(self):
        rows = [
            {
                "ship_name": "Ruby",
                "record_id": "SA-7",
                "rig": "schooner",
                "loss_date": "c.1911",
                "gross_tonnage": "950 tons",
            }
        ]
        result = harvest_rows(rows, "DATA-SA")
        self.assertEqual(len(result.records), 1)
        record = result.records[0]
        self.assertEqual(record["source"], "DATA-SA")
        self.assertEqual(record["entry_id"], "SA-7")
        self.assertEqual(record["vessel_name"], "Ruby")
        self.assertEqual(record["vessel_type"], "schooner")
        self.assertEqual(record["year"], 1911)
        self.assertEqual(record["tonnage"], 950.0)

    def test_headers_match_case_and_punctuation_insensitively(self):
        rows = [
            {
                "VESSEL-NAME": "Cerberus",
                "site.id": "VHR-42",
                "TYPE": "monitor",
                "Year-Lost": 1926,
                "TONS": 3340,
            }
        ]
        record = harvest_rows(rows, "VIC").records[0]
        self.assertEqual(record["entry_id"], "VHR-42")
        self.assertEqual(record["vessel_type"], "monitor")
        self.assertEqual(record["year"], 1926)
        self.assertEqual(record["tonnage"], 3340.0)

    def test_alias_preference_order(self):
        # vessel_name outranks name; site_id outranks record_id.
        rows = [
            {
                "name": "Low priority",
                "vessel_name": "High priority",
                "record_id": "R-1",
                "site_id": "S-1",
            }
        ]
        record = harvest_rows(rows, "REG").records[0]
        self.assertEqual(record["vessel_name"], "High priority")
        self.assertEqual(record["entry_id"], "S-1")

    def test_missing_name_is_skipped_with_reason(self):
        rows = [{"Site ID": "X-1", "Year": 1900}, {"Vessel Name": "Ruby"}]
        result = harvest_rows(rows, "REG")
        self.assertEqual(len(result.records), 1)
        self.assertEqual(
            result.skipped,
            [{"row": 1, "reason": "no vessel name", "entry_id": "X-1"}],
        )

    def test_missing_entry_id_uses_row_index_and_counts(self):
        rows = [{"Vessel Name": "Ruby"}, {"Vessel Name": "Opal"}]
        result = harvest_rows(rows, "REG")
        self.assertEqual([r["entry_id"] for r in result.records], ["row-1", "row-2"])
        self.assertEqual(result.generated_ids, 2)

    def test_generated_id_keeps_the_data_row_index(self):
        rows = [{"Year": 1900}, {"Vessel Name": "Opal"}]
        result = harvest_rows(rows, "REG")
        self.assertEqual(result.records[0]["entry_id"], "row-2")
        self.assertEqual(result.generated_ids, 1)

    def test_mixed_entry_ids(self):
        rows = [{"Vessel Name": "Ruby", "ID": "R-1"}, {"Vessel Name": "Opal"}]
        result = harvest_rows(rows, "REG")
        self.assertEqual([r["entry_id"] for r in result.records], ["R-1", "row-2"])
        self.assertEqual(result.generated_ids, 1)

    def test_vessel_type_defaults_to_empty_and_missing_values_are_none(self):
        record = harvest_rows([{"Name": "Ruby"}], "REG").records[0]
        self.assertEqual(record["vessel_type"], "")
        self.assertIsNone(record["year"])
        self.assertIsNone(record["tonnage"])

    def test_unmatched_headers_are_surfaced_not_silent(self):
        result = harvest_rows(
            [{"Vessel Name": "X", "Tonnage (grt)": "1200", "Year Lost (date)": 1900}],
            "SRC",
        )
        self.assertEqual(len(result.records), 1)
        self.assertIsNone(result.records[0]["tonnage"])
        self.assertIsNone(result.records[0]["year"])
        self.assertIn("tonnage_grt", result.unmatched_headers)
        self.assertIn("year_lost_date", result.unmatched_headers)
        self.assertNotIn("vessel_name", result.unmatched_headers)

    def test_parse_year_rejects_tonnage_and_decimal_text(self):
        self.assertIsNone(parse_year("1200 tons"))
        self.assertIsNone(parse_year("1942.5"))
        self.assertEqual(parse_year("4 June 1942"), 1942)

    def test_tonnage_separator_variants_are_first_number_only(self):
        self.assertEqual(parse_tonnage("3 353 tons"), 3.0)
        self.assertEqual(parse_tonnage("1.200,5"), 1.2)

    def test_id_prefix_avoids_cross_file_generated_id_collision(self):
        rows = [{"Vessel Name": "X"}]
        first = harvest_rows(rows, "AUCHD", id_prefix="a-")
        second = harvest_rows(rows, "AUCHD", id_prefix="b-")
        self.assertEqual(first.records[0]["entry_id"], "a-row-1")
        self.assertEqual(second.records[0]["entry_id"], "b-row-1")

    def test_empty_input(self):
        self.assertEqual(harvest_rows([], "REG"), HarvestResult([], [], 0))


class HarvestCsvTests(unittest.TestCase):
    def test_loads_utf8_bom_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "register.csv"
            path.write_text(
                "Vessel Name,Site ID,Year Lost\nSS Iron Crown,A-1,1942\n",
                encoding="utf-8-sig",
            )
            result = load_harvest_csv(path, "AUCHD")
        self.assertEqual(len(result.records), 1)
        self.assertEqual(result.records[0]["entry_id"], "A-1")
        self.assertEqual(result.records[0]["year"], 1942)

    def test_missing_file_raises(self):
        with self.assertRaises(OSError):
            load_harvest_csv("/nonexistent/register.csv", "AUCHD")


class EndToEndIdentitySweepTests(unittest.TestCase):
    def test_harvested_registers_produce_a_conflict_pair(self):
        auchd = harvest_rows(
            [
                {
                    "Vessel Name": "SS Iron Crown",
                    "Site ID": "A-1",
                    "Type or Rig": "steamer",
                    "Year Lost": 1905,
                    "Tonnage": "900 tons",
                }
            ],
            "AUCHD",
        )
        data_sa = harvest_rows(
            [
                {
                    "ship_name": "Iron Crown",
                    "record_id": "SA-7",
                    "rig": "steamer",
                    "loss_date": "1911",
                    "gross_tonnage": "1,500 tons",
                }
            ],
            "DATA-SA",
        )
        pairs = find_identity_pairs(auchd.records + data_sa.records)
        self.assertEqual(len(pairs), 1)
        pair = pairs[0]
        self.assertEqual((pair.source_a, pair.entry_a), ("AUCHD", "A-1"))
        self.assertEqual((pair.source_b, pair.entry_b), ("DATA-SA", "SA-7"))
        self.assertEqual(
            pair.contradictions, ("year: 1905 vs 1911", "tonnage: 900 vs 1500")
        )
        self.assertIn("name", pair.agreements)
        self.assertIn("type", pair.agreements)


class CliTests(unittest.TestCase):
    def _write_csv(self, directory: str) -> Path:
        path = Path(directory) / "register.csv"
        path.write_text(
            "Vessel Name,Site ID,Year Lost,Tonnage\n"
            "SS Iron Crown,A-1,1942,3353\n"
            "SS Cerberus,,1926,3340\n",
            encoding="utf-8",
        )
        return path

    def _run(self, argv):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_cli_writes_records_and_prints_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(tmp)
            out_path = Path(tmp) / "records.json"
            code, stdout, stderr = self._run(
                [str(csv_path), "--source", "AUCHD", "--out", str(out_path)]
            )
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            summary = json.loads(stdout)
            self.assertEqual(
                summary,
                {
                    "source": "AUCHD",
                    "records": 2,
                    "skipped": 0,
                    "generated_ids": 1,
                    "unmatched_headers": [],
                },
            )
            records = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(len(records), 2)
            self.assertEqual(records[1]["entry_id"], "row-2")

    def test_cli_without_out_prints_summary_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(tmp)
            code, stdout, _ = self._run([str(csv_path), "--source", "AUCHD"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["records"], 2)
        # Summary only: no records array is printed without --out.
        self.assertNotIn('"vessel_name"', stdout)

    def test_cli_missing_file_exits_2(self):
        code, stdout, stderr = self._run(
            ["/nonexistent/register.csv", "--source", "AUCHD"]
        )
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("error: cannot read", stderr)

    def test_cli_unwritable_out_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(tmp)
            code, _, stderr = self._run(
                [
                    str(csv_path),
                    "--source",
                    "AUCHD",
                    "--out",
                    str(Path(tmp) / "missing-dir" / "records.json"),
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("error: cannot write", stderr)


if __name__ == "__main__":
    unittest.main()
