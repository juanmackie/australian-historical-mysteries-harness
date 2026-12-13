"""Deterministic case triage: machine-scored priority for the factory queue (P5, v1).

The five CASEBOOK axes are scored 1-5 by a human. This module computes
machine-checkable **proxies** in the range 0..1 from case files. They are
proxies, not the CASEBOOK human scores: a case can look bounded and
falsifiable here and still need a human to judge it.

Axes (all 0..1 except where noted):

- ``boundedness``: 1.0 when ``case-config.json`` has a ``type`` in
  :data:`src.types.RUNNERS` (a known plugin bounds the solver), else 0.3.
- ``data_availability``: 1.0 when ``sources.csv`` has >=3 data rows AND
  every quote passes :func:`src.quote_verifier.verify_case_quotes`;
  0.5 when it has >=1 data row (including rows whose quotes cannot be
  verified); 0.1 with no rows or no ``sources.csv``.
- ``falsifiability``: 1.0 when ``hypotheses.md`` states a falsifier
  under :func:`src.maturity.has_falsifier` (negated mentions such as
  "unfalsifiable" do not count; the same rule as maturity L1), else 0.0.
- ``reconstructability``: with a known type, 1.0 when
  ``results/ranked.csv`` or ``results/sightings_ranked.csv`` has >=1 data
  row, else 0.5; unknown type 0.2.
- ``ethics_risk``: 1.0 when maturity's consultation gate is set, else 0.0.
  It is a risk axis: the priority multiplies by ``1 - ethics_risk``.
- ``expected_info_gain``: ``(5 - level) / 5`` with the maturity level
  capped at :data:`src.maturity.MAX_AUTO_LEVEL`. It stays above zero at
  the cap (L4 -> 0.2) so the priority never hides a case at zero.
- ``est_cost``: 1.0 constant in v1. Token/time cost is not measured until
  real pilot cases run, so it cannot yet differentiate cases.

Priority::

    priority = boundedness * data_availability * falsifiability
             * reconstructability * (1 - ethics_risk)
             * expected_info_gain / est_cost

Exclusion: a case is removed from the queue (not merely ranked low)
when ``ethics_risk >= 0.99`` (consultation gate) or
``falsifiability == 0.0``. ``exclusion_reasons`` names the rule(s), and
an excluded case gets priority 0.0.

:func:`rank_cases` orders non-excluded cases by maturity level
ascending first (advance the least-mature cases first), then
``(-priority, case_id)`` within a level. Excluded cases have priority
0.0 and sort after every non-excluded case (case-id order among
themselves). Priority alone would rank finished L4 cases first
because their data/reconstructability axes are maximal; the level
ordering prevents spending the queue budget re-running completed
cases.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

from src.maturity import MAX_AUTO_LEVEL, assess_case, has_falsifier
from src.quote_verifier import verify_case_quotes
from src.types import RUNNERS

EXCLUDED_PRIORITY = 0.0
ETHICS_EXCLUSION_THRESHOLD = 0.99
EST_COST_V1 = 1.0

AXIS_NAMES = (
    "boundedness",
    "data_availability",
    "falsifiability",
    "reconstructability",
    "ethics_risk",
    "expected_info_gain",
    "est_cost",
)


@dataclass(frozen=True)
class TriageResult:
    """One case's triage score. See the module docstring for the axes."""

    case_id: str
    priority: float
    excluded: bool
    exclusion_reasons: tuple[str, ...]
    axes: dict[str, float]
    level: int = 0


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def load_case_config(case_dir: str | Path) -> dict | None:
    """Case configuration, ``{}`` when absent, ``None`` when present but bad.

    A malformed config must not read as "no config": queue triage would
    then score the case as unconfigured with no trace of why. ``None`` is
    the named state, and callers record it.
    """
    path = Path(case_dir) / "case-config.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(_read_text(path))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else {}


def case_type(case_dir: str | Path) -> str | None:
    """Configured type, stripped; ``""`` when absent, ``None`` when unreadable.

    ``None`` is the named state for a present-but-malformed config, and it
    is falsy for the callers that only ask "does this case have a runner".
    """
    config = load_case_config(case_dir)
    if config is None:
        return None
    value = config.get("type")
    return value.strip() if isinstance(value, str) else ""


def _data_rows(path: Path) -> list[dict[str, str]]:
    """Data rows of a CSV file (header excluded); [] if missing/unreadable."""
    if not path.is_file():
        return []
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            return [
                row
                for row in csv.DictReader(handle)
                if any((value or "").strip() for value in (row or {}).values())
            ]
    except (OSError, csv.Error, UnicodeDecodeError):
        return []


def _has_ranked_rows(case_dir: Path) -> bool:
    return bool(
        _data_rows(case_dir / "results" / "ranked.csv")
        or _data_rows(case_dir / "results" / "sightings_ranked.csv")
    )


def _data_availability(case_dir: Path, quote_report=None) -> float:
    rows = _data_rows(case_dir / "sources.csv")
    if not rows:
        return 0.1
    if quote_report is None:
        quote_report = verify_case_quotes(case_dir)
    if len(rows) >= 3 and quote_report.ok:
        return 1.0
    return 0.5


def triage_case(case_dir: str | Path) -> TriageResult:
    """Score one case directory from its files.

    Raises ``ValueError`` if ``case_dir`` is not an existing directory
    (the same contract as :func:`src.maturity.assess_case`).
    """
    path = Path(case_dir)
    # One quote verification shared by maturity L2 and the
    # data_availability axis (assess_case would otherwise re-run it).
    quote_report = verify_case_quotes(path)
    assessment = assess_case(path, quote_report=quote_report)
    known_type = case_type(path) in RUNNERS
    falsifiable = has_falsifier(_read_text(path / "hypotheses.md"))
    ethics_risk = 1.0 if assessment.consultation_required else 0.0

    axes = {
        "boundedness": 1.0 if known_type else 0.3,
        "data_availability": _data_availability(path, quote_report),
        "falsifiability": 1.0 if falsifiable else 0.0,
        "reconstructability": (
            (1.0 if _has_ranked_rows(path) else 0.5) if known_type else 0.2
        ),
        "ethics_risk": ethics_risk,
        "expected_info_gain": (
            5 - min(assessment.level, MAX_AUTO_LEVEL)
        ) / 5,
        "est_cost": EST_COST_V1,
    }

    reasons: list[str] = []
    if load_case_config(path) is None:
        reasons.append("case-config.json unreadable")
    if ethics_risk >= ETHICS_EXCLUSION_THRESHOLD:
        reasons.append("consultation_required")
    if axes["falsifiability"] == 0.0:
        reasons.append("no_falsifier")
    excluded = bool(reasons)

    priority = 1.0
    for name in (
        "boundedness",
        "data_availability",
        "falsifiability",
        "reconstructability",
    ):
        priority *= axes[name]
    priority *= 1.0 - axes["ethics_risk"]
    priority *= axes["expected_info_gain"]
    priority /= axes["est_cost"]
    if excluded:
        priority = EXCLUDED_PRIORITY

    return TriageResult(
        case_id=path.name,
        priority=priority,
        excluded=excluded,
        exclusion_reasons=tuple(reasons),
        axes=axes,
        level=assessment.level,
    )


def rank_cases(cases_dir: str | Path) -> list[TriageResult]:
    """Triage every direct child directory in queue order.

    Non-excluded cases sort by ``(level, -priority, case_id)`` so the
    queue advances least-mature cases first; excluded cases (priority
    0.0) sort last. Returns [] when ``cases_dir`` is missing or not a
    directory.
    """
    base = Path(cases_dir)
    if not base.is_dir():
        return []
    results = []
    for child in sorted(base.iterdir(), key=lambda item: item.name):
        if not child.is_dir() or child.name.startswith("."):
            continue
        try:
            results.append(triage_case(child))
        except (ValueError, OSError) as exc:
            # Per-case isolation: a case removed mid-scan must not break
            # ranking for every other case. The failure is still recorded,
            # as an excluded zero-priority entry naming the case, so a
            # broken case no longer disappears from the queue silently.
            results.append(
                TriageResult(
                    case_id=child.name,
                    priority=0.0,
                    excluded=True,
                    exclusion_reasons=(f"unrankable: {exc}",),
                    axes={
                        "boundedness": 0.0,
                        "data_availability": 0.0,
                        "falsifiability": 0.0,
                        "reconstructability": 0.0,
                        "ethics_risk": 1.0,
                        "expected_info_gain": 0.0,
                        "est_cost": EST_COST_V1,
                    },
                    level=0,
                )
            )
    return sorted(
        results,
        key=lambda item: (item.excluded, item.level, -item.priority, item.case_id),
    )
