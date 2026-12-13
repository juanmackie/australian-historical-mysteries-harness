"""A corrupt input file must never silently change a published number.

Each test below takes a healthy copy in a temporary directory, damages one
file, and requires the result to **fail loudly** where it previously
changed quietly:

1. ``methodology/verify.py`` with a corrupt ``case-config.json`` used to
   PASS with 78 checks instead of 88 (the re-run became a SKIP).
2. ``src/maturity.py`` on an undecodable ``sources.csv`` used to drop a
   case from L4 to L2 with no reason that mentions the file.
3. ``src/metrics.py`` on a corrupt config used to move a case's type and
   level with nothing naming it.
4. ``src/benchmark.py`` on a corrupt ``model-input.json`` used to report
   the case as unmeasured while the readiness report still called it
   freeze-ready.
5. ``src/triage.py`` used to drop a broken case from the queue entirely.

``cases_with_sources`` is the one deliberate exception: it is a count of
readable tables, so readability and the per-case problem list are asserted
instead of the count itself.
"""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.benchmark import build_report  # noqa: E402
from src.maturity import assess_case  # noqa: E402
from src.metrics import compute_metrics  # noqa: E402
from src.triage import rank_cases  # noqa: E402


def copy_case(tmp: Path, name: str) -> Path:
    destination = tmp / name
    shutil.copytree(ROOT / "cases" / name, destination)
    return destination


class CorruptConfigTests(unittest.TestCase):
    def test_verify_reports_a_failed_check_not_a_skip(self):
        verify = ROOT / "methodology" / "verify.py"
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            case_dir = copy_case(base, "000-synthetic-test-case")
            clean = _run_verify(verify, case_dir)
            self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
            self.assertIn("recomputed", clean.stdout)

            (case_dir / "case-config.json").write_text("{not json", encoding="utf-8")
            broken = _run_verify(verify, case_dir)
            self.assertNotEqual(broken.returncode, 0, broken.stdout + broken.stderr)
            self.assertIn("case-config.json is readable", broken.stdout)
            self.assertIn("FAIL:", broken.stdout)
            self.assertNotIn("recomputed results", broken.stdout)

    def test_maturity_level_drops_with_a_reason_naming_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            case_dir = copy_case(base, "005-synthetic-identity-resolution")
            clean = assess_case(case_dir)
            self.assertEqual(clean.level, 4)

            (case_dir / "case-config.json").write_text("{not json", encoding="utf-8")
            broken = assess_case(case_dir)
            self.assertLess(broken.level, clean.level)
            joined = " ".join(broken.unmet)
            self.assertTrue(
                "case-config.json" in joined or "does not parse" in joined,
                joined,
            )

    def test_metrics_names_the_broken_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ("000-synthetic-test-case", "005-synthetic-identity-resolution"):
                copy_case(base, name)
            clean = compute_metrics(
                cases_dir=base,
                connectors_dir=ROOT / "src" / "connectors",
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
            (base / "005-synthetic-identity-resolution" / "case-config.json").write_text(
                "{not json", encoding="utf-8"
            )
            broken = compute_metrics(
                cases_dir=base,
                connectors_dir=ROOT / "src" / "connectors",
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
            self.assertEqual(clean.get("case_problems"), {})
            self.assertIn(
                "005-synthetic-identity-resolution", broken["case_problems"]
            )
            self.assertIn(
                "case-config.json unreadable",
                broken["case_problems"]["005-synthetic-identity-resolution"],
            )

    def test_triage_keeps_the_broken_case_as_an_excluded_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ("000-synthetic-test-case", "005-synthetic-identity-resolution"):
                copy_case(base, name)
            clean_ids = {item.case_id for item in rank_cases(base)}
            (base / "005-synthetic-identity-resolution" / "case-config.json").write_text(
                "{not json", encoding="utf-8"
            )
            broken = rank_cases(base)
            broken_ids = {item.case_id for item in broken}
            self.assertEqual(broken_ids, clean_ids)
            entry = next(
                item for item in broken
                if item.case_id == "005-synthetic-identity-resolution"
            )
            self.assertTrue(entry.excluded)


class UnreadableSourcesTests(unittest.TestCase):
    def test_maturity_names_the_unreadable_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = copy_case(Path(tmp), "005-synthetic-identity-resolution")
            self.assertEqual(assess_case(case_dir).level, 4)
            (case_dir / "sources.csv").write_bytes(b"\xff\xfe badly encoded")
            broken = assess_case(case_dir)
            self.assertLessEqual(broken.level, 2)
            self.assertIn("cannot be read", " ".join(broken.unmet))

    def test_metrics_counts_only_readable_tables_and_names_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ("000-synthetic-test-case", "005-synthetic-identity-resolution"):
                copy_case(base, name)
            (base / "005-synthetic-identity-resolution" / "sources.csv").write_bytes(
                b"\xff\xfe badly encoded"
            )
            metrics = compute_metrics(
                cases_dir=base,
                connectors_dir=ROOT / "src" / "connectors",
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
            self.assertEqual(metrics["cases_with_sources"], 1)
            self.assertIn(
                "sources.csv unreadable",
                metrics["case_problems"]["005-synthetic-identity-resolution"],
            )


class CorruptModelInputTests(unittest.TestCase):
    def test_readiness_refuses_a_malformed_model_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Path(tmp) / "benchmark"
            shutil.copytree(ROOT / "benchmark", bench)
            target = bench / "cases" / "1942-ss-iron-crown" / "model-input.json"
            target.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError) as raised:
                build_report(bench / "manifest.json", bench / "cases")
            self.assertIn("model-input.json", str(raised.exception))
            self.assertIn("1942-ss-iron-crown", str(raised.exception))


def _run_verify(script: Path, case_dir: Path):
    import subprocess

    return subprocess.run(
        [sys.executable, str(script), "--case-path", str(case_dir)],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )


if __name__ == "__main__":
    unittest.main()
