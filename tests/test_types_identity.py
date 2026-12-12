"""Tests for the identity-resolution type plugin (P4, fourth type).

The synthetic fixture ``cases/005-synthetic-identity-resolution`` harvests
two invented register exports. The Iron Crown pair disagrees on year and
tonnage (two contradictions), the Palara pair agrees on every field, and
the two Lady Fictitious rows are 35 years apart so the era rule-out must
not return them. A register path that does not exist must exit 2.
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

CASE_NAME = "005-synthetic-identity-resolution"
CASE_DIR = ROOT / "cases" / CASE_NAME
EXPECTED_OUTPUTS = (
    "results/identity_ranked.csv",
    "results/identity_ranked.md",
    "results/identity_report.json",
)


def _read_ranked(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class IdentityFixtureRunTests(unittest.TestCase):
    def test_fixture_runs_and_ranks_conflict_pair_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main([CASE_NAME, "--output-dir", tmp])
            self.assertEqual(code, 0, out.getvalue())
            for relative in EXPECTED_OUTPUTS:
                self.assertTrue(
                    (Path(tmp) / relative).is_file(), f"missing {relative}"
                )
            ranked = _read_ranked(Path(tmp) / "results" / "identity_ranked.csv")
            self.assertEqual(len(ranked), 2)
            first = ranked[0]
            self.assertEqual(first["rank"], "1")
            self.assertEqual(first["source_a"], "REG-ALPHA")
            self.assertEqual(first["entry_a"], "A-row-1")
            self.assertEqual(first["source_b"], "REG-BRAVO")
            self.assertEqual(first["entry_b"], "B-01")
            self.assertIn("year: 1905 vs 1911", first["contradictions"])
            self.assertIn("tonnage: 900 vs 1500", first["contradictions"])
            self.assertEqual(ranked[1]["contradictions"], "")
            self.assertIn("tonnage", ranked[1]["agreements"])

    def test_era_namesake_is_not_paired(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_main([CASE_NAME, "--output-dir", tmp]), 0)
            ranked = _read_ranked(Path(tmp) / "results" / "identity_ranked.csv")
            names = {
                name
                for row in ranked
                for name in (row["vessel_name_a"], row["vessel_name_b"])
            }
            self.assertNotIn("Lady Fictitious", names)
            report = json.loads(
                (Path(tmp) / "results" / "identity_report.json").read_text(
                    encoding="utf-8"
                )
            )
            assert_public_safe(report, max_decimals=2)
            self.assertTrue(report["synthetic"])
            self.assertEqual(report["case_id"], CASE_NAME)
            self.assertEqual(report["totals"]["records"], 6)
            self.assertEqual(report["totals"]["pairs"], 2)
            self.assertEqual(report["totals"]["with_contradictions"], 1)
            self.assertEqual(
                report["totals"]["by_contradiction_kind"],
                {"tonnage": 1, "year": 1},
            )
            self.assertEqual(
                [entry["generated_ids"] for entry in report["registers"]],
                [3, 0],
            )


class IdentityConfigRejectionTests(unittest.TestCase):
    def test_duplicate_register_source_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / CASE_NAME
            shutil.copytree(CASE_DIR, case_dir)
            cfg_path = case_dir / "case-config.json"
            config = json.loads(cfg_path.read_text(encoding="utf-8"))
            config["registers"][1]["source"] = config["registers"][0]["source"]
            cfg_path.write_text(json.dumps(config), encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("duplicates", err.getvalue())

    def test_missing_register_file_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / CASE_NAME
            shutil.copytree(CASE_DIR, case_dir)
            config_path = case_dir / "case-config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["registers"][0]["path"] = "inputs/no-such-register.csv"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())

    def test_unknown_sweep_key_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / CASE_NAME
            shutil.copytree(CASE_DIR, case_dir)
            config_path = case_dir / "case-config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["sweep"]["name_threshhold"] = 0.9  # typo must not be ignored
            config_path.write_text(json.dumps(config), encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("unknown key", err.getvalue())


class VerifyRegistryTests(unittest.TestCase):
    def test_figure_types_are_subset_of_compare_types(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "harness_verify", ROOT / "methodology" / "verify.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertLessEqual(set(module.FIGURE_BY_TYPE), set(module.COMPARE_BY_TYPE))
        self.assertIn("identity-resolution", module.COMPARE_BY_TYPE)
        self.assertNotIn("identity-resolution", module.FIGURE_BY_TYPE)


if __name__ == "__main__":
    unittest.main()
