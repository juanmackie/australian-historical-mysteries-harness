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
stage results differ from the previous iteration's (iteration 1 compares
against an empty baseline, so a solver that ran at all counts as progress
unless it raised). A solver exception is recorded as
``{"error": "<message>"}`` and is never progress; for stall detection
error entries compare by presence, not message text, so repeatedly
failing solvers stall instead of spinning to ``max_iterations``. An
assessor exception stops the loop with ``assessor_error`` (ledgered,
never a traceback). After the iteration, the first matching stop wins:

1. ``target_reached`` (success): assessed level >= ``target_level`` and
   the ``validate`` and ``quotes`` stages both passed.
2. ``stalled``: at least 2 iterations ran, there was no progress, and the
   stage results equal the previous iteration's.
3. ``max_iterations``: this was the last allowed iteration.

The budget is checked between iterations. The default solver's ``run``
subprocess receives a timeout bounded by the remaining budget (injected
two-argument solvers receive it as ``timeout=`` too), so one hung stage
cannot ignore the budget indefinitely; in-process solver stages can
still overshoot by their own duration.

Ledger
------
When ``ledger_path`` is given, every iteration appends one JSON line
(flushed and fsynced, parent directories created)::

    {"ts", "case_id", "iteration", "maturity_before", "maturity_after",
     "stages", "stage_details", "progress", "ran", "stop_reason"}

``stop_reason`` is null unless the iteration terminated the loop. A stop
before iteration N (kill switch, exhausted budget, ``max_iterations``
of zero, or an assessor error before iteration 1) is also one line, for
iteration N with empty ``stages``, ``progress`` false and ``ran`` false,
so the ledger always ends with the reason for the stop.

Solver seam
-----------
``solver(case_dir) -> dict[str, str]`` (or ``(stages, stage_details)``
tuple, whose details dict is ledgered as ``stage_details``) and
``assessor(case_dir) -> object``
with a ``.level`` attribute are injectable. Future agent-role stages
(Archivist, Mapper, Sceptic) become solver stages without changing this
loop. The default assessor is :func:`src.maturity.assess_case`; the default
solver validates the source table, runs ``python -m src.run`` when the
configured type has a runner, verifies the case quotes in-process, and
records advisory stages (``reprints``, ``sceptic``, ``agent``) from
:mod:`src.solver_stages`. Advisory results never affect success: the
``target_reached`` gate is still ``validate`` + ``quotes`` + level. The
``agent`` stage is the file-backed seam over
``<case_dir>/agent/stage-results.json``; it is ``skipped`` when no agent
file exists, so the default solver does not need an agent to run.
"""

from __future__ import annotations

import argparse
import inspect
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
from src.solver_stages import ADVISORY_STAGES, DEFAULT_ADVISORY_STAGES
from src.source_table import validate_case
from src.triage import case_type
from src.types import RUNNERS

ROOT = Path(__file__).resolve().parents[1]

TARGET_REACHED = "target_reached"
BUDGET_EXHAUSTED = "budget_exhausted"
STALLED = "stalled"
KILL_SWITCH = "kill_switch"
MAX_ITERATIONS = "max_iterations"
ASSESSOR_ERROR = "assessor_error"


@dataclass
class IterationRecord:
    """One loop iteration, or a stop before an iteration that did not run."""

    iteration: int
    maturity_before: int
    maturity_after: int
    stages: dict[str, str] = field(default_factory=dict)
    stage_details: dict[str, str] = field(default_factory=dict)
    progress: bool = False
    stop_reason: str | None = None
    ran: bool = True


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
        "stage_details": record.stage_details,
        "progress": record.progress,
        "ran": record.ran,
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
            ran=False,
        ),
    )


def _run_stage(argv: list[str], cwd: Path, timeout: float | None = None) -> str:
    """Run the ``run`` subprocess stage; return pass/fail/error."""
    try:
        completed = subprocess.run(
            argv, cwd=str(cwd), capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return "error"
    except OSError:
        return "error"
    return "pass" if completed.returncode == 0 else "fail"


def _deterministic_solver(
    case_dir: str | Path, cwd: str | Path = ROOT, timeout: float | None = None
) -> tuple[dict[str, str], dict[str, str]]:
    """Default solver: the deterministic stages available in v1.

    ``validate`` checks the source table, ``run`` executes the type
    runner as a subprocess (or ``skipped_no_runner``), and ``quotes``
    checks quote provenance. All stages except ``run`` are in-process.

    Advisory stages from :data:`src.solver_stages.DEFAULT_ADVISORY_STAGES`
    (``reprints``, ``sceptic``, ``agent``) are recorded after ``quotes``.
    Their values are ``pass``/``warn``/``fail``/``skipped``; an exception
    becomes ``error`` and never crashes the solver. ``agent`` reads the
    optional ``agent/stage-results.json`` file, so it is ``skipped`` when
    no external agent has written one. Advisory results are ledgered
    evidence only: success still requires only ``validate``, ``quotes``
    and the target level.
    """
    case_path = Path(case_dir)
    stages: dict[str, str] = {}

    report = validate_case(case_path)
    stages["validate"] = "pass" if report.ok else "fail"

    if case_type(case_path) in RUNNERS:
        stages["run"] = _run_stage(
            [sys.executable, "-m", "src.run", str(case_path)], Path(cwd), timeout
        )
    else:
        stages["run"] = "skipped_no_runner"

    quote_report = verify_case_quotes(case_path)
    stages["quotes"] = "pass" if quote_report.ok else "fail"

    details: dict[str, str] = {}
    for name in DEFAULT_ADVISORY_STAGES:
        try:
            result, detail = ADVISORY_STAGES[name](case_path)
        except Exception as error:  # noqa: BLE001 - advisory stages never crash the solver
            stages[name] = "error"
            details[name] = str(error)[:300]
        else:
            stages[name] = result
            details[name] = detail
    return stages, details


def _stall_key(stages: dict[str, str]) -> dict[str, str]:
    """Stages with error text normalised away, for stall detection."""
    return {
        key: ("<error>" if key == "error" else value)
        for key, value in stages.items()
    }


def _call_solver(solver, case_path: Path, timeout_supplier):
    """Call the injected solver, passing budget timeout only if it accepts it.

    The default (``solver=None``) deterministic solver receives the
    supplier's remaining-budget timeout for its subprocess stage.
    One-argument injected solvers keep the original calling convention
    (and never trigger the supplier, so fake clocks in tests are not
    advanced by timeout bookkeeping).
    """
    if solver is None:
        return _deterministic_solver(case_path, cwd=ROOT, timeout=timeout_supplier())
    params = inspect.signature(solver).parameters
    accepts_timeout = len(params) >= 2 or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
    )
    if accepts_timeout:
        return solver(case_path, timeout=timeout_supplier())
    return solver(case_path)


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
    case_path = Path(case_dir).resolve()
    case_id = case_path.name
    assess = assessor if assessor is not None else assess_case
    ledger = Path(ledger_path) if ledger_path is not None else None
    kill_switch = Path(kill_switch_path) if kill_switch_path is not None else None

    started = monotonic()
    try:
        level = assess(case_path).level
    except Exception as error:  # noqa: BLE001 - ledgered stop, never a traceback
        _record_stop(ledger, case_id, 1, -1, ASSESSOR_ERROR)
        return ProactiveResult(
            case_id=case_id,
            success=False,
            stop_reason=ASSESSOR_ERROR,
            iterations=0,
            final_level=-1,
            target_level=target_level,
            budget_seconds=budget_seconds,
            elapsed_seconds=monotonic() - started,
        )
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
        stage_details: dict[str, str] = {}
        def _timeout_supplier() -> float:
            return max(budget_seconds - (monotonic() - started), 0.1)

        try:
            raw_result = _call_solver(solver, case_path, _timeout_supplier)
            if isinstance(raw_result, tuple):
                stages, stage_details = dict(raw_result[0]), dict(raw_result[1])
            else:
                stages = dict(raw_result)
        except Exception as error:  # noqa: BLE001 - recorded, never fatal
            stages = {"error": str(error)}
            solver_failed = True

        try:
            level = assess(case_path).level
        except Exception as error:  # noqa: BLE001 - ledgered stop, never a traceback
            if ledger is not None:
                _append_ledger(
                    ledger,
                    case_id,
                    IterationRecord(
                        iteration=iterations,
                        maturity_before=before,
                        maturity_after=before,
                        stages={**stages, "error": str(error)},
                        stage_details=stage_details,
                        progress=False,
                        stop_reason=ASSESSOR_ERROR,
                    ),
                )
            return ProactiveResult(
                case_id=case_id,
                success=False,
                stop_reason=ASSESSOR_ERROR,
                iterations=iterations,
                final_level=before,
                target_level=target_level,
                budget_seconds=budget_seconds,
                elapsed_seconds=monotonic() - started,
            )
        stall_key = _stall_key(stages)
        previous_key = _stall_key(previous_stages or {})
        progress = level > before or stall_key != previous_key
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
        elif iterations >= 2 and not progress and stall_key == previous_key:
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
                    stage_details=stage_details,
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
