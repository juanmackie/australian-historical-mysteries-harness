"""Tests for the dating-provenance type plugin (P4, fifth type).

The synthetic fixture ``cases/006-synthetic-dating-provenance`` narrows a
photograph to [1885, 1892] with a TPQ and a TAQ, leaves a second one at
its claimed range, dates a third from ``default_range``, and empties a
fourth with a conflicting TPQ. The narrowed item must rank before the
claimed-only item, and the infeasible item must rank last with
``feasible=false``. An unknown constraint kind and an inverted claimed
range must exit 2.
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

from src.geo_output import assert_public_safe  # noqa: E402
from src.run import main as run_main  # noqa: E402

CASE_NAME = "006-synthetic-dating-provenance"
CASE_DIR = ROOT / "cases" / CASE_NAME
EXPECTED_OUTPUTS = (
    "results/dating_ranked.csv",
    "results/dating_ranked.md",
    "results/dating_report.json",
)


def _read_ranked(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _copy_fixture(tmp: str) -> Path:
    case_dir = Path(tmp) / CASE_NAME
    shutil.copytree(CASE_DIR, case_dir)
    return case_dir


def _rewrite_csv(path: Path, mutate) -> None:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        rows = list(reader)
    mutate(rows)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class DatingFixtureRunTests(unittest.TestCase):
    def test_fixture_runs_and_ranks_narrow_item_before_claimed_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main([CASE_NAME, "--output-dir", tmp])
            self.assertEqual(code, 0, out.getvalue())
            for relative in EXPECTED_OUTPUTS:
                self.assertTrue(
                    (Path(tmp) / relative).is_file(), f"missing {relative}"
                )
            ranked = _read_ranked(Path(tmp) / "results" / "dating_ranked.csv")
            self.assertEqual(len(ranked), 4)
            by_id = {row["item_id"]: row for row in ranked}
            self.assertEqual(by_id["PHOTO-A"]["rank"], "1")
            self.assertEqual(by_id["PHOTO-A"]["earliest_year"], "1885")
            self.assertEqual(by_id["PHOTO-A"]["latest_year"], "1892")
            self.assertEqual(by_id["PHOTO-A"]["width_years"], "8")
            self.assertEqual(by_id["PHOTO-A"]["feasible"], "true")
            self.assertLess(
                int(by_id["PHOTO-A"]["rank"]), int(by_id["PHOTO-B"]["rank"])
            )
            self.assertLess(
                int(by_id["PHOTO-A"]["width_years"]),
                int(by_id["PHOTO-B"]["width_years"]),
            )
            # default_range fills the item with no claimed years
            self.assertEqual(by_id["PHOTO-D"]["earliest_year"], "1860")
            self.assertEqual(by_id["PHOTO-D"]["latest_year"], "1898")

    def test_infeasible_item_ranks_last_and_names_the_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_main([CASE_NAME, "--output-dir", tmp]), 0)
            ranked = _read_ranked(Path(tmp) / "results" / "dating_ranked.csv")
            last = ranked[-1]
            self.assertEqual(last["item_id"], "PHOTO-C")
            self.assertEqual(last["rank"], "4")
            self.assertEqual(last["feasible"], "false")
            self.assertEqual(last["width_years"], "0")
            self.assertEqual(last["earliest_year"], "1890")
            self.assertEqual(last["latest_year"], "1885")
            self.assertIn("terminus_post_quem 1890", last["contradictions"])

            report = json.loads(
                (Path(tmp) / "results" / "dating_report.json").read_text(
                    encoding="utf-8"
                )
            )
            assert_public_safe(report, max_decimals=2)
            self.assertTrue(report["synthetic"])
            self.assertEqual(report["case_id"], CASE_NAME)
            self.assertEqual(
                report["totals"], {"items": 4, "feasible": 3, "infeasible": 1}
            )
            infeasible = next(
                item for item in report["items"] if item["item_id"] == "PHOTO-C"
            )
            self.assertFalse(infeasible["feasible"])
            self.assertEqual(
                [entry["interval_after"] for entry in infeasible["applied_constraints"]],
                [[1890, 1885], [1890, 1885]],
            )

    def test_markdown_carries_the_intersection_caveat(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_main([CASE_NAME, "--output-dir", tmp]), 0)
            text = (Path(tmp) / "results" / "dating_ranked.md").read_text(
                encoding="utf-8"
            )
            self.assertTrue(text.startswith("# Dating intervals · "), text[:80])
            self.assertIn(
                "Intervals are constraint intersections from the cited rows, "
                "not proven dates.",
                text,
            )


class DatingConfigRejectionTests(unittest.TestCase):
    def test_unknown_constraint_kind_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)

            def mutate(rows):
                rows[0]["kind"] = "terminus_ad_quem"

            _rewrite_csv(case_dir / "inputs" / "constraints.csv", mutate)
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("unknown constraint kind", err.getvalue())

    def test_inverted_claimed_range_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)

            def mutate(rows):
                row = next(item for item in rows if item["item_id"] == "PHOTO-B")
                row["claimed_earliest_year"] = "1906"
                row["claimed_latest_year"] = "1905"

            _rewrite_csv(case_dir / "inputs" / "items.csv", mutate)
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("malformed claimed range", err.getvalue())

    def test_items_path_outside_case_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)
            config_path = case_dir / "case-config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["items_csv"] = "../outside.csv"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("inside the case directory", err.getvalue())


class VerifyRegistryTests(unittest.TestCase):
    def test_dating_type_is_compared_but_has_no_figure(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "harness_verify", ROOT / "methodology" / "verify.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertLessEqual(set(module.FIGURE_BY_TYPE), set(module.COMPARE_BY_TYPE))
        self.assertIn("dating-provenance", module.COMPARE_BY_TYPE)
        self.assertNotIn("dating-provenance", module.FIGURE_BY_TYPE)
        self.assertEqual(
            module.COMPARE_BY_TYPE["dating-provenance"],
            (
                "results/dating_ranked.csv",
                "results/dating_ranked.md",
                "results/dating_report.json",
            ),
        )


class DatingSourceReferenceTests(unittest.TestCase):
    def test_unknown_constraint_source_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / CASE_NAME
            shutil.copytree(CASE_DIR, case_dir)
            path = case_dir / "inputs" / "constraints.csv"
            text = path.read_text(encoding="utf-8")
            self.assertIn("SRC-D002", text)
            path.write_text(
                text.replace("SRC-D002", "SRC-D999"), encoding="utf-8"
            )
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("SRC-D999", err.getvalue())


if __name__ == "__main__":
    unittest.main()
