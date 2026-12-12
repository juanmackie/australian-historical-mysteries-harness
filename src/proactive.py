"""Proactive mystery solving inside a user-dictated time budget (P5, v1).

The user says how long the harness may keep trying (``budget_seconds``).
The loop stops early when the case reaches the target maturity with
passing validation and quote stages, so a quick success never spends the
whole block. v1 is deterministic: the default solver re-runs the existing
pipeline stages, so a case converges in one iteration or stalls. The loop
earns its keep when future agent-role stages plug into the ``solver``
hook and make progress across iterations. No LLM stage exists here.

Loop semantics
--------------
The case is assessed once before the loop for its starting level.
Iterations are numbered from 1. Before each iteration, in this order:

1. If the kill-switch file exists, stop with ``kill_switch``.
2. If ``monotonic() - start >= budget_seconds``, stop with
   ``budget_exhausted``. ``budget_seconds <= 0`` therefore runs zero
   iterations (the kill switch is checked first).
3. If ``max_iterations`` iterations already ran, stop with
   ``max_iterations``.

One iteration runs ``solver(case_dir)`` and then ``assessor(case_dir)``.
``progress`` is true when the assessed level rose, or when the solver's
stage results differ from the previous iteration's. A solver exception is
recorded as ``{"error": "<message>"}`` and is never progress. After the
iteration, the first matching stop wins:

1. ``target_reached`` (success): assessed level >= ``target_level`` and
   the ``validate`` and ``quotes`` stages both passed.
2. ``stalled``: at least 2 iterations ran, there was no progress, and the
   stage results equal the previous iteration's.
3. ``max_iterations``: this was the last allowed iteration.

The budget is checked between iterations, so one solver call can
overshoot it; the deterministic solver's ``run`` stage is a subprocess
without a budget-derived timeout in v1.

Ledger
------
When ``ledger_path`` is given, every iteration appends one JSON line
(flushed and fsynced, parent directories created)::

    {"ts", "case_id", "iteration", "maturity_before", "maturity_after",
     "stages", "progress", "stop_reason"}

``stop_reason`` is null unless the iteration terminated the loop. A stop
before iteration N (kill switch, exhausted budget, or ``max_iterations``
of zero) is also one line, for iteration N with empty ``stages`` and
``progress`` false, so the ledger always ends with the reason for the stop.

Solver seam
-----------
``solver(case_dir) -> dict[str, str]`` and ``assessor(case_dir) -> object``
with a ``.level`` attribute are injectable. Future agent-role stages
(Archivist, Mapper, Sceptic) become solver stages without changing this
loop. The default assessor is :func:`src.maturity.assess_case`; the default
solver validates the source table, runs ``python -m src.run`` when the
configured type has a runner, and verifies the case quotes in-process.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from src.maturity import assess_case
from src.quote_verifier import verify_case_quotes
from src.source_table import validate_case
from src.triage import case_type
from src.types import RUNNERS

ROOT = Path(__file__).resolve().parents[1]

TARGET_REACHED = "target_reached"
BUDGET_EXHAUSTED = "budget_exhausted"
STALLED = "stalled"
KILL_SWITCH = "kill_switch"
MAX_ITERATIONS = "max_iterations"


@dataclass
class IterationRecord:
    """One loop iteration, or a stop before an iteration that did not run."""

    iteration: int
    maturity_before: int
    maturity_after: int
    stages: dict[str, str] = field(default_factory=dict)
    progress: bool = False
    stop_reason: str | None = None


@dataclass(frozen=True)
class ProactiveResult:
    case_id: str
    success: bool
    stop_reason: str
    iterations: int
    final_level: int
    target_level: int
    budget_seconds: float
    elapsed_seconds: float


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _append_ledger(ledger_path: Path, case_id: str, record: IterationRecord) -> None:
    """Append one iteration event, creating parent directories."""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    event = {
        "ts": _utc_now(),
        "case_id": case_id,
        "iteration": record.iteration,
        "maturity_before": record.maturity_before,
        "maturity_after": record.maturity_after,
        "stages": record.stages,
        "progress": record.progress,
        "stop_reason": record.stop_reason,
    }
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _record_stop(
    ledger: Path | None, case_id: str, iteration: int, level: int, reason: str
) -> None:
    """Ledger line for a stop that happened before an iteration could run."""
    if ledger is None:
        return
    _append_ledger(
        ledger,
        case_id,
        IterationRecord(
            iteration=iteration,
            maturity_before=level,
            maturity_after=level,
            stop_reason=reason,
        ),
    )


def _run_stage(argv: list[str], cwd: Path) -> str:
    """Run the ``run`` subprocess stage; return pass/fail/error."""
    try:
        completed = subprocess.run(
            argv, cwd=str(cwd), capture_output=True, text=True
        )
    except OSError:
        return "error"
    return "pass" if completed.returncode == 0 else "fail"


def _deterministic_solver(
    case_dir: str | Path, cwd: str | Path = ROOT
) -> dict[str, str]:
    """Default solver: the deterministic stages available in v1.

    ``validate`` checks the source table, ``run`` executes the type
    runner as a subprocess (or ``skipped_no_runner``), and ``quotes``
    checks quote provenance. All stages except ``run`` are in-process.
    """
    case_path = Path(case_dir)
    stages: dict[str, str] = {}

    report = validate_case(case_path)
    stages["validate"] = "pass" if report.ok else "fail"

    if case_type(case_path) in RUNNERS:
        stages["run"] = _run_stage(
            [sys.executable, "-m", "src.run", str(case_path)], Path(cwd)
        )
    else:
        stages["run"] = "skipped_no_runner"

    quote_report = verify_case_quotes(case_path)
    stages["quotes"] = "pass" if quote_report.ok else "fail"
    return stages


def proactive_solve(
    case_dir: str | Path,
    budget_seconds: float,
    *,
    target_level: int = 4,
    max_iterations: int = 10,
    ledger_path: str | Path | None = None,
    kill_switch_path: str | Path | None = None,
    solver=None,
    assessor=None,
    monotonic=time.monotonic,
) -> ProactiveResult:
    """Keep solving until the target level, the budget, or a stop condition.

    See the module docstring for the exact loop, progress and ledger
    semantics. ``solver`` and ``assessor`` are the seam for future agent
    stages; ``monotonic`` is injectable for deterministic tests.
    """
    case_path = Path(case_dir)
    case_id = case_path.name
    solve = solver if solver is not None else (
        lambda path: _deterministic_solver(path, cwd=ROOT)
    )
    assess = assessor if assessor is not None else assess_case
    ledger = Path(ledger_path) if ledger_path is not None else None
    kill_switch = Path(kill_switch_path) if kill_switch_path is not None else None

    started = monotonic()
    level = assess(case_path).level
    iterations = 0
    previous_stages: dict[str, str] | None = None
    stop_reason = MAX_ITERATIONS
    success = False

    while True:
        if kill_switch is not None and kill_switch.exists():
            stop_reason = KILL_SWITCH
            _record_stop(ledger, case_id, iterations + 1, level, stop_reason)
            break
        if monotonic() - started >= budget_seconds:
            stop_reason = BUDGET_EXHAUSTED
            _record_stop(ledger, case_id, iterations + 1, level, stop_reason)
            break
        if iterations >= max_iterations:
            stop_reason = MAX_ITERATIONS
            _record_stop(ledger, case_id, iterations + 1, level, stop_reason)
            break

        iterations += 1
        before = level
        solver_failed = False
        try:
            stages = dict(solve(case_path))
        except Exception as error:  # noqa: BLE001 - recorded, never fatal
            stages = {"error": str(error)}
            solver_failed = True

        level = assess(case_path).level
        progress = level > before or stages != previous_stages
        if solver_failed:
            progress = False

        iteration_stop: str | None = None
        if (
            level >= target_level
            and stages.get("validate") == "pass"
            and stages.get("quotes") == "pass"
        ):
            iteration_stop = TARGET_REACHED
            success = True
        elif iterations >= 2 and not progress and stages == previous_stages:
            iteration_stop = STALLED
        elif iterations >= max_iterations:
            iteration_stop = MAX_ITERATIONS

        if ledger is not None:
            _append_ledger(
                ledger,
                case_id,
                IterationRecord(
                    iteration=iterations,
                    maturity_before=before,
                    maturity_after=level,
                    stages=stages,
                    progress=progress,
                    stop_reason=iteration_stop,
                ),
            )
        previous_stages = stages
        if iteration_stop is not None:
            stop_reason = iteration_stop
            break

    return ProactiveResult(
        case_id=case_id,
        success=success,
        stop_reason=stop_reason,
        iterations=iterations,
        final_level=level,
        target_level=target_level,
        budget_seconds=budget_seconds,
        elapsed_seconds=monotonic() - started,
    )


def _resolve_case(raw: str) -> Path | None:
    candidate = Path(raw)
    if candidate.is_dir():
        return candidate.resolve()
    named = ROOT / "cases" / raw
    if named.is_dir():
        return named.resolve()
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "case", help="case name under cases/ or a path to a case directory"
    )
    parser.add_argument("--budget-seconds", type=float, required=True)
    parser.add_argument("--target-level", type=int, default=4)
    parser.add_argument("--max-iterations", type=int, default=10)
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--kill-switch", default=None)
    options = parser.parse_args(argv)

    case_dir = _resolve_case(options.case)
    if case_dir is None:
        print(f"error: unknown case: {options.case!r}", file=sys.stderr)
        return 2

    result = proactive_solve(
        case_dir,
        options.budget_seconds,
        target_level=options.target_level,
        max_iterations=options.max_iterations,
        ledger_path=options.ledger,
        kill_switch_path=options.kill_switch,
    )
    print(json.dumps(asdict(result), sort_keys=True))
    if result.stop_reason == KILL_SWITCH:
        return 3
    if result.success:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
