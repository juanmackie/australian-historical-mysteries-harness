"""Tests for the aviation-loss type plugin (P4, third type).

The synthetic fixture ``cases/003-synthetic-aviation-loss`` runs through
the generic kernel into a temporary output directory. Its near candidate
is placed on the route 70 km from the last-known position, the mid one
55 km off route, and the far one 460 km away - beyond the 420 km
endurance range - so the ranking and the elimination rule are checkable.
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

from src.geo_output import decimal_places  # noqa: E402
from src.run import main as run_main  # noqa: E402
from src.types.aviation_loss import (  # noqa: E402
    AviationBreakdown,
    rank_candidates,
)

CASE_NAME = "003-synthetic-aviation-loss"
CASE_DIR = ROOT / "cases" / CASE_NAME
EXPECTED_OUTPUTS = (
    "results/ranked.csv",
    "results/ranked.md",
    "results/reconstruction.json",
    "figures/003-synthetic-aviation-loss_map.svg",
)


def _read_ranked(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _copy_fixture(tmp: str) -> Path:
    case_dir = Path(tmp) / CASE_NAME
    shutil.copytree(CASE_DIR, case_dir)
    return case_dir


class AviationFixtureRunTests(unittest.TestCase):
    def test_fixture_runs_and_ranks_near_candidate_first(self):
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
            self.assertEqual(ranked[0]["candidate_id"], "CAND-A001")
            self.assertEqual(ranked[0]["rank"], "1")
            self.assertEqual(ranked[0]["eliminated"], "no")
            far = ranked[-1]
            self.assertEqual(far["candidate_id"], "CAND-A003")
            self.assertEqual(far["eliminated"], "yes")
            self.assertEqual(far["elimination_reason"], "beyond endurance range")
            self.assertEqual(far["rank"], "3")
            self.assertGreater(float(far["dist_lastknown_km"]), 420.0)
            mid = next(row for row in ranked if row["candidate_id"] == "CAND-A002")
            self.assertAlmostEqual(float(mid["perp_corridor_km"]), 55.0, places=1)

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
            self.assertEqual(report["max_range_km"], 420.0)
            self.assertEqual(
                [item["rank"] for item in report["candidates"]], [1, 2, 3]
            )
            self.assertTrue(report["candidates"][-1]["eliminated"])


class AviationPrecisionTests(unittest.TestCase):
    def test_candidate_decimals_are_clamped_to_model_decimals(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)
            config_path = case_dir / "case-config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["public_precision"]["candidate_decimals"] = 1
            config_path.write_text(json.dumps(config), encoding="utf-8")

            out_dir = Path(tmp) / "out"
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main([str(case_dir), "--output-dir", str(out_dir)])
            self.assertEqual(code, 0, out.getvalue())

            ranked = _read_ranked(out_dir / "results" / "ranked.csv")
            for row in ranked:
                for field in ("public_lat", "public_lon"):
                    self.assertLessEqual(
                        decimal_places(float(row[field])), 1, (row["candidate_id"], field)
                    )
            report = json.loads(
                (out_dir / "results" / "reconstruction.json").read_text(
                    encoding="utf-8"
                )
            )
            for item in report["candidates"]:
                for field in ("public_lat", "public_lon"):
                    self.assertLessEqual(
                        decimal_places(float(item[field])), 1, (item["candidate_id"], field)
                    )
            self.assertIn(
                1,
                [
                    decimal_places(float(row["public_lat"]))
                    for row in ranked
                ],
            )


class AviationConfigRejectionTests(unittest.TestCase):
    def test_missing_route_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)
            config_path = case_dir / "case-config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            del config["route"]
            config_path.write_text(json.dumps(config), encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("malformed", err.getvalue())

    def test_non_numeric_candidate_position_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)
            candidates_path = case_dir / "candidates.csv"
            with candidates_path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                fieldnames = reader.fieldnames
                rows = list(reader)
            rows[0]["position_lat"] = "not-a-number"
            with candidates_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("position_lat", err.getvalue())


class AviationRankingRuleTests(unittest.TestCase):
    def _breakdown(self, candidate_id: str, total: float, eliminated: bool) -> AviationBreakdown:
        return AviationBreakdown(
            candidate_id=candidate_id,
            candidate_name=candidate_id,
            components=(),
            total=total,
            max_score=100.0,
            eliminated=eliminated,
            elimination_reason="beyond endurance range" if eliminated else "",
            dist_lastknown_km=0.0,
            perp_corridor_km=0.0,
            along_track_fraction=0.0,
        )

    def test_eliminated_candidate_ranks_after_feasible_one_despite_higher_total(self):
        feasible = self._breakdown("CAND-FEASIBLE", 10.0, False)
        eliminated = self._breakdown("CAND-ELIMINATED", 90.0, True)
        ranked = rank_candidates([eliminated, feasible])
        self.assertEqual(
            [item.candidate_id for item in ranked],
            ["CAND-FEASIBLE", "CAND-ELIMINATED"],
        )
        self.assertEqual([item.rank for item in ranked], [1, 2])

    def test_ties_break_by_candidate_id(self):
        ranked = rank_candidates(
            [self._breakdown("CAND-B", 5.0, False), self._breakdown("CAND-A", 5.0, False)]
        )
        self.assertEqual([item.candidate_id for item in ranked], ["CAND-A", "CAND-B"])


if __name__ == "__main__":
    unittest.main()
