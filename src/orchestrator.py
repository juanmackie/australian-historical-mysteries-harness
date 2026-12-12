"""Deterministic factory orchestrator (P5, v1).

``run_queue`` ranks the case directories with :func:`src.triage.rank_cases`
and advances each non-excluded case through fixed stages, appending one JSON
object per stage event to a run ledger. v1 has **no** LLM or agent roles:
every stage is a deterministic file check or a subprocess of an existing
module. Role agents, leases across machines and the Sceptic stage are later
work (see ``methodology/factory.md``).

Stage order per case:

1. ``validate`` -- :func:`src.source_table.validate_case` is ok.
2. ``maturity_before`` -- :func:`src.maturity.assess_case` level before work.
3. ``run`` -- ``python -m src.run <case_id>``, only when the configured type
   is in :data:`src.types.RUNNERS`; otherwise ``skipped_no_runner``.
4. ``verify`` -- ``python methodology/verify.py --case <case_id>``.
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
immediately with ``processed=0``. Each subprocess stage also gets a
timeout bounded by the remaining budget, so a hung case cannot ignore
the budget. On stop the ledger gets a ``budget_exhausted`` event and
``stopped_reason`` is ``budget_exhausted``.

``stopped_reason`` is ``complete`` when the queue drained (or ``max_cases``
was reached), ``budget_exhausted`` or ``kill_switch`` otherwise. ``excluded``
counts every excluded case in the ranking, whether or not it was reached.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from src.maturity import assess_case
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


def _subprocess_stage(
    argv: list[str], cwd: Path, timeout: float | None = None
) -> tuple[str, str]:
    """Run one stage command; return (result, short detail)."""
    try:
        completed = subprocess.run(
            argv, cwd=str(cwd), capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return "error", f"timeout after {timeout:g}s"
    except OSError as error:
        return "error", f"cannot start {argv[0]}: {error}"
    if completed.returncode == 0:
        return "pass", ""
    output = (completed.stderr or "").strip() or (completed.stdout or "").strip()
    last_line = output.splitlines()[-1] if output else ""
    detail = f"exit {completed.returncode}"
    if last_line:
        detail += f": {last_line}"
    return "fail", detail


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
    root: str | Path | None = None,
) -> dict:
    """Run the deterministic queue and return the summary dict.

    ``root`` is the project root used as the subprocess working directory
    (default: this checkout). It is not the cases directory.
    """
    project_root = Path(root) if root is not None else ROOT
    cases_path = Path(cases_dir).resolve()
    if not cases_path.is_dir():
        raise ValueError(f"cases directory does not exist: {cases_path}")
    ledger = Path(ledger_path)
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
                result, detail = _subprocess_stage(
                    [sys.executable, "-m", "src.run", str(case_dir)],
                    project_root,
                    timeout=_remaining_timeout(),
                )
                stages["run"] = result
                _append_ledger(ledger, case_id, "run", result, detail)
            except Exception as error:  # noqa: BLE001
                stages["run"] = "error"
                _append_ledger(ledger, case_id, "run", "error", str(error))

        # verify
        try:
            if cases_path == (project_root / "cases").resolve():
                verify_argv = [
                    sys.executable,
                    "methodology/verify.py",
                    "--case",
                    case_id,
                ]
            else:
                verify_argv = [
                    sys.executable,
                    "methodology/verify.py",
                    "--case-path",
                    str(case_dir),
                ]
            result, detail = _subprocess_stage(
                verify_argv, project_root, timeout=_remaining_timeout()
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
    options = parser.parse_args(argv)

    if not Path(options.cases_dir).is_dir():
        print(f"error: cases directory does not exist: {options.cases_dir}", file=sys.stderr)
        return 2
    summary = run_queue(
        cases_dir=options.cases_dir,
        ledger_path=options.ledger,
        kill_switch_path=options.kill_switch,
        max_cases=options.max_cases,
        budget_seconds=options.budget_seconds,
    )
    print(json.dumps(summary, sort_keys=True))
    if summary["stopped_reason"] == "kill_switch":
        return 3
    if _has_stage_failure(summary):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
