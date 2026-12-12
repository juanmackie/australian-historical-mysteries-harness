"""Tests for the generic case runner (``python -m src.run <case>``).

Case 000 was ported from its bespoke ``run_case.py`` to the generic
kernel in P1. The port must be byte-identical to the published outputs,
and dispatch must reject unknown/missing types and missing configs
with exit 2.
"""

import importlib.util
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

CASE_DIR = ROOT / "cases" / "000-synthetic-test-case"


def _load_compare():
    spec = importlib.util.spec_from_file_location(
        "harness_verify", ROOT / "methodology" / "verify.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.COMPARE


COMPARE = _load_compare()
FIGURE = "figures/case000_map.svg"


class RunByteIdenticalTests(unittest.TestCase):
    def test_case000_outputs_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main(["000-synthetic-test-case", "--output-dir", tmp])
            self.assertEqual(code, 0, out.getvalue())
            for relative in (*COMPARE, FIGURE):
                published = (CASE_DIR / relative).read_bytes()
                recomputed = (Path(tmp) / relative).read_bytes()
                self.assertEqual(recomputed, published, relative)


class RunDispatchRejectionTests(unittest.TestCase):
    def _write_case(self, tmp: str, config: dict | None) -> Path:
        case_dir = Path(tmp) / "case"
        case_dir.mkdir()
        if config is not None:
            (case_dir / "case-config.json").write_text(
                json.dumps(config), encoding="utf-8"
            )
        return case_dir

    def test_unknown_type_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = self._write_case(tmp, {"type": "no-such-type"})
            err = io.StringIO()
            with redirect_stderr(err):
                code = run_main([str(case_dir)])
            self.assertEqual(code, 2)
            self.assertIn("unknown case type", err.getvalue())

    def test_missing_type_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = self._write_case(tmp, {"case_id": "x"})
            err = io.StringIO()
            with redirect_stderr(err):
                code = run_main([str(case_dir)])
            self.assertEqual(code, 2)
            self.assertIn('"type"', err.getvalue())

    def test_malformed_wreck_config_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = self._write_case(tmp, {"type": "wreck-matching"})
            err = io.StringIO()
            with redirect_stderr(err):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2)
            self.assertIn("malformed", err.getvalue())

    def test_missing_case_config_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = self._write_case(tmp, None)
            err = io.StringIO()
            with redirect_stderr(err):
                code = run_main([str(case_dir)])
            self.assertEqual(code, 2)
            self.assertIn("missing case-config.json", err.getvalue())


class RunParameterisationTests(unittest.TestCase):
    def _copy_case000(self, tmp, name, mutate):
        dest = Path(tmp) / name
        shutil.copytree(CASE_DIR, dest)
        cfg_path = dest / "case-config.json"
        config = json.loads(cfg_path.read_text(encoding="utf-8"))
        mutate(config)
        cfg_path.write_text(json.dumps(config), encoding="utf-8")
        # validate_case requires sources.csv case_id == directory name.
        import csv as _csv

        src_path = dest / "sources.csv"
        with src_path.open(newline="", encoding="utf-8") as handle:
            reader = _csv.DictReader(handle)
            fieldnames = reader.fieldnames
            rows = list(reader)
        for row in rows:
            row["case_id"] = name
        with src_path.open("w", newline="", encoding="utf-8") as handle:
            writer = _csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        return dest

    def test_defaults_and_missing_case_id_fall_back_to_dir_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            def mutate(cfg):
                for key in ("runner_title", "map_title", "figure_stem", "case_id"):
                    cfg.pop(key, None)

            dest = self._copy_case000(tmp, "999-fixture-case", mutate)
            out_dir = Path(tmp) / "out"
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main([str(dest), "--output-dir", str(out_dir)])
            self.assertEqual(code, 0, out.getvalue())
            self.assertTrue(
                out.getvalue().startswith(
                    "999-fixture-case · SYNTHETIC - NOT A REAL CLAIM"
                ),
                out.getvalue(),
            )
            self.assertTrue(
                (out_dir / "figures" / "999-fixture-case_map.svg").is_file()
            )
            self.assertEqual(
                (out_dir / "results" / "ranked.csv").read_bytes(),
                (CASE_DIR / "results" / "ranked.csv").read_bytes(),
            )

    def test_figure_stem_separator_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "case"
            case_dir.mkdir()
            (case_dir / "case-config.json").write_text(
                json.dumps(
                    {
                        "type": "wreck-matching",
                        "figure_stem": "../evil",
                        "public_precision": {
                            "model_decimals": 2,
                            "candidate_decimals": 2,
                        },
                    }
                ),
                encoding="utf-8",
            )
            err = io.StringIO()
            with redirect_stderr(err):
                code = run_main([str(case_dir), "--output-dir", str(Path(tmp) / "out")])
            self.assertEqual(code, 2)
            self.assertIn("figure_stem", err.getvalue())

    def test_non_synthetic_case_publishes_synthetic_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            def mutate(cfg):
                cfg["synthetic"] = False
                cfg.pop("label", None)

            dest = self._copy_case000(tmp, "998-real-fixture", mutate)
            out_dir = Path(tmp) / "out"
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main([str(dest), "--output-dir", str(out_dir)])
            self.assertEqual(code, 0, out.getvalue())
            reconstruction = json.loads(
                (out_dir / "results" / "reconstruction.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertIs(reconstruction["synthetic"], False)
            self.assertEqual(reconstruction["label"], "")
            ranked_md = (out_dir / "results" / "ranked.md").read_text(
                encoding="utf-8"
            )
            self.assertTrue(ranked_md.startswith("# Ranked candidates\n"), ranked_md[:80])


if __name__ == "__main__":
    unittest.main()
