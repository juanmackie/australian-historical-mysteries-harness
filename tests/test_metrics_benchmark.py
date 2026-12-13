"""Tests for the benchmark and research-yield fields in src.metrics.

The metrics are the project's honesty surface: a frozen label count that a
script cannot inflate, and a research yield that reports absence as
``None`` instead of a flattering zero.
"""

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import metrics as metrics_module  # noqa: E402
from src.metrics import (  # noqa: E402
    BENCHMARK_CASES,
    BENCHMARK_MANIFEST,
    compute_metrics,
    main as metrics_main,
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


def write_factory_ledger(base: Path, events: list[dict]) -> Path:
    path = base / "factory-ledger.jsonl"
    path.write_text(
        "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
    )
    return path


def factory_event(ts: str, case_id, stage: str, result: str) -> dict:
    return {"ts": ts, "case_id": case_id, "stage": stage, "result": result, "detail": ""}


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

    def test_sub_budget_span_reports_no_rate(self):
        # A one-minute ledger span is real events but not a measurable
        # per-budget rate; the factory queue finishes in seconds.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            case_dir = write_case(base, "case-a")
            write_ledger(
                case_dir,
                [
                    {"ts": "2026-12-13T10:00:00+00:00", "iteration": 1},
                    {"ts": "2026-12-13T10:01:00+00:00", "iteration": 2},
                ],
            )
            metrics = compute_metrics(
                cases_dir=base,
                connectors_dir=base,
                benchmark_manifest=None,
                benchmark_cases_dir=None,
            )
        self.assertEqual(metrics["ledger_events"], 2)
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


class FactoryLedgerMetricTests(unittest.TestCase):
    def _metrics(self, base: Path, factory_ledger=None):
        return compute_metrics(
            cases_dir=base,
            connectors_dir=base,
            benchmark_manifest=None,
            benchmark_cases_dir=None,
            factory_ledger=factory_ledger,
        )

    def test_factory_ledger_alone_supplies_yield_without_solve_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_case(base, "case-a")
            ledger = write_factory_ledger(
                base,
                [
                    factory_event("2026-12-13T10:00:00+00:00", "case-a", "validate", "pass"),
                    factory_event("2026-12-13T10:10:00+00:00", "case-a", "maturity_before", "pass"),
                    factory_event("2026-12-13T10:20:00+00:00", "case-a", "verify", "fail"),
                    factory_event("2026-12-13T11:00:00+00:00", "case-a", "maturity_after", "pass"),
                ],
            )
            before = self._metrics(base, factory_ledger=None)
            after = self._metrics(base, factory_ledger=ledger)
        self.assertEqual(before["ledger_cases"], 0)
        self.assertIsNone(before["sources_verified_per_budget"])
        self.assertIsNone(before["verifier_reject_rate"])
        self.assertEqual(after["ledger_cases"], 1)
        self.assertEqual(after["ledger_events"], 4)
        self.assertEqual(after["sources_verified"], 1)
        self.assertAlmostEqual(after["ledger_hours"], 1.0)
        self.assertAlmostEqual(after["sources_verified_per_budget"], 0.5)
        self.assertEqual(after["verifier_checks"], 4)
        self.assertAlmostEqual(after["verifier_reject_rate"], 0.25)

    def test_factory_and_solve_ledgers_merge_without_double_counting(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            case_a = write_case(base, "case-a")
            write_case(base, "case-b")
            write_ledger(
                case_a,
                [
                    {"ts": "2026-12-13T10:00:00+00:00", "stages": {"verify": "pass"}},
                    {"ts": "2026-12-13T11:00:00+00:00", "stages": {}},
                ],
            )
            ledger = write_factory_ledger(
                base,
                [
                    factory_event("2026-12-13T09:30:00+00:00", "case-a", "validate", "fail"),
                    factory_event("2026-12-13T11:30:00+00:00", "case-b", "verify", "pass"),
                ],
            )
            metrics = self._metrics(base, factory_ledger=ledger)
        # Union of cases, each verified once; span covers both sources.
        self.assertEqual(metrics["ledger_cases"], 2)
        self.assertEqual(metrics["ledger_events"], 4)
        self.assertEqual(metrics["sources_verified"], 2)
        self.assertAlmostEqual(metrics["ledger_hours"], 2.0)
        self.assertAlmostEqual(metrics["sources_verified_per_budget"], 0.5)
        self.assertEqual(metrics["verifier_checks"], 3)
        self.assertAlmostEqual(metrics["verifier_reject_rate"], 0.333)

    def test_factory_case_absent_from_cases_dir_skips_its_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ledger = write_factory_ledger(
                base,
                [
                    factory_event("2026-12-13T10:00:00+00:00", "ghost-case", "validate", "fail"),
                    factory_event("2026-12-13T11:00:00+00:00", "ghost-case", "verify", "pass"),
                    factory_event("2026-12-13T11:00:00+00:00", None, "budget_exhausted", "stop"),
                ],
            )
            metrics = self._metrics(base, factory_ledger=ledger)
        self.assertEqual(metrics["ledger_cases"], 1)
        self.assertEqual(metrics["ledger_events"], 3)
        self.assertEqual(metrics["sources_verified"], 0)
        self.assertAlmostEqual(metrics["sources_verified_per_budget"], 0.0)
        self.assertEqual(metrics["verifier_checks"], 2)
        self.assertAlmostEqual(metrics["verifier_reject_rate"], 0.5)

    def test_absent_and_malformed_factory_ledger_report_absence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_case(base, "case-a")
            missing = self._metrics(base, factory_ledger=base / "nope.jsonl")
            ledger = base / "factory-ledger.jsonl"
            ledger.write_text(
                "not json\n"
                + json.dumps(
                    factory_event("2026-12-13T10:00:00+00:00", "case-a", "verify", "pass")
                )
                + "\n{}\n",
                encoding="utf-8",
            )
            malformed = self._metrics(base, factory_ledger=ledger)
        self.assertEqual(missing["ledger_cases"], 0)
        self.assertIsNone(missing["sources_verified_per_budget"])
        self.assertIsNone(missing["verifier_reject_rate"])
        self.assertEqual(malformed["ledger_cases"], 1)
        self.assertEqual(malformed["ledger_events"], 2)
        self.assertEqual(malformed["verifier_checks"], 1)


    def test_main_reads_factory_ledger_when_it_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_case(base, "case-a")
            ledger = write_factory_ledger(
                base,
                [factory_event("2026-12-13T10:00:00+00:00", "case-a", "verify", "pass")],
            )
            stdout = io.StringIO()
            with (
                mock.patch.object(metrics_module, "FACTORY_LEDGER", ledger),
                mock.patch.object(metrics_module, "CASES_DIR", base),
                mock.patch.object(metrics_module, "CONNECTORS_DIR", base),
                contextlib.redirect_stdout(stdout),
            ):
                exit_code = metrics_main()
            payload = json.loads(stdout.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["ledger_cases"], 1)
        self.assertEqual(payload["verifier_checks"], 1)
        self.assertAlmostEqual(payload["verifier_reject_rate"], 0.0)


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
