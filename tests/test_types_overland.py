"""Tests for the overland-expedition type plugin (P4, sixth type).

The synthetic fixture ``cases/007-synthetic-overland-expedition`` runs
through the generic kernel into a temporary output directory. The camp
relic is placed on the 241.3 km route 120.6 km from the last-known
position and 0.3 km off it, the off-route relic is 182.2 km away and
60.3 km off route, and the distant relic is 528.4 km away - beyond the
75.0 km the party could cover by its find date - so the ranking and the
elimination rule are checkable.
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

CASE_NAME = "007-synthetic-overland-expedition"
CASE_DIR = ROOT / "cases" / CASE_NAME
EXPECTED_OUTPUTS = (
    "results/ranked.csv",
    "results/ranked.md",
    "results/reconstruction.json",
    "figures/007-synthetic-overland-expedition_map.svg",
)


def _read_ranked(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _copy_fixture(tmp: str) -> Path:
    case_dir = Path(tmp) / CASE_NAME
    shutil.copytree(CASE_DIR, case_dir)
    return case_dir


def _rewrite_finds(case_dir: Path, mutate) -> None:
    finds_path = case_dir / "inputs" / "finds.csv"
    with finds_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        rows = list(reader)
    mutate(rows)
    with finds_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class OverlandFixtureRunTests(unittest.TestCase):
    def test_fixture_runs_and_ranks_on_route_find_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main([CASE_NAME, "--output-dir", tmp])
            self.assertEqual(code, 0, out.getvalue())
            for relative in EXPECTED_OUTPUTS:
                self.assertTrue(
                    (Path(tmp) / relative).is_file(), f"missing {relative}"
                )
            ranked = _read_ranked(Path(tmp) / "results" / "ranked.csv")
            self.assertEqual(len(ranked), 3)
            self.assertEqual(ranked[0]["find_id"], "FIND-001")
            self.assertEqual(ranked[0]["rank"], "1")
            self.assertEqual(ranked[0]["eliminated"], "no")
            self.assertLess(float(ranked[0]["perp_route_km"]), 1.0)
            off_route = ranked[1]
            self.assertEqual(off_route["find_id"], "FIND-002")
            self.assertEqual(off_route["rank"], "2")
            self.assertEqual(off_route["eliminated"], "no")
            self.assertGreater(float(off_route["perp_route_km"]), 50.0)
            far = ranked[-1]
            self.assertEqual(far["find_id"], "FIND-003")
            self.assertEqual(far["eliminated"], "yes")
            self.assertEqual(
                far["elimination_reason"],
                "beyond reachable distance by find date",
            )
            self.assertEqual(far["rank"], "3")
            self.assertGreater(float(far["dist_lastknown_km"]), 75.0)

    def test_reconstruction_is_public_safe_and_ranked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_main([CASE_NAME, "--output-dir", tmp]), 0)
            report = json.loads(
                (Path(tmp) / "results" / "reconstruction.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertTrue(report["synthetic"])
            self.assertEqual(report["case_id"], CASE_NAME)
            self.assertEqual(len(report["route_points"]), 4)
            self.assertEqual(report["movement"]["reach_by_search_date_km"], 350.0)
            self.assertEqual(
                [item["rank"] for item in report["finds"]], [1, 2, 3]
            )
            far = report["finds"][-1]
            self.assertTrue(far["eliminated"])
            self.assertEqual(far["reachable_km"], 75.0)


class OverlandInputRejectionTests(unittest.TestCase):
    def test_candidate_decimals_clamped_to_model_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)
            cfg_path = case_dir / "case-config.json"
            config = json.loads(cfg_path.read_text(encoding="utf-8"))
            config["public_precision"] = {
                "model_decimals": 1,
                "candidate_decimals": 3,
            }
            cfg_path.write_text(json.dumps(config), encoding="utf-8")
            out_dir = Path(tmp) / "out"
            with redirect_stdout(io.StringIO()):
                code = run_main([str(case_dir), "--output-dir", str(out_dir)])
            self.assertEqual(code, 0)
            ranked = _read_ranked(out_dir / "results" / "ranked.csv")
            for row in ranked:
                for key in ("public_lat", "public_lon"):
                    self.assertLessEqual(len(row[key].split(".")[1]), 1, row)
            report = json.loads(
                (out_dir / "results" / "reconstruction.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(
                report["finds"][0]["public_lat"], float(ranked[0]["public_lat"])
            )
            self.assertIn("overshoot_km", ranked[0])

    def test_find_date_before_last_known_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)
            _rewrite_finds(
                case_dir, lambda rows: rows[0].update({"date_found": "1935-05-30"})
            )
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("before last_known", err.getvalue())

    def test_duplicate_find_id_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)
            _rewrite_finds(
                case_dir, lambda rows: rows[1].update({"find_id": rows[0]["find_id"]})
            )
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("duplicate find_id", err.getvalue())


if __name__ == "__main__":
    unittest.main()
