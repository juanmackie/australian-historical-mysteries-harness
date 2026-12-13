"""Filesystem-derived case maturity (P0, v1).

Code computes maturity from case files. Agents never declare it.

Auto cap: computed level never exceeds 4 (Contested). L5 (Review-ready,
human audit) and L6 (Resolved, human only) are documented human gates.
Code does not grant them in v1.

Levels count only in order. ``unmet`` lists every missing criterion for
the next level only (the first level that does not pass). At the L4 cap
``unmet`` is empty: no machine-checkable criteria remain in v1.

Simplified v1 machine-checkable rules:

- L0 Queued: the case directory exists under ``cases/``.
- L1 Scoped: ``claim.md`` exists with non-empty text;
  ``hypotheses.md`` contains a falsifier (see below); and the
  consultation gate is clear. If consultation is required the case is
  capped at L0 and never advances past scoping.
- L2 Sourced: at least 3 data rows in ``sources.csv``; at least 2
  distinct ``observer_or_publication`` values; non-empty
  ``verbatim_quote`` and ``locator`` on every row; AND every quote
  passes ``src.quote_verifier.verify_case_quotes`` (excerpt inside the
  case dir, ``file_hash_sha256`` present and matching). Fabrication
  cannot reach L2. The distinct-count is a v1 independence proxy only.
  Syndication detection is P2 work.
- L3 Modelled: ``results/ranked.csv`` or
  ``results/sightings_ranked.csv`` exists with at least 1 data row and
  ``case-config.json`` exists and parses as JSON.
- L4 Contested: ``verification/sceptic-report.md`` exists and is
  non-empty.

Consultation detection mirrors ``src/wizard.py`` exactly
(``**CONSULTATION REQUIRED.**`` or a standalone marker line), so a
prose mention of the marker -- for example the Case 001 template,
which explains that such material triggers the gate -- does not by
itself gate the case.

Falsifier detection: :func:`has_falsifier` — a case-insensitive
``falsif`` occurrence that is not negated (``unfalsifiable`` or a
``no``/``not``/``never``/``none`` within the preceding words does not
count). This covers "falsifier" and the repo template field
``test_that_could_falsify_it`` used in Cases 000 and 001.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from src.quote_verifier import verify_case_quotes

LEVEL_NAMES = (
    "Queued",       # L0
    "Scoped",       # L1
    "Sourced",      # L2
    "Modelled",     # L3
    "Contested",    # L4
    "Review-ready", # L5 -- human gate, never granted by code in v1
    "Resolved",     # L6 -- human only, never granted by code in v1
)
MAX_AUTO_LEVEL = 4


@dataclass(frozen=True)
class MaturityAssessment:
    case_id: str
    level: int
    level_name: str
    unmet: list[str] = field(default_factory=list)
    consultation_required: bool = False


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _consultation_required(claim_text: str) -> bool:
    """Mirror ``src.wizard._consultation_required`` exactly."""
    if "**CONSULTATION REQUIRED.**" in claim_text:
        return True
    return any(
        line.strip().strip("*# ").upper() == "CONSULTATION REQUIRED"
        for line in claim_text.splitlines()
    )


def _source_rows(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        rows = []
        for raw in csv.DictReader(handle):
            row = {key: (value or "").strip() for key, value in (raw or {}).items() if key}
            if any(row.values()):
                rows.append(row)
    return rows


def _data_rows(path: Path) -> list[dict[str, str]]:
    """Data rows of a CSV file (header excluded).

    A missing file is an empty table, which is a legitimate state: a
    template case has headers only. An unreadable or undecodable file is
    not an empty table, and ``_source_rows`` raises; the assessment
    records that as an unmet criterion rather than as "no sources" so a
    broken file can never read as a clean downgrade.
    """
    if not path.is_file():
        return []
    return _source_rows(path)


def has_falsifier(text: str) -> bool:
    """True iff ``text`` states a falsifier (not merely mentions the stem).

    Occurrences of ``falsif`` preceded by ``un`` (as in
    "unfalsifiable") or by a negation (``no``/``not``/``never``/
    ``none`` within the preceding words of the same sentence) do not
    count; any other occurrence does.
    """
    lower = (text or "").lower()
    for match in re.finditer(r"falsif", lower):
        prefix = lower[max(0, match.start() - 40) : match.start()]
        if prefix.endswith("un"):
            continue
        if re.search(r"\b(no|not|never|none)\b[^.\n]*$", prefix):
            continue
        return True
    return False


def _level_reasons(
    case_dir: Path, consultation_required: bool, quote_report=None
) -> dict[int, list[str]]:
    """Missing-criterion reasons per level; empty list means the level passes."""
    reasons: dict[int, list[str]] = {1: [], 2: [], 3: [], 4: []}

    # L1 Scoped
    claim_text = _read_text(case_dir / "claim.md")
    if not claim_text.strip():
        reasons[1].append(
            "L1 Scoped: claim.md missing or empty (non-empty claim text required)"
        )
    hypotheses_text = _read_text(case_dir / "hypotheses.md")
    if not has_falsifier(hypotheses_text):
        reasons[1].append(
            "L1 Scoped: hypotheses.md missing or contains no falsifier "
            "statement (a non-negated 'falsif' occurrence is required)"
        )
    if consultation_required:
        reasons[1].append(
            "L1 Scoped: consultation required ('CONSULTATION REQUIRED' gate in "
            "claim.md); capped at L0, do not work past scoping"
        )

    # L2 Sourced
    sources_path = case_dir / "sources.csv"
    try:
        rows = _data_rows(sources_path)
        table_unreadable = ""
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        # A present, unreadable table is not "no sources yet": record it so
        # the level drops with a reason a reader can act on.
        rows = []
        table_unreadable = str(exc)
    if table_unreadable:
        reasons[2].append(
            f"L2 Sourced: sources.csv exists but cannot be read ({table_unreadable})"
        )
    if len(rows) < 3:
        reasons[2].append(
            f"L2 Sourced: sources.csv needs >=3 data rows (found {len(rows)})"
        )
    distinct = {row.get("observer_or_publication", "") for row in rows}
    distinct.discard("")
    if len(distinct) < 2:
        reasons[2].append(
            "L2 Sourced: sources.csv needs >=2 distinct observer_or_publication "
            f"values (found {len(distinct)}; v1 independence proxy, syndication "
            "detection is later P2 work)"
        )
    incomplete = [
        row.get("source_id") or f"row {index + 1}"
        for index, row in enumerate(rows)
        if not row.get("verbatim_quote") or not row.get("locator")
    ]
    if incomplete:
        reasons[2].append(
            "L2 Sourced: every sources.csv row needs non-empty verbatim_quote "
            f"and locator (missing on: {', '.join(incomplete)})"
        )
    if rows:
        if quote_report is None:
            quote_report = verify_case_quotes(case_dir)
        if not quote_report.ok:
            first = quote_report.failures[0] if quote_report.failures else None
            detail = ""
            if first is not None:
                label = first.source_id or "sources.csv"
                first_error = first.errors[0] if first.errors else "failed"
                detail = f" (first: {label}: {first_error})"
            reasons[2].append(
                "L2 Sourced: quote verification failed for "
                f"{len(quote_report.failures)} row(s){detail}"
            )

    # L3 Modelled: ranked output expected for the configured type.
    # Known types must produce their own ranked file; unknown/no type
    # falls back to either ranked file (legacy cases).
    config_path = case_dir / "case-config.json"
    config_ok = False
    config_data = None
    if config_path.is_file():
        try:
            parsed = json.loads(_read_text(config_path))
            config_ok = True
            config_data = parsed if isinstance(parsed, dict) else None
        except (ValueError, OSError):
            config_ok = False
    if not config_ok:
        reasons[3].append("L3 Modelled: case-config.json missing or does not parse")
    expected_ranked = {
        "drift-reconstruction": "results/sightings_ranked.csv",
        "wreck-matching": "results/ranked.csv",
        "aviation-loss": "results/ranked.csv",
        "identity-resolution": "results/identity_ranked.csv",
        "dating-provenance": "results/dating_ranked.csv",
        "overland-expedition": "results/ranked.csv",
        "event-reconstruction": "results/events_ranked.csv",
    }.get((config_data or {}).get("type"))
    if expected_ranked is not None:
        if len(_data_rows(case_dir / expected_ranked)) < 1:
            reasons[3].append(
                f"L3 Modelled: {expected_ranked} missing or has no data "
                "rows (>=1 required for this case type)"
            )
    elif (
        len(_data_rows(case_dir / "results" / "ranked.csv")) < 1
        and len(_data_rows(case_dir / "results" / "sightings_ranked.csv")) < 1
    ):
        reasons[3].append(
            "L3 Modelled: results/ranked.csv and "
            "results/sightings_ranked.csv missing or have no data rows "
            "(>=1 required in at least one)"
        )

    # L4 Contested
    if not _read_text(case_dir / "verification" / "sceptic-report.md").strip():
        reasons[4].append(
            "L4 Contested: verification/sceptic-report.md missing or empty"
        )

    return reasons


def assess_case(path: str | Path, quote_report=None) -> MaturityAssessment:
    """Compute maturity for one case directory from its files.

    Raises ``ValueError`` if ``path`` is not an existing directory.
    """
    case_dir = Path(path)
    if not case_dir.is_dir():
        raise ValueError(f"case directory does not exist: {case_dir}")
    claim_text = _read_text(case_dir / "claim.md")
    consultation_required = _consultation_required(claim_text)
    reasons = _level_reasons(case_dir, consultation_required, quote_report)

    level = 0
    unmet: list[str] = []
    for candidate in range(1, MAX_AUTO_LEVEL + 1):
        if reasons[candidate]:
            unmet = reasons[candidate]
            break
        level = candidate
    # If every machine-checkable level passes, level stays at the
    # MAX_AUTO_LEVEL (4) cap and unmet stays []: L5/L6 are human gates.

    return MaturityAssessment(
        case_id=case_dir.name,
        level=level,
        level_name=LEVEL_NAMES[level],
        unmet=unmet,
        consultation_required=consultation_required,
    )


def assess_all(cases_dir: str | Path) -> list[MaturityAssessment]:
    """Assess every case directory under ``cases_dir``, sorted by case id.

    Returns [] if ``cases_dir`` is missing or is not a directory.
    """
    base = Path(cases_dir)
    if not base.is_dir():
        return []
    return [
        assess_case(child)
        for child in sorted(base.iterdir(), key=lambda item: item.name)
        if child.is_dir()
    ]
