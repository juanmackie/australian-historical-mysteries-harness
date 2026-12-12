"""Tests for the generic case runner (``python -m src.run <case>``).

Case 000 was ported from its bespoke ``run_case.py`` to the generic
kernel in P1. The port must be byte-identical to the published outputs,
and dispatch must reject unknown/missing types and missing configs
with exit 2.
"""

import importlib.util
import io
import json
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


if __name__ == "__main__":
    unittest.main()
