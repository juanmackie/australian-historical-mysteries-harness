"""Tests for the deterministic factory orchestrator (src/orchestrator.py).

Queue tests run against a temporary COPY of ``cases/`` (via
``src.orchestrator`` + ``verify.py --case-path``) so the real tracked
tree is never rewritten by a test; one test asserts the real tree's
bytes are unchanged afterwards.
"""

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.orchestrator import run_queue  # noqa: E402
from src.triage import rank_cases  # noqa: E402

CASES = ROOT / "cases"
STAGES = {"validate", "maturity_before", "run", "verify", "maturity_after"}


def read_ledger(path):
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _hash_tree(root):
    hashes = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            hashes[str(path.relative_to(root))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return hashes


def _single_case_dir(tmp, name="001-pilot-template"):
    cases_dir = Path(tmp) / "cases"
    shutil.copytree(
        CASES / name,
        cases_dir / name,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    return cases_dir


class RunQueueTest(unittest.TestCase):
    def test_max_cases_one_processes_only_top_ranked_on_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases_copy = Path(tmp) / "cases"
            shutil.copytree(
                CASES, cases_copy, ignore=shutil.ignore_patterns("__pycache__")
            )
            before = _hash_tree(CASES)

            ranked = rank_cases(cases_copy)
            runnable = [item for item in ranked if not item.excluded]
            self.assertTrue(runnable)

            ledger = Path(tmp) / "nested" / "ledger.jsonl"
            summary = run_queue(
                cases_copy,
                ledger,
                kill_switch_path=Path(tmp) / "STOP",
                max_cases=1,
            )
            self.assertEqual(summary["processed"], 1)
            self.assertEqual(summary["stopped_reason"], "complete")
            self.assertEqual(len(summary["results"]), 1)
            entry = summary["results"][0]
            self.assertEqual(entry["case_id"], runnable[0].case_id)
            self.assertEqual(set(entry["stages"]), STAGES)
            self.assertIn(entry["stages"]["run"], ("pass", "skipped_no_runner"))
            self.assertEqual(entry["stages"]["verify"], "pass")
            self.assertTrue(entry["stages"]["maturity_before"].startswith("L"))
            self.assertTrue(entry["stages"]["maturity_after"].startswith("L"))

            events = read_ledger(ledger)
            self.assertTrue(events)
            for event in events:
                self.assertEqual(
                    set(event), {"ts", "case_id", "stage", "result", "detail"}
                )
                self.assertEqual(event["case_id"], entry["case_id"])
            stages = {event["stage"] for event in events}
            self.assertTrue(STAGES <= stages, stages)

            # The real tracked tree was never rewritten by the test run.
            self.assertEqual(_hash_tree(CASES), before)

    def test_kill_switch_stops_before_any_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.jsonl"
            stop = Path(tmp) / "STOP"
            stop.write_text("stop\n", encoding="utf-8")
            summary = run_queue(CASES, ledger, kill_switch_path=stop)
            self.assertEqual(summary["processed"], 0)
            self.assertEqual(summary["results"], [])
            self.assertEqual(summary["stopped_reason"], "kill_switch")
            events = read_ledger(ledger)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["stage"], "kill_switch")
            self.assertEqual(events[0]["result"], "active")
            self.assertIsNone(events[0]["case_id"])

    def test_zero_budget_exhausts_before_first_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.jsonl"
            summary = run_queue(
                CASES,
                ledger,
                kill_switch_path=Path(tmp) / "STOP",
                budget_seconds=0,
            )
            self.assertEqual(summary["processed"], 0)
            self.assertEqual(summary["results"], [])
            self.assertEqual(summary["stopped_reason"], "budget_exhausted")
            events = read_ledger(ledger)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["stage"], "budget_exhausted")
            self.assertIsNone(events[0]["case_id"])

    def test_proactive_kill_switch_records_global_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases_dir = _single_case_dir(tmp)
            ledger = Path(tmp) / "ledger.jsonl"
            stop = Path(tmp) / "STOP"

            def fake_proactive(case_dir, budget, **kwargs):
                stop.write_text("stop\n", encoding="utf-8")
                return SimpleNamespace(
                    success=False, stop_reason="kill_switch",
                    iterations=1, final_level=1,
                )

            with mock.patch("src.orchestrator.proactive_solve", fake_proactive):
                summary = run_queue(
                    cases_dir, ledger, kill_switch_path=stop,
                    proactive_budget_seconds=60,
                )
            self.assertEqual(summary["stopped_reason"], "kill_switch")
            entry = summary["results"][0]
            self.assertEqual(entry["stages"]["run"], "fail")
            self.assertEqual(entry["stages"]["verify"], "not_run")
            events = read_ledger(ledger)
            self.assertTrue(any(
                e["case_id"] is None and e["stage"] == "kill_switch"
                for e in events
            ), events)

    def test_proactive_zero_iteration_budget_is_queue_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases_dir = _single_case_dir(tmp)
            ledger = Path(tmp) / "ledger.jsonl"

            def fake_proactive(case_dir, budget, **kwargs):
                return SimpleNamespace(
                    success=False, stop_reason="budget_exhausted",
                    iterations=0, final_level=1,
                )

            with mock.patch("src.orchestrator.proactive_solve", fake_proactive):
                summary = run_queue(
                    cases_dir, ledger, kill_switch_path=Path(tmp) / "STOP",
                    proactive_budget_seconds=60,
                )
            self.assertEqual(summary["stopped_reason"], "budget_exhausted")
            entry = summary["results"][0]
            self.assertEqual(entry["stages"]["run"], "not_run")
            self.assertEqual(entry["stages"]["verify"], "not_run")
            events = read_ledger(ledger)
            self.assertTrue(any(
                e["case_id"] is None and e["stage"] == "budget_exhausted"
                for e in events
            ), events)

    def test_missing_cases_dir_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                run_queue(
                    Path(tmp) / "absent",
                    Path(tmp) / "ledger.jsonl",
                    kill_switch_path=Path(tmp) / "STOP",
                )


class ProactiveQueueTest(unittest.TestCase):
    """Proactive mode: the run stage becomes src.proactive.proactive_solve."""

    def _copy_case(self, tmp, case_id):
        cases_copy = Path(tmp) / "cases"
        cases_copy.mkdir()
        shutil.copytree(
            CASES / case_id,
            cases_copy / case_id,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        return cases_copy

    def test_proactive_target_reached_on_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases_copy = self._copy_case(tmp, "002-synthetic-drift-reconstruction")
            before = _hash_tree(CASES)
            ledger = Path(tmp) / "ledger.jsonl"
            summary = run_queue(
                cases_copy,
                ledger,
                kill_switch_path=Path(tmp) / "STOP",
                max_cases=1,
                proactive_budget_seconds=120,
            )
            self.assertEqual(summary["processed"], 1)
            self.assertEqual(summary["stopped_reason"], "complete")
            entry = summary["results"][0]
            self.assertEqual(entry["case_id"], "002-synthetic-drift-reconstruction")
            self.assertEqual(entry["stages"]["run"], "pass")
            self.assertEqual(entry["stages"]["verify"], "pass")

            proactive_ledger = Path(str(ledger) + ".proactive")
            self.assertTrue(proactive_ledger.exists())
            lines = read_ledger(proactive_ledger)
            self.assertGreaterEqual(len(lines), 1)
            self.assertEqual(lines[-1]["stop_reason"], "target_reached")

            # The real tracked tree was never rewritten by the test run.
            self.assertEqual(_hash_tree(CASES), before)

    def test_proactive_typeless_case_stalls_with_failed_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases_copy = self._copy_case(tmp, "001-pilot-template")
            ledger = Path(tmp) / "ledger.jsonl"
            summary = run_queue(
                cases_copy,
                ledger,
                kill_switch_path=Path(tmp) / "STOP",
                proactive_budget_seconds=120,
            )
            self.assertEqual(summary["processed"], 1)
            self.assertEqual(summary["stopped_reason"], "complete")
            entry = summary["results"][0]
            self.assertEqual(entry["case_id"], "001-pilot-template")
            self.assertEqual(entry["stages"]["run"], "fail")
            lines = read_ledger(Path(str(ledger) + ".proactive"))
            self.assertEqual(lines[-1]["stop_reason"], "stalled")

    def test_proactive_zero_budget_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                run_queue(
                    CASES,
                    Path(tmp) / "ledger.jsonl",
                    proactive_budget_seconds=0,
                )


if __name__ == "__main__":
    unittest.main()
