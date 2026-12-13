"""Filesystem-derived baseline metrics (P0).

Run::

    python -m src.metrics

Prints ONE JSON object to stdout. Every value is computed from the
filesystem at run time. No total is hardcoded.

Fields:

- ``cases_total``: case directories under ``cases/``.
- ``cases_with_sources``: cases with at least 1 data row in
  ``sources.csv``.
- ``real_cases_at_l2_plus``: non-synthetic cases at L2 or higher
  (maturity from :mod:`src.maturity`). A case is synthetic if
  ``case-config.json`` has ``synthetic == True``, or its ``label``
  value contains ``SYNTHETIC``, or ``claim.md`` contains ``SYNTHETIC``
  (case-insensitive). This v1 rule is a documented proxy.
- ``cases_by_level``: count by computed level, keys "0".."4".
- ``mystery_types``: sorted distinct types. Type is
  ``case-config.json`` ``type`` when present and non-empty; otherwise
  ``wreck-matching``. The default is derived from the existing cases:
  both current cases originate as wreck matching (the wizard intake
  default kind) and no current ``case-config.json`` carries a
  ``type`` field.
- ``connectors_total``: ``src/connectors/*.py`` excluding
  ``__init__.py``.
- ``live_connectors``: conservative static check, no network call.
  A connector counts as live only if it defines a top-level public
  function whose name contains ``search``, ``fetch`` or ``download``
  and whose source does not contain ``NotImplemented`` (this covers
  ``LiveApiNotImplemented``) and whose name does not contain
  ``stub``. Local parse/normalise/import functions are not live
  connectors: they do not fetch. The check can under-count a future
  live connector (conservative), never over-count a stub. Today it
  yields 0: ``trove_stub.search`` raises ``LiveApiNotImplemented``,
  ``weather_import.fetch_bom_stub`` and
  ``ausseabed_import.download_survey_stub`` raise
  ``NotImplementedError``, and ``shipwreck_register_import`` has no
  fetch/search/download function. ``trove_client.TroveClient.search``
  is a method, not a top-level function, so the live-capable client
  is not counted either (it stays inert without ``TROVE_API_KEY``).
- ``ledger_cases`` / ``ledger_events``: distinct cases named by either
  ledger source (per-case ``agent/ledger.jsonl`` solve ledgers, plus the
  factory ledger when ``factory_ledger`` is passed and case-attributed
  via ``case_id``) and the events read from them. Global factory events
  (``case_id`` is ``null``) count toward events, not cases.
- ``ledger_hours``: wall span of those events, from the first to the last
  ``ts`` across both sources. A run too short to span a second reports 0.0.
- ``sources_verified``: source rows whose quote verifies against its
  excerpt, counted only for cases that carry a ledger in either source
  and whose case directory is present under ``cases_dir``. A factory-only
  case whose directory is absent is skipped: there is no local
  ``sources.csv`` or excerpt to quote-verify, so its rows cannot be
  counted honestly. A case named by both sources is counted once.
- ``sources_verified_per_budget``: verified rows divided by the ledger span
  in 30-minute budgets (``BUDGET_SECONDS``). ``None`` when no ledger exists
  or the span is zero: an absent measurement is reported as absent, never
  as a flattering rate.
- ``iterations_with_progress``: ledger events whose ``progress`` is true.
- ``verifier_checks`` / ``verifier_reject_rate``: verification-stage
  outcomes recorded in the ledgers (both the solve-loop ``stages`` shape
  and the orchestrator ``stage``/``result`` shape, including factory
  ``validate``/``verify``/``maturity_*`` stages) and the share that
  failed. This is the slop meter: a rising rate means agent output is
  being rejected more often.
- ``benchmark_cases`` / ``benchmark_freeze_ready`` / ``benchmark_frozen`` /
  ``benchmark_not_freezable`` / ``benchmark_leak_clean``: the
  :mod:`src.benchmark` summary. ``frozen`` counts human-signed labels only;
  a script can raise the ready count and never the signed count. All are
  ``None`` when no benchmark manifest is readable, so an absent benchmark
  cannot read as zero.
- ``run_case_loc_total``: total lines in ``cases/*/run_case.py``.
- ``loc_cases_runnable``: number of cases containing a ``run_case.py``.
- ``loc_per_case``: ``run_case_loc_total / loc_cases_runnable`` (0 if
  no case has a runner). Per runnable case, matching the plan
  baseline: adding an empty case must not dilute the figure.
  Retired in P1: per-case runners no longer exist (the generic
  ``src.run`` replaced them), so these fields are 0 today. They are
  kept, marked retired, so the baseline fields do not silently
  disappear.
"""

from __future__ import annotations

import ast
import csv
import json
from pathlib import Path

from src.benchmark import build_report
from src.maturity import MAX_AUTO_LEVEL, assess_all
from src.quote_verifier import verify_case_quotes

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "cases"
CONNECTORS_DIR = ROOT / "src" / "connectors"
BENCHMARK_MANIFEST = ROOT / "benchmark" / "manifest.json"
BENCHMARK_CASES = ROOT / "benchmark" / "cases"
FACTORY_LEDGER = ROOT / "runs" / "factory-ledger.jsonl"

# The solve loop's budget unit: one 30-minute run.
BUDGET_SECONDS = 1800.0
VERIFIER_STAGE_HINTS = ("verify", "validate", "sceptic", "maturity")

LIVE_FUNCTION_HINTS = ("search", "fetch", "download")
DEFAULT_TYPE = "wreck-matching"


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _load_config(case_dir: Path) -> dict | None:
    """Case config, ``{}`` when absent, ``None`` when present but unreadable.

    Metrics must not silently drop a case's type or its synthetic flag, so
    an unreadable config is returned as ``None`` and the caller names it.
    """
    path = case_dir / "case-config.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(_read_text(path))
    except (ValueError, OSError):
        return None
    return data if isinstance(data, dict) else {}


def _source_row_count(case_dir: Path) -> int | None:
    """Data rows in sources.csv; ``None`` when present but unreadable."""
    path = case_dir / "sources.csv"
    if not path.is_file():
        return 0
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            rows = [
                row
                for row in csv.DictReader(handle)
                if any((value or "").strip() for value in (row or {}).values())
            ]
    except (OSError, csv.Error, UnicodeDecodeError):
        return None
    return len(rows)


def _is_synthetic(case_dir: Path, config: dict | None = None) -> bool:
    if config is None:
        config = _load_config(case_dir)
    if config is None:
        # An unreadable config must not be read as "not synthetic": the
        # claim.md fallback decides, and the case is named in the metrics
        # report regardless.
        return "synthetic" in _read_text(case_dir / "claim.md").lower()
    if config.get("synthetic") is True:
        return True
    if "synthetic" in str(config.get("label", "")).lower():
        return True
    return "synthetic" in _read_text(case_dir / "claim.md").lower()


def _mystery_type(case_dir: Path, config: dict | None = None) -> str:
    if config is None:
        config = _load_config(case_dir)
    if config is None:
        return DEFAULT_TYPE
    value = str(config.get("type", "")).strip()
    return value or DEFAULT_TYPE


def _case_problems(
    case_dirs: list[Path], assessed: dict,
) -> dict[str, list[str]]:
    """Per-case unreadable files, so metrics failures are named, not hidden.

    Every case whose config or sources.csv exists but cannot be read is
    listed. The headline counts stay as computed; the names travel
    alongside them, so a reader can see which case a dropped count came
    from.
    """
    problems: dict[str, list[str]] = {}
    for case_dir in case_dirs:
        issues: list[str] = []
        if _load_config(case_dir) is None:
            issues.append("case-config.json unreadable")
        if _source_row_count(case_dir) is None:
            issues.append("sources.csv unreadable")
        if issues:
            problems[case_dir.name] = issues
    return problems


def _connector_files(connectors_dir: Path) -> list[Path]:
    if not connectors_dir.is_dir():
        return []
    return sorted(
        path
        for path in connectors_dir.glob("*.py")
        if path.name != "__init__.py" and path.is_file()
    )


def _is_live_connector(path: Path) -> bool:
    """Conservative static check; see module docstring. Never calls network."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(text)
    except (OSError, SyntaxError, ValueError):
        return False
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
            continue
        lowered = node.name.lower()
        if not any(hint in lowered for hint in LIVE_FUNCTION_HINTS):
            continue
        if "stub" in lowered:
            continue
        segment = ast.get_source_segment(text, node) or ""
        if "NotImplemented" in segment:
            continue
        return True
    return False


def _run_case_lines(case_dirs: list[Path]) -> tuple[int, int]:
    """Return (total runner lines, cases containing a runner)."""
    total = 0
    runnable = 0
    for case_dir in case_dirs:
        runner = case_dir / "run_case.py"
        if runner.is_file():
            runnable += 1
            total += len(_read_text(runner).splitlines())
    return total, runnable


def _ledger_files(case_dirs: list[Path]) -> list[tuple[Path, Path]]:
    """Case directories that carry a solve-loop ledger."""
    found = []
    for case_dir in case_dirs:
        path = case_dir / "agent" / "ledger.jsonl"
        if path.is_file():
            found.append((case_dir, path))
    return found


def _parse_timestamp(value: object) -> float | None:
    """Seconds since the epoch from an ISO timestamp, else None."""
    from datetime import datetime

    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _verification_outcomes(event: dict) -> list[str]:
    """Result strings of the verification stages named in one ledger event.

    Two ledger shapes exist: the solve loop writes a ``stages`` mapping,
    the orchestrator writes one ``stage``/``result`` pair per line. Both
    are read here so a metric does not depend on which loop ran.
    """
    outcomes: list[str] = []
    stages = event.get("stages")
    if isinstance(stages, dict):
        for stage, result in stages.items():
            if any(hint in str(stage).lower() for hint in VERIFIER_STAGE_HINTS):
                outcomes.append(str(result))
    stage = event.get("stage")
    if isinstance(stage, str) and any(
        hint in stage.lower() for hint in VERIFIER_STAGE_HINTS
    ):
        outcomes.append(str(event.get("result")))
    return outcomes


def _ledger_events(path: Path):
    """Yield parsed dict events from one JSONL ledger.

    Blank and malformed lines are skipped, as before: a broken line must
    not hide the readable events around it. An unreadable file yields
    nothing, so an absent factory ledger reads as an absent measurement.
    """
    try:
        text = _read_text(path)
    except OSError:
        return
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def _ledger_metrics(
    case_dirs: list[Path],
    cases_path: Path,
    factory_ledger: str | Path | None = None,
) -> dict:
    """Research yield and verifier rejection, read from the loop ledgers.

    Per-case solve ledgers and the factory ledger (when given) are merged:
    ``ledger_cases`` is the union of cases named by either source,
    timestamps span both, and ``sources_verified`` counts each present
    case once. A factory-only case whose directory is absent from
    ``cases_path`` contributes its events, checks and case name, but no
    verified rows: without its local ``sources.csv`` and excerpts there
    is nothing to quote-verify.

    ``sources_verified_per_budget`` is the count of source rows whose
    quote verifies against its excerpt, divided by the ledger's wall time
    in 30-minute budgets. It is ``None`` when no ledger exists or the
    ledger has no usable span: an absent measurement is reported as
    absent, never as zero yield.
    """
    events = 0
    progress_events = 0
    verifier_checks = 0
    verifier_failures = 0
    verified_rows = 0
    stamps: list[float] = []
    cases_with_ledger: set[str] = set()
    verified_cases: set[str] = set()
    case_dirs_by_name = {case_dir.name: case_dir for case_dir in case_dirs}

    def count_verified(case_dir: Path) -> None:
        nonlocal verified_rows
        if case_dir.name in verified_cases:
            return
        verified_cases.add(case_dir.name)
        report = verify_case_quotes(case_dir)
        verified_rows += max(0, report.rows_checked - len(report.failures))

    def tally(event: dict) -> None:
        nonlocal events, progress_events, verifier_checks, verifier_failures
        events += 1
        stamp = _parse_timestamp(event.get("ts"))
        if stamp is not None:
            stamps.append(stamp)
        if event.get("progress") is True:
            progress_events += 1
        for outcome in _verification_outcomes(event):
            verifier_checks += 1
            lowered = outcome.lower()
            if lowered.startswith("fail") or lowered.startswith("error"):
                verifier_failures += 1

    for case_dir, path in _ledger_files(case_dirs):
        cases_with_ledger.add(case_dir.name)
        count_verified(case_dir)
        for event in _ledger_events(path):
            tally(event)

    if factory_ledger is not None:
        factory_path = Path(factory_ledger)
        if factory_path.is_file():
            for event in _ledger_events(factory_path):
                tally(event)
                case_id = event.get("case_id")
                if not isinstance(case_id, str) or not case_id.strip():
                    continue
                case_id = case_id.strip()
                cases_with_ledger.add(case_id)
                case_dir = case_dirs_by_name.get(case_id)
                if case_dir is None and Path(case_id).name == case_id:
                    # A simple name only: a ledger-supplied "../x" must
                    # not resolve outside cases_path.
                    candidate = cases_path / case_id
                    case_dir = candidate if candidate.is_dir() else None
                if case_dir is not None:
                    count_verified(case_dir)

    span = (max(stamps) - min(stamps)) if len(stamps) > 1 else 0.0
    return {
        "ledger_cases": len(cases_with_ledger),
        "ledger_events": events,
        "ledger_hours": round(span / 3600.0, 3),
        "iterations_with_progress": progress_events,
        "sources_verified": verified_rows,
        # A rate needs at least one budget unit of span to mean anything:
        # a one-second factory run would otherwise report tens of thousands
        # of sources per budget. Shorter spans report None (absent
        # measurement), per this module's honesty convention.
        "sources_verified_per_budget": (
            round(verified_rows / (span / BUDGET_SECONDS), 3)
            if span >= BUDGET_SECONDS
            else None
        ),
        "verifier_checks": verifier_checks,
        "verifier_reject_rate": (
            round(verifier_failures / verifier_checks, 3)
            if verifier_checks
            else None
        ),
    }


def _benchmark_metrics(
    manifest_path: str | Path | None, cases_dir: str | Path | None
) -> dict:
    """Freeze and leak state of the retrodiction benchmark, or ``None``s.

    ``benchmark_frozen`` is the number of human-signed labels; a script can
    only ever raise ``benchmark_freeze_ready``.
    """
    keys = {
        "benchmark_cases": None,
        "benchmark_freeze_ready": None,
        "benchmark_frozen": None,
        "benchmark_not_freezable": None,
        "benchmark_leak_clean": None,
    }
    if manifest_path is None or cases_dir is None:
        return keys
    manifest = Path(manifest_path)
    cases = Path(cases_dir)
    if not manifest.is_file() or not cases.is_dir():
        return keys
    summary = build_report(manifest, cases)["summary"]
    return {
        "benchmark_cases": summary["cases"],
        "benchmark_freeze_ready": summary["freeze_ready_pending_signoff"],
        "benchmark_frozen": summary["frozen"],
        "benchmark_not_freezable": summary["not_freezable"],
        "benchmark_leak_clean": summary["leak_clean"],
    }


def compute_metrics(
    cases_dir: str | Path | None = None,
    connectors_dir: str | Path | None = None,
    benchmark_manifest: str | Path | None = BENCHMARK_MANIFEST,
    benchmark_cases_dir: str | Path | None = BENCHMARK_CASES,
    factory_ledger: str | Path | None = None,
) -> dict:
    """Compute all P0 metrics from the filesystem."""
    cases_path = Path(cases_dir) if cases_dir is not None else CASES_DIR
    connectors_path = (
        Path(connectors_dir) if connectors_dir is not None else CONNECTORS_DIR
    )
    case_dirs = (
        sorted(
            (child for child in cases_path.iterdir() if child.is_dir()),
            key=lambda item: item.name,
        )
        if cases_path.is_dir()
        else []
    )
    assessments = {item.case_id: item for item in assess_all(cases_path)}

    cases_by_level = {level: 0 for level in range(MAX_AUTO_LEVEL + 1)}
    for item in assessments.values():
        cases_by_level[item.level] += 1

    real_at_l2_plus = sum(
        1
        for case_dir in case_dirs
        if case_dir.name in assessments
        and assessments[case_dir.name].level >= 2
        and not _is_synthetic(case_dir)
    )
    case_problems = _case_problems(case_dirs, assessments)

    connectors = _connector_files(connectors_path)
    loc_total, loc_runnable = _run_case_lines(case_dirs)
    cases_total = len(case_dirs)

    readable_source_counts = [
        count
        for case_dir in case_dirs
        if (count := _source_row_count(case_dir)) is not None
    ]
    return {
        "cases_total": cases_total,
        "cases_with_sources": sum(1 for count in readable_source_counts if count >= 1),
        "case_problems": case_problems,
        "real_cases_at_l2_plus": real_at_l2_plus,
        "cases_by_level": cases_by_level,
        "mystery_types": sorted({_mystery_type(d) for d in case_dirs}),
        "connectors_total": len(connectors),
        "live_connectors": sum(1 for p in connectors if _is_live_connector(p)),
        "run_case_loc_total": loc_total,
        "loc_cases_runnable": loc_runnable,
        "loc_per_case": (loc_total / loc_runnable) if loc_runnable else 0,
        **_ledger_metrics(case_dirs, cases_path, factory_ledger),
        **_benchmark_metrics(benchmark_manifest, benchmark_cases_dir),
    }


def main() -> int:
    factory_ledger = FACTORY_LEDGER if FACTORY_LEDGER.is_file() else None
    print(
        json.dumps(compute_metrics(factory_ledger=factory_ledger), sort_keys=True)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
