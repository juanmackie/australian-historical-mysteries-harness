"""Tests for the drift-reconstruction type plugin (P4, second type).

The synthetic fixture ``cases/002-synthetic-drift-reconstruction`` runs
through the generic kernel into a temporary output directory. Its near
sighting is placed 2 km from the modelled track, the moderate one 18 km
and the far one 45 km, so the ranking is checkable. A sighting time
outside the environment window must be rejected with exit 2, not
clipped.
"""

import csv
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.run import main as run_main  # noqa: E402

CASE_NAME = "002-synthetic-drift-reconstruction"
CASE_DIR = ROOT / "cases" / CASE_NAME
EXPECTED_OUTPUTS = (
    "results/drift_track.csv",
    "results/drift_sensitivity.csv",
    "results/sightings_ranked.csv",
    "results/sightings_ranked.md",
    "results/drift_report.json",
    "figures/002-synthetic-drift-reconstruction_map.svg",
)


def _read_ranked(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class DriftFixtureRunTests(unittest.TestCase):
    def test_fixture_runs_and_ranks_near_sighting_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main([CASE_NAME, "--output-dir", tmp])
            self.assertEqual(code, 0, out.getvalue())
            for relative in EXPECTED_OUTPUTS:
                self.assertTrue(
                    (Path(tmp) / relative).is_file(), f"missing {relative}"
                )
            ranked = _read_ranked(Path(tmp) / "results" / "sightings_ranked.csv")
            self.assertEqual(len(ranked), 3)
            self.assertEqual(ranked[0]["sighting_id"], "SIGHT-D002")
            self.assertEqual(ranked[0]["rank"], "1")
            misses = {
                row["sighting_id"]: float(row["miss_km"]) for row in ranked
            }
            self.assertLess(misses["SIGHT-D002"], misses["SIGHT-D001"])
            self.assertLess(misses["SIGHT-D001"], misses["SIGHT-D003"])
            self.assertLess(misses["SIGHT-D002"], 5.0)
            self.assertGreater(misses["SIGHT-D003"], 40.0)

    def test_report_is_public_safe_and_ranked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    run_main([CASE_NAME, "--output-dir", tmp]), 0
                )
            report = json.loads(
                (Path(tmp) / "results" / "drift_report.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertTrue(report["synthetic"])
            self.assertEqual(report["case_id"], CASE_NAME)
            self.assertEqual(
                [item["rank"] for item in report["sightings"]], [1, 2, 3]
            )
            self.assertGreater(report["total_distance_km"], 0.0)


class DriftConfigRejectionTests(unittest.TestCase):
    def test_sighting_after_environment_window_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / CASE_NAME
            shutil.copytree(CASE_DIR, case_dir)
            sightings_path = case_dir / "inputs" / "sightings.csv"
            with sightings_path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                fieldnames = reader.fieldnames
                rows = list(reader)
            rows[0]["time"] = "2024-03-05T00:00:00"  # after the last sample
            with sightings_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("outside", err.getvalue())


if __name__ == "__main__":
    unittest.main()
