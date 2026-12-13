"""Tests for the benchmark and research-yield fields in src.metrics.

The metrics are the project's honesty surface: a frozen label count that a
script cannot inflate, and a research yield that reports absence as
``None`` instead of a flattering zero.
"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.metrics import (  # noqa: E402
    BENCHMARK_CASES,
    BENCHMARK_MANIFEST,
    compute_metrics,
)

FIELDS = [
    "source_id",
    "case_id",
    "date",
    "place",
    "observer_or_publication",
    "verbatim_quote",
    "locator",
    "archive_or_library",
    "url_or_reference",
    "accessed_date",
    "file_hash_sha256",
    "reliability_notes",
    "rights_or_access_notes",
]


def write_case(base: Path, case_id: str, quote: str = "verbatim quote text") -> Path:
    case_dir = base / case_id
    (case_dir / "evidence").mkdir(parents=True, exist_ok=True)
    excerpt = case_dir / "evidence" / "excerpt.txt"
    excerpt.write_text(quote, encoding="utf-8")
    digest = hashlib.sha256(excerpt.read_bytes()).hexdigest()
    (case_dir / "claim.md").write_text("A synthetic claim.\n", encoding="utf-8")
    header = ",".join(FIELDS)
    row = ",".join(
        [
            "SRC-1",
            case_id,
            "1904",
            "Somewhere",
            "Publication",
            quote,
            "p 1",
            "Archive",
            "evidence/excerpt.txt",
            "2026-12-13",
            digest,
            "",
            "",
        ]
    )
    (case_dir / "sources.csv").write_text(
        f"{header}\n{row}\n", encoding="utf-8"
    )
    return case_dir


def write_ledger(case_dir: Path, events: list[dict]) -> None:
    path = case_dir / "agent" / "ledger.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
    )


class LedgerMetricTests(unittest.TestCase):
    def test_no_ledger_reports_absence_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_case(base, "case-a")
            metrics = compute_metrics(
                cases_dir=base,
                connectors_dir=base,
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
        self.assertEqual(metrics["ledger_cases"], 0)
        self.assertIsNone(metrics["sources_verified_per_budget"])
        self.assertIsNone(metrics["verifier_reject_rate"])

    def test_yield_is_verified_rows_per_thirty_minute_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            case_dir = write_case(base, "case-a")
            write_ledger(
                case_dir,
                [
                    {"ts": "2026-12-13T10:00:00+00:00", "iteration": 1, "stages": {}},
                    {"ts": "2026-12-13T11:00:00+00:00", "iteration": 2, "stages": {}},
                ],
            )
            metrics = compute_metrics(
                cases_dir=base,
                connectors_dir=base,
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
        self.assertEqual(metrics["ledger_cases"], 1)
        self.assertEqual(metrics["ledger_events"], 2)
        self.assertEqual(metrics["sources_verified"], 1)
        self.assertAlmostEqual(metrics["ledger_hours"], 1.0)
        # One verified row across one hour of loop time: half a row per
        # 30-minute budget.
        self.assertAlmostEqual(metrics["sources_verified_per_budget"], 0.5)

    def test_single_event_has_no_span_and_no_rate(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            case_dir = write_case(base, "case-a")
            write_ledger(case_dir, [{"ts": "2026-12-13T10:00:00+00:00"}])
            metrics = compute_metrics(
                cases_dir=base,
                connectors_dir=base,
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
        self.assertEqual(metrics["ledger_events"], 1)
        self.assertIsNone(metrics["sources_verified_per_budget"])

    def test_verifier_reject_rate_counts_both_ledger_shapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            case_dir = write_case(base, "case-a")
            write_ledger(
                case_dir,
                [
                    {"ts": "2026-12-13T10:00:00+00:00", "stages": {"verify": "pass"}},
                    {"ts": "2026-12-13T10:10:00+00:00", "stages": {"verify": "fail"}},
                    {"ts": "2026-12-13T10:20:00+00:00", "stage": "validate", "result": "fail"},
                    {"ts": "2026-12-13T10:30:00+00:00", "stage": "run", "result": "pass"},
                ],
            )
            metrics = compute_metrics(
                cases_dir=base,
                connectors_dir=base,
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
        self.assertEqual(metrics["verifier_checks"], 3)
        self.assertAlmostEqual(metrics["verifier_reject_rate"], 0.667)

    def test_malformed_ledger_lines_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            case_dir = write_case(base, "case-a")
            path = case_dir / "agent" / "ledger.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("not json\n{}\n", encoding="utf-8")
            metrics = compute_metrics(
                cases_dir=base,
                connectors_dir=base,
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
        self.assertEqual(metrics["ledger_events"], 1)


class BenchmarkMetricTests(unittest.TestCase):
    def test_real_benchmark_counts(self):
        metrics = compute_metrics(benchmark_manifest=BENCHMARK_MANIFEST,
                                  benchmark_cases_dir=BENCHMARK_CASES)
        self.assertEqual(metrics["benchmark_cases"], 7)
        self.assertEqual(metrics["benchmark_frozen"], 0)
        self.assertEqual(metrics["benchmark_freeze_ready"], 1)
        self.assertEqual(metrics["benchmark_not_freezable"], 6)

    def test_missing_benchmark_is_not_zero(self):
        metrics = compute_metrics(
            benchmark_manifest=Path("/nonexistent/manifest.json"),
            benchmark_cases_dir=Path("/nonexistent/cases"),
        )
        self.assertIsNone(metrics["benchmark_frozen"])
        self.assertIsNone(metrics["benchmark_freeze_ready"])

    def test_metrics_output_is_json_serialisable(self):
        json.dumps(compute_metrics(), sort_keys=True)


if __name__ == "__main__":
    unittest.main()
