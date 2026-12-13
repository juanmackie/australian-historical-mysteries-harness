"""Deterministic factory orchestrator (P5, v1).

``run_queue`` ranks the case directories with :func:`src.triage.rank_cases`
and advances each non-excluded case through fixed stages, appending one JSON
object per stage event to a run ledger. v1 has **no** LLM or agent roles:
every stage is a deterministic file check or an in-process call to an
existing module (``src.run`` for the run stage, ``methodology/verify.py``
loaded as a module for the verify stage; their stdout/stderr is captured
for the ledger detail exactly as a subprocess capture was). Role agents,
leases across machines and the Sceptic stage are later work (see
``methodology/factory.md``).

Stage order per case:

1. ``validate`` -- :func:`src.source_table.validate_case` is ok.
2. ``maturity_before`` -- :func:`src.maturity.assess_case` level before work.
3. ``run`` -- ``src.run.main([case_dir])``, only when the configured type
   is in :data:`src.types.RUNNERS`; otherwise ``skipped_no_runner``. In
   proactive mode (``proactive_budget_seconds`` set) this stage is replaced
   by :func:`src.proactive.proactive_solve` for every non-excluded case.
4. ``verify`` -- ``methodology/verify.py`` ``main`` with ``--case <id>``.
5. ``maturity_after`` -- :func:`src.maturity.assess_case` level after verify.

Every stage is guarded: an exception is recorded as result ``"error"`` with
a short detail, the case continues with its remaining stages, and the queue
continues with the next case. A failing stage never stops the queue.

Ledger events are ``{"ts", "case_id", "stage", "result", "detail"}``:
``ts`` is a UTC ISO timestamp, ``result`` is ``pass``/``fail``/``skipped``/
``error`` for case stages (global events use ``active``/``stop``), and
``case_id`` is ``null`` for global events (kill switch, budget).

Kill switch: checked before the first case and again before each
case. If the file exists the ledger gets a ``kill_switch`` event and
the queue stops (CLI exit 3).

Budget: ``budget_seconds`` is wall-clock (monotonic) for the whole queue. It
is checked before each case with ``elapsed >= budget``, so ``0`` stops
immediately with ``processed=0``. Each in-process stage also gets a
timeout bounded by the remaining budget, enforced with ``SIGALRM`` when
``run_queue`` runs on the main thread (the CLI case); from a non-main
thread a stage cannot be interrupted this way, so the budget is then
only checked between cases, not during a hung stage. On stop the ledger
gets a ``budget_exhausted`` event and
``stopped_reason`` is ``budget_exhausted``.

Proactive mode: when ``proactive_budget_seconds`` is set (> 0), the ``run``
stage becomes :func:`src.proactive.proactive_solve` on the case directory
with ``target_level=4`` and ``proactive_max_iterations``, writing its
iteration ledger to ``<ledger>.proactive`` (a sibling file). The per-case
proactive budget is ``proactive_budget_seconds`` capped by the remaining
queue budget when ``budget_seconds`` is set; the queue budget check before
the case still wins, so a drained queue budget stops the queue instead of
starting a case. There is no ``skipped_no_runner`` shortcut in this mode:
the proactive solver decides (it reports ``skipped_no_runner`` internally,
and a typeless case typically stalls below the target). A successful solve
records ``run`` as ``pass``; any other stop records ``fail`` with the
proactive stop reason. A proactive kill-switch stop also stops the queue
with ``stopped_reason`` ``kill_switch`` (CLI exit 3). v1 is deterministic,
so a case typically reaches the target in one iteration or stalls; the
budget is a cap, not a promise of progress.

``stopped_reason`` is ``complete`` when the queue drained (or ``max_cases``
was reached), ``budget_exhausted`` or ``kill_switch`` otherwise. ``excluded``
counts every excluded case in the ranking, whether or not it was reached.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType

from src.maturity import assess_case
from src.proactive import (
    BUDGET_EXHAUSTED as PROACTIVE_BUDGET_EXHAUSTED,
    KILL_SWITCH as PROACTIVE_KILL_SWITCH,
    proactive_solve,
)
from src.run import main as _run_case_main
from src.source_table import validate_case
from src.triage import case_type, rank_cases
from src.types import RUNNERS

ROOT = Path(__file__).resolve().parents[1]
STAGE_NAMES = ("validate", "maturity_before", "run", "verify", "maturity_after")
FAILED_RESULTS = {"fail", "error"}
DETAIL_LIMIT = 300


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _append_ledger(
    ledger_path: Path,
    case_id: str | None,
    stage: str,
    result: str,
    detail: str = "",
) -> None:
    """Append one JSON event line, creating parent directories."""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    event = {
        "ts": _utc_now(),
        "case_id": case_id,
        "stage": stage,
        "result": result,
        "detail": detail[:DETAIL_LIMIT],
    }
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


class _StageTimeout(Exception):
    """Raised by the SIGALRM handler when an in-process stage overruns."""


def _inprocess_stage(
    call, timeout: float | None = None
) -> tuple[str, str]:
    """Run one stage callable in-process; return (result, short detail).

    ``call`` returns an exit-code-style int (or ``None`` for success).
    Stdout/stderr are captured and mapped to the ledger detail exactly as
    the former subprocess capture did: pass on 0, else ``exit N`` plus the
    last output line. ``timeout`` is enforced via ``SIGALRM`` only on the
    main thread (see module docstring); elsewhere it is not enforced
    during the stage. Other exceptions propagate to the caller's
    per-stage guard, which records them as ``error``.
    """
    stdout = io.StringIO()
    stderr = io.StringIO()

    def invoke() -> int:
        try:
            with (
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = call()
        except SystemExit as exit_error:
            code = exit_error.code
        return code if isinstance(code, int) else (0 if code is None else 1)

    enforce_timeout = (
        timeout is not None
        and threading.current_thread() is threading.main_thread()
        and hasattr(signal, "setitimer")
    )
    try:
        if enforce_timeout:
            def _handler(signum, frame):
                raise _StageTimeout

            previous_handler = signal.getsignal(signal.SIGALRM)
            previous_timer = signal.getitimer(signal.ITIMER_REAL)
            started = time.monotonic()
            signal.signal(signal.SIGALRM, _handler)
            signal.setitimer(signal.ITIMER_REAL, timeout)
            try:
                returncode = invoke()
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, previous_handler)
                if previous_timer[0] > 0:
                    remaining = previous_timer[0] - (time.monotonic() - started)
                    if remaining > 0:
                        signal.setitimer(
                            signal.ITIMER_REAL, remaining, previous_timer[1]
                        )
        else:
            returncode = invoke()
    except _StageTimeout:
        return "error", f"timeout after {timeout:g}s"
    if returncode == 0:
        return "pass", ""
    output = stderr.getvalue().strip() or stdout.getvalue().strip()
    last_line = output.splitlines()[-1] if output else ""
    detail = f"exit {returncode}"
    if last_line:
        detail += f": {last_line}"
    return "fail", detail


_VERIFY_MODULES: dict[Path, ModuleType] = {}


def _load_verify_module(project_root: Path) -> ModuleType:
    """Load ``<project_root>/methodology/verify.py`` once per root.

    The script's own ``ROOT``/``CASES_DIR`` then resolve inside the given
    checkout, matching the former ``cwd=project_root`` subprocess call.
    """
    path = (project_root / "methodology" / "verify.py").resolve()
    cached = _VERIFY_MODULES.get(path)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location("methodology_verify", path)
    if spec is None or spec.loader is None:
        raise OSError(f"cannot load verify script: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _VERIFY_MODULES[path] = module
    return module


def _maturity_stage(case_dir: Path) -> tuple[str, str, str]:
    """Return (summary value, ledger result, ledger detail)."""
    assessment = assess_case(case_dir)
    label = f"L{assessment.level}"
    return (
        label,
        "pass",
        f"{assessment.level_name} (unmet: {len(assessment.unmet)})",
    )


def run_queue(
    cases_dir: str | Path,
    ledger_path: str | Path,
    kill_switch_path: str | Path | None = None,
    max_cases: int | None = None,
    budget_seconds: float | None = None,
    proactive_budget_seconds: float | None = None,
    proactive_max_iterations: int = 10,
    root: str | Path | None = None,
) -> dict:
    """Run the deterministic queue and return the summary dict.

    ``root`` is the project root whose ``methodology/verify.py`` is loaded
    for the verify stage (default: this checkout). It is not the cases
    directory.

    ``proactive_budget_seconds`` (default ``None``) keeps the single-pass
    behaviour. When set it must be positive (``ValueError`` otherwise) and
    the ``run`` stage of every non-excluded case becomes
    :func:`src.proactive.proactive_solve` with that per-case budget cap,
    ``target_level=4`` and ``proactive_max_iterations``.
    """
    project_root = Path(root) if root is not None else ROOT
    cases_path = Path(cases_dir).resolve()
    if not cases_path.is_dir():
        raise ValueError(f"cases directory does not exist: {cases_path}")
    if proactive_budget_seconds is not None and proactive_budget_seconds <= 0:
        raise ValueError(
            "proactive_budget_seconds must be > 0 "
            f"(got {proactive_budget_seconds})"
        )
    ledger = Path(ledger_path)
    proactive_ledger = Path(str(ledger) + ".proactive")
    ranked = rank_cases(cases_path)
    summary = {
        "processed": 0,
        "excluded": sum(1 for item in ranked if item.excluded),
        "stopped_reason": "complete",
        "results": [],
    }

    if kill_switch_path is not None and Path(kill_switch_path).exists():
        _append_ledger(
            ledger, None, "kill_switch", "active", f"kill switch: {kill_switch_path}"
        )
        summary["stopped_reason"] = "kill_switch"
        return summary

    started = time.monotonic()

    def _remaining_timeout() -> float | None:
        if budget_seconds is None:
            return None
        return max(budget_seconds - (time.monotonic() - started), 0.1)

    for item in ranked:
        if item.excluded:
            continue
        if max_cases is not None and summary["processed"] >= max_cases:
            break
        if kill_switch_path is not None and Path(kill_switch_path).exists():
            _append_ledger(
                ledger, None, "kill_switch", "active", f"kill switch: {kill_switch_path}"
            )
            summary["stopped_reason"] = "kill_switch"
            break
        if budget_seconds is not None:
            elapsed = time.monotonic() - started
            if elapsed >= budget_seconds:
                _append_ledger(
                    ledger,
                    None,
                    "budget_exhausted",
                    "stop",
                    f"elapsed {elapsed:.3f}s >= budget {budget_seconds}s",
                )
                summary["stopped_reason"] = "budget_exhausted"
                break

        summary["processed"] += 1
        case_id = item.case_id
        case_dir = cases_path / case_id
        stages = {name: "not_run" for name in STAGE_NAMES}
        summary["results"].append({"case_id": case_id, "stages": stages})

        # validate
        try:
            report = validate_case(case_dir)
            stages["validate"] = "pass" if report.ok else "fail"
            detail = "" if report.ok else (report.errors[0] if report.errors else "")
            _append_ledger(
                ledger, case_id, "validate", stages["validate"], detail
            )
        except Exception as error:  # noqa: BLE001 - recorded, never fatal
            stages["validate"] = "error"
            _append_ledger(ledger, case_id, "validate", "error", str(error))

        # maturity_before
        try:
            value, result, detail = _maturity_stage(case_dir)
            stages["maturity_before"] = value
            _append_ledger(ledger, case_id, "maturity_before", result, detail)
        except Exception as error:  # noqa: BLE001
            stages["maturity_before"] = "error"
            _append_ledger(ledger, case_id, "maturity_before", "error", str(error))

        # run
        if proactive_budget_seconds is not None:
            case_budget = proactive_budget_seconds
            if budget_seconds is not None:
                remaining = max(
                    budget_seconds - (time.monotonic() - started), 0.0
                )
                if remaining <= 0:
                    _append_ledger(
                        ledger,
                        None,
                        "budget_exhausted",
                        "stop",
                        f"queue budget exhausted before run stage for {case_id}",
                    )
                    summary["stopped_reason"] = "budget_exhausted"
                    return summary
                case_budget = min(case_budget, remaining)
            try:
                proactive = proactive_solve(
                    case_dir,
                    case_budget,
                    target_level=4,
                    max_iterations=proactive_max_iterations,
                    ledger_path=proactive_ledger,
                    kill_switch_path=kill_switch_path,
                )
            except Exception as error:  # noqa: BLE001 - recorded, never fatal
                stages["run"] = "error"
                _append_ledger(ledger, case_id, "run", "error", str(error))
            else:
                level = f"L{proactive.final_level}"
                if proactive.success:
                    stages["run"] = "pass"
                    detail = (
                        f"proactive target_reached "
                        f"iterations={proactive.iterations} final={level}"
                    )
                    _append_ledger(ledger, case_id, "run", "pass", detail)
                elif (
                    proactive.stop_reason == PROACTIVE_BUDGET_EXHAUSTED
                    and proactive.iterations == 0
                ):
                    # Queue budget drained mid-case: a budget stop, not a
                    # run failure. Leave run/verify/maturity_after not_run.
                    _append_ledger(
                        ledger,
                        None,
                        "budget_exhausted",
                        "stop",
                        f"queue budget exhausted during {case_id} "
                        "(proactive iterations=0)",
                    )
                    summary["stopped_reason"] = "budget_exhausted"
                    return summary
                elif proactive.stop_reason == PROACTIVE_KILL_SWITCH:
                    if kill_switch_path is not None:
                        _append_ledger(
                            ledger,
                            None,
                            "kill_switch",
                            "active",
                            f"kill switch: {kill_switch_path}",
                        )
                    stages["run"] = "fail"
                    detail = (
                        f"proactive kill_switch "
                        f"iterations={proactive.iterations} final={level}"
                    )
                    if kill_switch_path is not None:
                        detail += f" (kill switch: {kill_switch_path})"
                    _append_ledger(ledger, case_id, "run", "fail", detail)
                    summary["stopped_reason"] = "kill_switch"
                    return summary
                else:
                    stages["run"] = "fail"
                    detail = (
                        f"proactive {proactive.stop_reason} "
                        f"iterations={proactive.iterations} final={level}"
                    )
                    _append_ledger(ledger, case_id, "run", "fail", detail)
        else:
            configured_type = case_type(case_dir)
            if configured_type not in RUNNERS:
                stages["run"] = "skipped_no_runner"
                _append_ledger(
                    ledger,
                    case_id,
                    "run",
                    "skipped",
                    f"type {configured_type!r} has no runner",
                )
            else:
                try:
                    result, detail = _inprocess_stage(
                        lambda case_dir=case_dir: _run_case_main([str(case_dir)]),
                        timeout=_remaining_timeout(),
                    )
                    stages["run"] = result
                    _append_ledger(ledger, case_id, "run", result, detail)
                except Exception as error:  # noqa: BLE001
                    stages["run"] = "error"
                    _append_ledger(ledger, case_id, "run", "error", str(error))

        # verify
        try:
            verify_module = _load_verify_module(project_root)
            if cases_path == (project_root / "cases").resolve():
                verify_argv = ["--case", case_id]
            else:
                verify_argv = ["--case-path", str(case_dir)]
            result, detail = _inprocess_stage(
                lambda verify_module=verify_module, verify_argv=verify_argv: verify_module.main(verify_argv),
                timeout=_remaining_timeout(),
            )
            stages["verify"] = result
            _append_ledger(ledger, case_id, "verify", result, detail)
        except Exception as error:  # noqa: BLE001
            stages["verify"] = "error"
            _append_ledger(ledger, case_id, "verify", "error", str(error))

        # maturity_after
        try:
            value, result, detail = _maturity_stage(case_dir)
            stages["maturity_after"] = value
            _append_ledger(ledger, case_id, "maturity_after", result, detail)
        except Exception as error:  # noqa: BLE001
            stages["maturity_after"] = "error"
            _append_ledger(ledger, case_id, "maturity_after", "error", str(error))

    return summary


def _has_stage_failure(summary: dict) -> bool:
    return any(
        entry["stages"].get("run") in FAILED_RESULTS
        or entry["stages"].get("verify") in FAILED_RESULTS
        for entry in summary["results"]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases-dir", default=str(ROOT / "cases"))
    parser.add_argument("--ledger", default=str(ROOT / "runs" / "factory-ledger.jsonl"))
    parser.add_argument("--kill-switch", default=str(ROOT / "STOP"))
    parser.add_argument("--max-cases", type=int, default=None)
    parser.add_argument("--budget-seconds", type=float, default=None)
    parser.add_argument("--proactive-budget-seconds", type=float, default=None)
    parser.add_argument("--proactive-max-iterations", type=int, default=10)
    options = parser.parse_args(argv)

    if not Path(options.cases_dir).is_dir():
        print(f"error: cases directory does not exist: {options.cases_dir}", file=sys.stderr)
        return 2
    if (
        options.proactive_budget_seconds is not None
        and options.proactive_budget_seconds <= 0
    ):
        print(
            "error: --proactive-budget-seconds must be > 0 "
            f"(got {options.proactive_budget_seconds})",
            file=sys.stderr,
        )
        return 2
    summary = run_queue(
        cases_dir=options.cases_dir,
        ledger_path=options.ledger,
        kill_switch_path=options.kill_switch,
        max_cases=options.max_cases,
        budget_seconds=options.budget_seconds,
        proactive_budget_seconds=options.proactive_budget_seconds,
        proactive_max_iterations=options.proactive_max_iterations,
    )
    print(json.dumps(summary, sort_keys=True))
    if summary["stopped_reason"] == "kill_switch":
        return 3
    if _has_stage_failure(summary):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
