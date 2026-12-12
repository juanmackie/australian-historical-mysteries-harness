"""Retrodiction benchmark readiness harness (P3, tranche 8).

``build_report`` reads the proposed benchmark manifest and, for every entry,
measures what the case directory can prove today:

- maturity from :mod:`src.maturity`;
- quote provenance from :mod:`src.quote_verifier`;
- source-table validation from :mod:`src.source_table`;
- claim-language lint from :mod:`src.claim_lint`;
- provisional versus dated source rows.

No model outputs or run configurations exist for the benchmark cases yet, so
the report deliberately contains no coverage, rank or uncertainty-area
numbers. It records that measurement is not yet possible instead of
fabricating a metric.

A case is ``ready_for_freeze_review`` when maturity is L2 or higher, every
quote verifies, the source table validates and the claim lint is clean. That
flag is only a review-readiness signal: it does not freeze anything. A human
reviewer owns the freeze, so ``freeze_status`` is copied from the manifest
unchanged and ``summary.frozen`` stays 0.

Two distinct row counters are reported, and are not conflated:

- ``provisional_rows``: rows whose ``reliability_notes`` start with
  ``PROVISIONAL`` or ``MODERN SUMMARY (PROVISIONAL)`` (the strict
  machine-readable prefix a cutoff filter must exclude).
  ``dated_rows`` is every row without that prefix, so
  provisional + dated = total rows.
- ``freeze_check_rows``: rows (provisional or dated) whose notes
  explicitly name a check that must happen "before freeze". This
  overlaps both counters above; it measures human-review load,
  not datedness.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

from src.claim_lint import scan_case
from src.maturity import assess_case
from src.quote_verifier import verify_case_quotes
from src.source_table import validate_case

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "benchmark" / "manifest.json"
DEFAULT_CASES_DIR = ROOT / "benchmark" / "cases"

PROVISIONAL_PREFIXES = ("PROVISIONAL", "MODERN SUMMARY (PROVISIONAL)")
_FREEZE_PENDING_RE = re.compile(r"before freeze", re.IGNORECASE)

MEASUREMENT = "not_yet_measurable_no_model_outputs"
MEASUREMENT_DETAIL = (
    "Benchmark cases have no model outputs or run configurations yet, so "
    "coverage, rank and uncertainty-area numbers are not computed. This "
    "report records freeze readiness only: maturity, quote provenance, "
    "source validation, claim lint and provisional-row counts."
)


def is_provisional_row(row: dict[str, str]) -> bool:
    """True iff the row carries the strict provisional prefix.

    This prefix is the machine-readable cutoff marker: automated
    filters must exclude these rows regardless of the ``date``
    column. Freeze-check mentions are counted separately (see
    :func:`is_freeze_check_row`).
    """
    notes = (row.get("reliability_notes") or "").strip()
    return notes.startswith(PROVISIONAL_PREFIXES)


def is_freeze_check_row(row: dict[str, str]) -> bool:
    """True iff the row's notes explicitly require a before-freeze check."""
    notes = row.get("reliability_notes") or ""
    return bool(_FREEZE_PENDING_RE.search(notes))


def count_source_rows(case_dir: str | Path) -> tuple[int, int, int]:
    """Return ``(provisional_rows, dated_rows, freeze_check_rows)``.

    Wholly blank rows are skipped, matching
    :func:`src.quote_verifier.verify_case_quotes`. A missing sources.csv
    yields ``(0, 0, 0)``; the quote verifier reports the missing file.
    ``freeze_check_rows`` overlaps the other two counters.
    """
    path = Path(case_dir) / "sources.csv"
    provisional = 0
    dated = 0
    freeze_check = 0
    if not path.is_file():
        return provisional, dated, freeze_check
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if not any((value or "").strip() for value in row.values()):
                continue
            if is_provisional_row(row):
                provisional += 1
            else:
                dated += 1
            if is_freeze_check_row(row):
                freeze_check += 1
    return provisional, dated, freeze_check


def _entry_report(entry: dict, cases_dir: Path) -> dict:
    case_id = entry.get("case_id")
    if not case_id:
        raise ValueError("manifest entry has no case_id")
    case_dir = cases_dir / case_id
    if not case_dir.is_dir():
        raise ValueError(
            f"case directory does not exist for manifest entry {case_id!r}: {case_dir}"
        )

    quotes = verify_case_quotes(case_dir)
    assessment = assess_case(case_dir, quote_report=quotes)
    validation = validate_case(case_dir)
    findings = scan_case(case_dir)
    provisional_rows, dated_rows, freeze_check_rows = count_source_rows(case_dir)

    quotes_ok = quotes.ok
    validate_ok = validation.ok
    claim_lint_clean = not findings
    ready = (
        assessment.level >= 2
        and quotes_ok
        and validate_ok
        and claim_lint_clean
    )

    return {
        "case_id": case_id,
        "cutoff_date": entry.get("cutoff_date"),
        "split": entry.get("split"),
        "freeze_status": entry.get("freeze_status"),
        "maturity_level": assessment.level,
        "maturity_name": assessment.level_name,
        "quotes": {"rows": quotes.rows_checked, "ok": quotes_ok},
        "validate_ok": validate_ok,
        "claim_lint_clean": claim_lint_clean,
        "provisional_rows": provisional_rows,
        "dated_rows": dated_rows,
        "freeze_check_rows": freeze_check_rows,
        "ready_for_freeze_review": ready,
    }


def build_report(
    manifest_path: str | Path, cases_dir: str | Path
) -> dict:
    """Build the benchmark readiness report for a manifest and cases dir.

    Raises ``ValueError`` for a missing cases directory or a manifest entry
    whose case directory does not exist (the entry's case id is named), and
    ``OSError``/``json.JSONDecodeError`` for an unreadable or invalid
    manifest.
    """
    base = Path(cases_dir)
    if not base.is_dir():
        raise ValueError(f"benchmark cases directory does not exist: {base}")

    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    entries = [_entry_report(entry, base) for entry in manifest.get("cases", [])]

    return {
        "entries": entries,
        "summary": {
            "cases": len(entries),
            "ready_for_freeze_review": sum(
                1 for entry in entries if entry["ready_for_freeze_review"]
            ),
            "frozen": 0,
        },
        "measurement": MEASUREMENT,
        "measurement_detail": MEASUREMENT_DETAIL,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="src.benchmark",
        description=(
            "Print the retrodiction benchmark readiness report as JSON. "
            "No coverage, rank or uncertainty-area numbers are computed "
            "until model outputs exist."
        ),
    )
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST),
        help="benchmark manifest JSON (default: benchmark/manifest.json)",
    )
    parser.add_argument(
        "--cases-dir",
        default=str(DEFAULT_CASES_DIR),
        help="benchmark case directories (default: benchmark/cases)",
    )
    args = parser.parse_args(argv)

    try:
        report = build_report(args.manifest, args.cases_dir)
    except (OSError, ValueError) as exc:
        print(f"benchmark: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
