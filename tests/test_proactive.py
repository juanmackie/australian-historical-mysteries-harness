"""Tests for the proactive solve loop (src/proactive.py).

Loop tests inject a fake solver, a fake assessor and a fake clock, so the
stop conditions are deterministic. The integration test runs the real
default solver/assessor against a temporary COPY of a tracked case, never
the tracked tree itself.
"""

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.proactive import (  # noqa: E402
    AGENT_SOLVED,
    ASSESSOR_ERROR,
    BUDGET_EXHAUSTED,
    KILL_SWITCH,
    STALLED,
    TARGET_REACHED,
    main,
    proactive_solve,
)

CASES = ROOT / "cases"
FIXTURE = "002-synthetic-drift-reconstruction"
PASSING_STAGES = {"validate": "pass", "run": "pass", "quotes": "pass"}
LEDGER_KEYS = {
    "ts",
    "case_id",
    "iteration",
    "maturity_before",
    "maturity_after",
    "stages",
    "stage_details",
    "progress",
    "ran",
    "stop_reason",
}


def _assessor(level):
    return lambda case_dir: SimpleNamespace(level=level)


class FakeClock:
    """Monotonic clock returning scripted values, then the last one."""

    def __init__(self, values):
        self._values = list(values)
        self.calls = 0

    def __call__(self):
        index = min(self.calls, len(self._values) - 1)
        self.calls += 1
        return self._values[index]


class ProactiveLoopTest(unittest.TestCase):
    def test_target_reached_on_second_iteration_stops_early(self):
        calls = {"solves": 0}

        def solver(case_dir):
            calls["solves"] += 1
            return dict(PASSING_STAGES)

        def assessor(case_dir):
            return SimpleNamespace(level=4 if calls["solves"] >= 2 else 1)

        result = proactive_solve(
            Path("unused"),
            60,
            solver=solver,
            assessor=assessor,
            monotonic=lambda: 0.0,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.stop_reason, TARGET_REACHED)
        self.assertEqual(result.iterations, 2)
        self.assertEqual(result.final_level, 4)
        self.assertLess(result.elapsed_seconds, 60)

    def test_identical_stages_and_level_stall_on_second_iteration(self):
        result = proactive_solve(
            Path("unused"),
            60,
            solver=lambda case_dir: {"validate": "pass", "quotes": "pass"},
            assessor=_assessor(1),
            monotonic=lambda: 0.0,
        )

        self.assertFalse(result.success)
        self.assertEqual(result.stop_reason, STALLED)
        self.assertEqual(result.iterations, 2)

    def test_agent_declared_solved_stops_below_target(self):
        result = proactive_solve(
            Path("unused"),
            60,
            solver=lambda case_dir: (
                {**PASSING_STAGES, "agent": "pass"},
                {"declared_solved": "true"},
            ),
            assessor=_assessor(1),
            monotonic=lambda: 0.0,
        )
        self.assertTrue(result.success)
        self.assertEqual(result.stop_reason, AGENT_SOLVED)
        self.assertEqual(result.iterations, 1)

    def test_agent_declared_solved_accepts_warn_with_gates_passing(self):
        result = proactive_solve(
            Path("unused"),
            60,
            solver=lambda case_dir: (
                {"validate": "pass", "quotes": "pass", "agent": "warn"},
                {"declared_solved": "true"},
            ),
            assessor=_assessor(1),
            monotonic=lambda: 0.0,
        )
        self.assertTrue(result.success)
        self.assertEqual(result.stop_reason, AGENT_SOLVED)

    def test_declared_solved_without_agent_pass_stalls(self):
        result = proactive_solve(
            Path("unused"),
            60,
            solver=lambda case_dir: (
                {"validate": "pass", "quotes": "pass", "agent": "fail"},
                {"declared_solved": "true"},
            ),
            assessor=_assessor(1),
            monotonic=lambda: 0.0,
        )
        self.assertFalse(result.success)
        self.assertEqual(result.stop_reason, STALLED)
        self.assertEqual(result.iterations, 2)

    def test_best_effort_report_written_on_stall_not_on_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            case.mkdir()
            (case / "claim.md").write_text("A test claim.", encoding="utf-8")
            (case / "hypotheses.md").write_text("- H1", encoding="utf-8")
            stalled = proactive_solve(
                case,
                60,
                solver=lambda case_dir: {"validate": "pass", "quotes": "pass"},
                assessor=_assessor(1),
                monotonic=lambda: 0.0,
            )
            self.assertEqual(stalled.stop_reason, STALLED)
            report = case / "agent" / "best-effort.md"
            self.assertTrue(report.is_file())
            text = report.read_text(encoding="utf-8")
            self.assertIn("`stalled`", text)
            self.assertIn("A test claim.", text)

            solved_case = Path(tmp) / "solved"
            solved_case.mkdir()
            (solved_case / "claim.md").write_text("Done.", encoding="utf-8")
            solved = proactive_solve(
                solved_case,
                60,
                solver=lambda case_dir: dict(PASSING_STAGES),
                assessor=_assessor(4),
                monotonic=lambda: 0.0,
            )
            self.assertTrue(solved.success)
            self.assertFalse((solved_case / "agent" / "best-effort.md").exists())

            missing = Path(tmp) / "missing-case"
            proactive_solve(
                missing,
                60,
                solver=lambda case_dir: {"validate": "pass", "quotes": "pass"},
                assessor=_assessor(1),
                monotonic=lambda: 0.0,
            )
            self.assertFalse(missing.exists())

    def test_unwritable_ledger_does_not_crash_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            case.mkdir()
            ledger_dir = Path(tmp) / "ledger-is-a-dir"
            ledger_dir.mkdir()
            result = proactive_solve(
                case,
                60,
                ledger_path=ledger_dir,
                solver=lambda case_dir: {"validate": "pass", "quotes": "pass"},
                assessor=_assessor(1),
                monotonic=lambda: 0.0,
            )
        self.assertEqual(result.stop_reason, STALLED)

    def test_budget_exhausted_after_one_iteration(self):
        clock = FakeClock([0.0, 0.0, 100.0, 100.0])
        result = proactive_solve(
            Path("unused"),
            10,
            solver=lambda case_dir: {"validate": "pass", "quotes": "pass"},
            assessor=_assessor(1),
            monotonic=clock,
        )

        self.assertFalse(result.success)
        self.assertEqual(result.stop_reason, BUDGET_EXHAUSTED)
        self.assertEqual(result.iterations, 1)

    def test_kill_switch_before_first_iteration(self):
        with tempfile.TemporaryDirectory() as tmp:
            stop = Path(tmp) / "STOP"
            stop.write_text("stop", encoding="utf-8")
            calls = {"solves": 0}

            def solver(case_dir):
                calls["solves"] += 1
                return {}

            result = proactive_solve(
                Path(tmp),
                60,
                kill_switch_path=stop,
                solver=solver,
                assessor=_assessor(1),
                monotonic=lambda: 0.0,
            )

        self.assertFalse(result.success)
        self.assertEqual(result.stop_reason, KILL_SWITCH)
        self.assertEqual(result.iterations, 0)
        self.assertEqual(calls["solves"], 0)

    def test_zero_budget_runs_no_iterations(self):
        result = proactive_solve(
            Path("unused"),
            0,
            solver=lambda case_dir: {},
            assessor=_assessor(1),
            monotonic=lambda: 0.0,
        )

        self.assertFalse(result.success)
        self.assertEqual(result.stop_reason, BUDGET_EXHAUSTED)
        self.assertEqual(result.iterations, 0)

    def test_ledger_records_one_event_per_iteration(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "nested" / "proactive.jsonl"
            result = proactive_solve(
                Path("unused"),
                60,
                solver=lambda case_dir: {"validate": "pass", "quotes": "pass"},
                assessor=_assessor(1),
                ledger_path=ledger,
                monotonic=lambda: 0.0,
            )
            events = [
                json.loads(line)
                for line in ledger.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]

        self.assertEqual(result.stop_reason, STALLED)
        self.assertEqual(len(events), 2)
        for event in events:
            self.assertEqual(set(event), LEDGER_KEYS)
        self.assertEqual([event["iteration"] for event in events], [1, 2])
        self.assertIsNone(events[0]["stop_reason"])
        self.assertTrue(events[0]["progress"])
        self.assertEqual(events[1]["stop_reason"], STALLED)
        self.assertFalse(events[1]["progress"])


class ProactiveIntegrationTest(unittest.TestCase):
    def test_assessor_error_stops_cleanly(self):
        def bad_assessor(case_dir):
            raise RuntimeError("boom")

        result = proactive_solve(
            Path("unused"),
            60,
            solver=lambda case_dir: dict(PASSING_STAGES),
            assessor=bad_assessor,
            monotonic=lambda: 0.0,
        )
        self.assertFalse(result.success)
        self.assertEqual(result.stop_reason, ASSESSOR_ERROR)
        self.assertEqual(result.iterations, 0)
        self.assertEqual(result.final_level, -1)

    def test_varying_error_text_still_stalls(self):
        calls = {"n": 0}

        def solver(case_dir):
            calls["n"] += 1
            raise RuntimeError(f"boom {calls['n']}")

        result = proactive_solve(
            Path("unused"),
            60,
            solver=solver,
            assessor=_assessor(1),
            monotonic=lambda: 0.0,
        )
        self.assertEqual(result.stop_reason, STALLED)
        self.assertEqual(result.iterations, 2)

    def test_two_arg_solver_receives_budget_timeout(self):
        seen = {}

        def solver(case_dir, timeout=None):
            seen["timeout"] = timeout
            return dict(PASSING_STAGES)

        result = proactive_solve(
            Path("unused"),
            60,
            solver=solver,
            assessor=_assessor(4),
            monotonic=lambda: 0.0,
        )
        self.assertTrue(result.success)
        self.assertIsNotNone(seen["timeout"])
        self.assertGreater(seen["timeout"], 0)
        self.assertLessEqual(seen["timeout"], 60)

    def test_warn_advisory_does_not_block_target_and_details_ledger(self):
        # A warn advisory (tuple-returning solver) still allows success,
        # and its detail text is persisted in the ledger event.
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.jsonl"

            def solver(case_dir):
                return (
                    {**PASSING_STAGES, "reprints": "warn"},
                    {"reprints": "1 reprint group(s): SRC-A/SRC-B"},
                )

            result = proactive_solve(
                Path("unused"),
                60,
                solver=solver,
                assessor=_assessor(4),
                monotonic=lambda: 0.0,
                ledger_path=ledger,
            )
            self.assertTrue(result.success)
            events = [
                json.loads(line)
                for line in ledger.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual(events[0]["stages"]["reprints"], "warn")
            self.assertEqual(
                events[0]["stage_details"]["reprints"],
                "1 reprint group(s): SRC-A/SRC-B",
            )

    def test_real_fixture_reaches_l4_on_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / FIXTURE
            shutil.copytree(
                CASES / FIXTURE, copy, ignore=shutil.ignore_patterns("__pycache__")
            )

            result = proactive_solve(copy, 120, target_level=4)

            self.assertTrue(result.success)
            self.assertEqual(result.stop_reason, TARGET_REACHED)
            self.assertEqual(result.final_level, 4)
            self.assertGreaterEqual(result.iterations, 1)

            output = io.StringIO()
            with redirect_stdout(output):
                exit_code = main([str(copy), "--budget-seconds", "120"])
            payload = json.loads(output.getvalue())

        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["stop_reason"], TARGET_REACHED)
        self.assertTrue(payload["success"])


if __name__ == "__main__":
    unittest.main()
