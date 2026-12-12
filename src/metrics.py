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

from src.maturity import MAX_AUTO_LEVEL, assess_all

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "cases"
CONNECTORS_DIR = ROOT / "src" / "connectors"

LIVE_FUNCTION_HINTS = ("search", "fetch", "download")
DEFAULT_TYPE = "wreck-matching"


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _load_config(case_dir: Path) -> dict:
    path = case_dir / "case-config.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(_read_text(path))
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _source_row_count(case_dir: Path) -> int:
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
        return 0
    return len(rows)


def _is_synthetic(case_dir: Path) -> bool:
    config = _load_config(case_dir)
    if config.get("synthetic") is True:
        return True
    if "synthetic" in str(config.get("label", "")).lower():
        return True
    return "synthetic" in _read_text(case_dir / "claim.md").lower()


def _mystery_type(case_dir: Path) -> str:
    value = str(_load_config(case_dir).get("type", "")).strip()
    return value or DEFAULT_TYPE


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


def compute_metrics(
    cases_dir: str | Path | None = None,
    connectors_dir: str | Path | None = None,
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

    connectors = _connector_files(connectors_path)
    loc_total, loc_runnable = _run_case_lines(case_dirs)
    cases_total = len(case_dirs)

    return {
        "cases_total": cases_total,
        "cases_with_sources": sum(
            1 for case_dir in case_dirs if _source_row_count(case_dir) >= 1
        ),
        "real_cases_at_l2_plus": real_at_l2_plus,
        "cases_by_level": cases_by_level,
        "mystery_types": sorted({_mystery_type(d) for d in case_dirs}),
        "connectors_total": len(connectors),
        "live_connectors": sum(1 for p in connectors if _is_live_connector(p)),
        "run_case_loc_total": loc_total,
        "loc_cases_runnable": loc_runnable,
        "loc_per_case": (loc_total / loc_runnable) if loc_runnable else 0,
    }


def main() -> int:
    print(json.dumps(compute_metrics(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
