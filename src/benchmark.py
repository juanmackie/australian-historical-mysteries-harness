"""Retrodiction benchmark readiness harness (P3, tranche 8).

``build_report`` reads the proposed benchmark manifest and, for every entry,
measures what the case directory can prove today:

- maturity from :mod:`src.maturity`;
- quote provenance from :mod:`src.quote_verifier`;
- source-table validation from :mod:`src.source_table`;
- claim-language lint from :mod:`src.claim_lint`;
- provisional versus dated source rows.

The readiness report deliberately contains no coverage, rank or
uncertainty-area numbers: it records that measurement is not yet possible
from readiness inputs alone, instead of fabricating a metric.
Quantitative measurement is confined to the separate ``--measure`` mode.

A case is ``ready_for_freeze_review`` when maturity is L2 or higher, every
quote verifies, the source table validates and the claim lint is clean. That
flag is only a review-readiness signal: it does not freeze anything. A human
reviewer owns the freeze, so ``freeze_status`` is copied from the manifest
unchanged and ``summary.frozen`` stays 0.

``--measure`` switches the CLI output to :func:`build_measurement_report`,
an indicative v1 measurement that reads an optional ``model-input.json`` per
case: a reference point with a true bearing and distance, and a coarse label
point with a tolerance. It reports the predicted centre, an approximate
uncertainty radius, the miss distance and whether the label point is covered.
This is a cross-source consistency measurement, not a frozen benchmark score:
the manifest still marks every case proposed, and no label is frozen here.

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
from math import hypot, isfinite, radians, sin
from pathlib import Path

from src.claim_lint import scan_case
from src.geo_output import assert_public_safe
from src.maturity import assess_case
from src.navigation import destination_point, haversine_km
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
    if not isinstance(entry, dict):
        raise ValueError(
            f"manifest entry must be an object (got {type(entry).__name__})"
        )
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


def _require_number(mapping: dict, key: str, where: str) -> float:
    """Return ``mapping[key]`` as a finite float or raise ``ValueError``."""
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}.{key} must be a number")
    number = float(value)
    if not isfinite(number):
        raise ValueError(f"{where}.{key} must be finite")
    return number


def _load_model_input(case_id: str, case_dir: Path) -> dict | None:
    """Load and validate a case's optional ``model-input.json``.

    Returns ``None`` when the file is absent. A malformed file raises
    ``ValueError`` naming the case and field: silently skipping it would
    turn a broken input into a false "not measured" entry.
    """
    path = case_dir / "model-input.json"
    if not path.is_file():
        return None
    where = f"model-input.json for {case_id!r}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{where} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{where} must be a JSON object")
    observation = data.get("observation")
    label = data.get("label")
    if not isinstance(observation, dict) or not isinstance(label, dict):
        raise ValueError(f"{where} needs observation and label objects")

    numbers = {}
    for key in (
        "reference_lat",
        "reference_lon",
        "bearing_deg_true",
        "distance_km",
        "bearing_uncertainty_deg",
        "distance_uncertainty_km",
    ):
        numbers[key] = _require_number(observation, key, f"{where} observation")
    for key in ("point_lat", "point_lon", "tolerance_km"):
        numbers[key] = _require_number(label, key, f"{where} label")

    for key in ("reference_lat", "point_lat"):
        if not -90.0 <= numbers[key] <= 90.0:
            raise ValueError(f"{where} {key} must be in [-90, 90]")
    for key in ("reference_lon", "point_lon"):
        if not -180.0 <= numbers[key] <= 180.0:
            raise ValueError(f"{where} {key} must be in [-180, 180]")
    if not 0.0 <= numbers["bearing_deg_true"] <= 360.0:
        raise ValueError(f"{where} observation.bearing_deg_true must be in [0, 360]")
    for key in (
        "distance_km",
        "bearing_uncertainty_deg",
        "distance_uncertainty_km",
    ):
        if numbers[key] < 0.0:
            raise ValueError(f"{where} observation.{key} must be non-negative")
    if numbers["tolerance_km"] < 0.0:
        raise ValueError(f"{where} label.tolerance_km must be non-negative")
    return data


def _measurement_entry(entry: dict, cases_dir: Path) -> dict:
    if not isinstance(entry, dict):
        raise ValueError(
            f"manifest entry must be an object (got {type(entry).__name__})"
        )
    case_id = entry.get("case_id")
    if not case_id:
        raise ValueError("manifest entry has no case_id")
    case_dir = cases_dir / case_id
    if not case_dir.is_dir():
        raise ValueError(
            f"case directory does not exist for manifest entry {case_id!r}: {case_dir}"
        )

    model_input = _load_model_input(case_id, case_dir)
    if model_input is None:
        return {
            "case_id": case_id,
            "measured": False,
            "covered": None,
            "miss_km": None,
            "radius_km": None,
            "predicted_centre": None,
            "reason": "no model-input.json",
        }

    observation = model_input["observation"]
    label = model_input["label"]
    distance_km = float(observation["distance_km"])
    bearing_uncertainty_deg = float(observation["bearing_uncertainty_deg"])
    centre_lat, centre_lon = destination_point(
        float(observation["reference_lat"]),
        float(observation["reference_lon"]),
        float(observation["bearing_deg_true"]),
        distance_km,
    )
    # v1 small-angle approximation: distance uncertainty plus the
    # cross-track spread of the bearing uncertainty at the stated range.
    radius_km = hypot(
        float(observation["distance_uncertainty_km"]),
        distance_km * sin(radians(bearing_uncertainty_deg)),
    )
    miss_km = haversine_km(
        centre_lat,
        centre_lon,
        float(label["point_lat"]),
        float(label["point_lon"]),
    )
    covered = miss_km <= radius_km + float(label["tolerance_km"])
    return {
        "case_id": case_id,
        "measured": True,
        "covered": covered,
        "miss_km": round(miss_km, 2),
        "radius_km": round(radius_km, 2),
        "predicted_centre": {
            "lat": round(centre_lat, 2),
            "lon": round(centre_lon, 2),
        },
        "reason": "measured from model-input.json (indicative v1)",
    }


def build_measurement_report(
    manifest_path: str | Path, cases_dir: str | Path
) -> dict:
    """Build the indicative v1 measurement report for a manifest.

    Every entry is measured only when its case directory carries a valid
    ``model-input.json``; otherwise it is reported as not measured with a
    reason. ``covered`` is ``None`` when not measured and is computed on
    unrounded values, while the reported centre, miss and radius are
    rounded to 2 decimal places (public-coordinate precision).

    Raises ``ValueError`` for a missing cases directory, a manifest entry
    whose case directory does not exist, or an invalid model input, and
    ``OSError``/``json.JSONDecodeError`` for an unreadable or invalid
    manifest.
    """
    base = Path(cases_dir)
    if not base.is_dir():
        raise ValueError(f"benchmark cases directory does not exist: {base}")

    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    entries = [
        _measurement_entry(entry, base) for entry in manifest.get("cases", [])
    ]
    return {
        "entries": entries,
        "coverage": {
            "measured": sum(1 for entry in entries if entry["measured"]),
            "covered": sum(1 for entry in entries if entry["covered"] is True),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="src.benchmark",
        description=(
            "Print the retrodiction benchmark readiness report as JSON. "
            "With --measure, print the indicative v1 measurement report "
            "for cases that carry a model-input.json instead."
        ),
    )
    parser.add_argument(
        "--measure",
        action="store_true",
        help=(
            "print the indicative v1 measurement report (model-input.json "
            "per case) instead of the readiness report"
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
        if args.measure:
            report = build_measurement_report(args.manifest, args.cases_dir)
        else:
            report = build_report(args.manifest, args.cases_dir)
        assert_public_safe(report)
    except (OSError, ValueError) as exc:
        print(f"benchmark: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
