"""Tests for the deterministic factory orchestrator (src/orchestrator.py)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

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


class RunQueueTest(unittest.TestCase):
    def test_max_cases_one_processes_only_top_ranked(self):
        ranked = rank_cases(CASES)
        runnable = [item for item in ranked if not item.excluded]
        self.assertTrue(runnable)
        # Current repo expectation, asserted through the ranking first.
        self.assertEqual(runnable[0].case_id, "000-synthetic-test-case")

        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "nested" / "ledger.jsonl"
            summary = run_queue(
                CASES,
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
            self.assertEqual(entry["stages"]["run"], "pass")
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
            self.assertTrue(STAGES <= stages)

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


if __name__ == "__main__":
    unittest.main()
