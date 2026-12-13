"""Retrodiction benchmark readiness harness (P3, tranche 8).

``build_report`` reads the proposed benchmark manifest and, for every entry,
measures what the case directory can prove today:

- maturity from :mod:`src.maturity`;
- quote provenance from :mod:`src.quote_verifier`;
- source-table validation from :mod:`src.source_table`;
- claim-language lint from :mod:`src.claim_lint`;
- provisional versus dated source rows;
- a leak check against the case's cutoff date (:func:`leak_check`);
- label provenance, the source rows the label locality rests on
  (:func:`label_provenance`);
- the computed freeze state (:func:`freeze_assessment`).

The readiness report deliberately contains no coverage, rank or
uncertainty-area numbers: it records what a case can prove, not what a model
predicts. Quantitative measurement is confined to ``--measure``, and the
human review packet to ``--review``.

A case is ``ready_for_freeze_review`` when maturity is L2 or higher, every
quote verifies, the source table validates and the claim lint is clean. That
flag is only a review-readiness signal. The stronger, computed state is
``freeze``: ``freeze_ready_pending_signoff`` means every machine check holds
and only a human signature is missing, and ``frozen`` needs both that state
and ``signoff.frozen_by``/``signoff.frozen_at`` in the manifest. A script can
therefore raise the ready count but never the signed count. ``not_freezable``
means the case's own evidence cannot support a label at its cutoff; its
blockers name why.

Leak rule, in one line: a label is only evidence if the rows it rests on and
the rows that are scored were written before the discovery it claims to
predict. Rows are excluded when their notes carry the ``PROVISIONAL`` prefix,
when their recorded date falls after the cutoff, or when their date cannot be
parsed. The check reads recorded dates, so a row that records a loss date
while quoting a modern page can only be caught by its provisional prefix or by
a human check; those checks are carried in ``human_checks`` and the packet.

``--measure`` switches the CLI output to :func:`build_measurement_report`,
an indicative v1 measurement that reads an optional ``model-input.json`` per
case. Two models are supported: ``bearing_distance`` (the default when the
field is absent) reads a reference point with a true bearing and distance,
and ``route_corridor`` reads a route segment with a corridor half-width.
Both use a coarse label point with a tolerance, and both report the predicted
centre, an approximate uncertainty radius, the miss distance and whether the
label point is covered. This is a cross-source consistency measurement, not a
frozen benchmark score: the manifest still marks every case proposed, and no
label is frozen here.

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
from math import cos, hypot, isfinite, radians, sin
from pathlib import Path

from src.claim_lint import scan_case
from src.geo_output import assert_public_safe
from src.maturity import assess_case
from src.navigation import destination_point, haversine_km
from src.quote_verifier import verify_case_quotes
from src.source_table import parse_historical_date, validate_case

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "benchmark" / "manifest.json"
DEFAULT_CASES_DIR = ROOT / "benchmark" / "cases"

PROVISIONAL_PREFIXES = ("PROVISIONAL", "MODERN SUMMARY (PROVISIONAL)")
_FREEZE_PENDING_RE = re.compile(r"before freeze", re.IGNORECASE)

# Freeze states, weakest first. ``frozen`` is the only state that counts as a
# human-signed label; ``freeze_ready_pending_signoff`` means the machine checks
# pass and only a signature is missing; ``not_freezable`` means the case's own
# evidence cannot support a label at its cutoff.
FREEZE_PROPOSED = "proposed_not_frozen"
FREEZE_READY = "freeze_ready_pending_signoff"
FREEZE_SIGNED = "frozen"
FREEZE_BLOCKED = "not_freezable"

LEAK_PASS = "pass"
LEAK_FAIL = "fail"
LEAK_UNKNOWN = "unknown"

_MODELS = ("bearing_distance", "route_corridor")
# Approximate kilometres per degree, the same constants as the overland
# plugin's local tangent plane (110.57 for latitude; 111.32 at the equator
# for longitude, scaled by cos(latitude)).
_KM_PER_DEG_LAT = 110.57
_KM_PER_DEG_LON_EQ = 111.32

MEASUREMENT = "readiness_report_only"
MEASUREMENT_DETAIL = (
    "This report carries no coverage, rank or uncertainty-area numbers; it "
    "records what each case can prove (maturity, quotes, sources, lint, leak "
    "and freeze state). Model numbers are printed by --measure, and the "
    "human review packet by --review."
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
    provisional = 0
    dated = 0
    freeze_check = 0
    for row in _data_rows(case_dir):
        if is_provisional_row(row):
            provisional += 1
        else:
            dated += 1
        if is_freeze_check_row(row):
            freeze_check += 1
    return provisional, dated, freeze_check


def _data_rows(case_dir: str | Path) -> list[dict[str, str]]:
    """Every non-blank row of a case's ``sources.csv`` (empty if absent).

    Callers that decide a verdict (the leak check) treat a present but
    unreadable file as a failure to read, never as an empty table.
    """
    path = Path(case_dir) / "sources.csv"
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return [
            row
            for row in csv.DictReader(handle)
            if any((value or "").strip() for value in row.values())
        ]


def _date_parts(value: str) -> tuple[int, int | None, int | None] | None:
    """Year, month, day from ``YYYY`` / ``YYYY-MM`` / ``YYYY-MM-DD``.

    A component the text does not state is ``None``, so a month-precise
    date keeps its whole month instead of collapsing to the first day.
    """
    parsed = parse_historical_date(value)
    if parsed is None:
        return None
    precision = len(str(value).strip().split("-"))
    return (
        parsed.year,
        parsed.month if precision >= 2 else None,
        parsed.day if precision >= 3 else None,
    )


def exceeds_cutoff(row_date: str, cutoff_date: str) -> bool:
    """True when a recorded date falls after the cutoff.

    Both sides may be year-, month- or day-precise. A coarser cutoff keeps
    its whole span: cutoff ``2022-05`` accepts a row dated ``2022-05-31``,
    and cutoff ``1958-10`` accepts every day in October 1958. An
    unparseable row date is treated as after the cutoff: it cannot be
    proved to come first.
    """
    row = _date_parts(row_date)
    cutoff = _date_parts(cutoff_date)
    if row is None:
        return True
    if cutoff is None:
        return True
    row_year, row_month, row_day = row
    cut_year, cut_month, cut_day = cutoff
    if row_year != cut_year:
        return row_year > cut_year
    if cut_month is None or row_month is None:
        return False
    if row_month != cut_month:
        return row_month > cut_month
    if cut_day is None or row_day is None:
        return False
    return row_day > cut_day


def leak_check(case_dir: str | Path, cutoff_date: str | None) -> dict:
    """Classify a case's source rows against its cutoff date.

    A retrodiction label is only evidence if it was written before the
    discovery it claims to predict. Two machine-checkable facts decide
    that here:

    - a row whose ``reliability_notes`` starts with a provisional prefix
      documents a page read after the cutoff, so it is excluded;
    - a row whose recorded ``date`` falls after the cutoff is excluded;
    - a row with no parseable date cannot be proved to come first, so it
      is excluded.

    Excluded rows never fail the case by themselves: the case may still
    have enough pre-cutoff rows to score. What fails the case is a label
    that depends only on excluded rows (see :func:`label_provenance`) or
    no pre-cutoff row at all.

    Limits, stated so a reader does not over-trust the result: the check
    reads the recorded date, not the real publication history. A row that
    records a loss date while quoting a page fetched after the cutoff can
    only be caught by its provisional prefix or by a human check. The
    register rows that need such a check name it in ``sources.csv`` and in
    the manifest's ``human_checks``.

    Returns ``verdict`` (``pass``/``fail``/``unknown``), ``cutoff_date``,
    ``scored_rows``, ``excluded_rows`` as ``[{"source_id", "reason"}]``
    and ``reasons`` describing a failure.
    """
    try:
        rows = _data_rows(case_dir)
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        return {
            "verdict": LEAK_FAIL,
            "cutoff_date": cutoff_date,
            "scored_rows": 0,
            "excluded_rows": [],
            "reasons": [f"sources.csv exists but cannot be read ({exc})"],
        }
    scored: list[str] = []
    excluded: list[dict[str, str]] = []

    if not cutoff_date:
        return {
            "verdict": LEAK_UNKNOWN,
            "cutoff_date": None,
            "scored_rows": 0,
            "excluded_rows": [],
            "reasons": ["manifest entry has no cutoff_date"],
        }
    if _date_parts(str(cutoff_date)) is None:
        return {
            "verdict": LEAK_UNKNOWN,
            "cutoff_date": cutoff_date,
            "scored_rows": 0,
            "excluded_rows": [],
            "reasons": [f"cutoff_date {cutoff_date!r} is not YYYY[-MM[-DD]]"],
        }

    reasons: list[str] = []
    for row in rows:
        source_id = (row.get("source_id") or "").strip() or "(no source_id)"
        if is_provisional_row(row):
            excluded.append({"source_id": source_id, "reason": "provisional"})
            continue
        if exceeds_cutoff((row.get("date") or "").strip(), str(cutoff_date)):
            excluded.append({"source_id": source_id, "reason": "post_cutoff_or_undated"})
            reasons.append(f"{source_id} is dated after the cutoff or has no date")
            continue
        scored.append(source_id)

    if not rows:
        reasons.append("sources.csv is missing or has no data rows")
    elif not scored:
        reasons.append("no pre-cutoff row can be scored")

    return {
        "verdict": LEAK_FAIL if reasons else LEAK_PASS,
        "cutoff_date": cutoff_date,
        "scored_rows": len(scored),
        "excluded_rows": excluded,
        "reasons": reasons,
    }


def circularity_check(label_ids: list[str], observation_ids: list[str]) -> dict:
    """True when a label row is also the observation row.

    A measurement compares a model's answer with a label. If the label and
    the observation are the same row, the comparison proves only that the
    row agrees with itself. That is decidable, so it is checked; a deeper
    derivation (a label point projected from a *different* row's statement)
    is reported in ``label.basis`` for a reader, not decided here.
    """
    overlap = sorted(set(label_ids) & set(observation_ids))
    return {
        "label_source_ids": sorted(label_ids),
        "observation_source_ids": sorted(observation_ids),
        "overlap": overlap,
        "independent": not overlap,
    }


def _case_model_input(case_dir: Path) -> dict | None:
    """Model input if present, else ``None``.

    A malformed file raises ``ValueError`` naming the case, matching
    :func:`_load_model_input`: the readiness path used to swallow it and
    report the case as unmeasured, which is a silent drop of a stated
    measurement.
    """
    path = case_dir / "model-input.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"model-input.json for {case_dir.name!r} is not valid JSON: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise ValueError(f"model-input.json for {case_dir.name!r} must be a JSON object")
    return data


def label_source_ids(entry: dict, case_dir: Path) -> list[str]:
    """Source rows the case's label locality rests on.

    The manifest's ``label.source_ids`` wins. Without it, the label row of
    the case's own ``model-input.json`` is used, so a case is classified
    even before its label block is written. A case with neither has no
    provenance at all, which is reported, not guessed.
    """
    label = entry.get("label")
    if isinstance(label, dict):
        ids = label.get("source_ids")
        if isinstance(ids, list) and ids:
            return [str(item).strip() for item in ids]
    model_input = _case_model_input(case_dir)
    if model_input:
        source_id = (model_input.get("label") or {}).get("source_id")
        if source_id:
            return [str(source_id).strip()]
    return []


def label_provenance(
    case_dir: Path, source_ids: list[str], cutoff_date: str | None
) -> dict:
    """Classify each label source row: usable, provisional, late or missing."""
    try:
        all_rows = _data_rows(case_dir)
    except (OSError, csv.Error, UnicodeDecodeError):
        all_rows = []
    rows = {(_row.get("source_id") or "").strip(): _row for _row in all_rows}
    checked: list[dict[str, str]] = []
    usable = 0
    for source_id in source_ids:
        row = rows.get(source_id)
        if row is None:
            checked.append({"source_id": source_id, "status": "missing_row"})
            continue
        if is_provisional_row(row):
            checked.append({"source_id": source_id, "status": "provisional"})
            continue
        if cutoff_date and exceeds_cutoff((row.get("date") or "").strip(), str(cutoff_date)):
            checked.append({"source_id": source_id, "status": "post_cutoff"})
            continue
        checked.append({"source_id": source_id, "status": "ok"})
        usable += 1
    return {
        "source_ids": source_ids,
        "rows": checked,
        "usable": usable,
        "clean": bool(source_ids) and usable == len(source_ids),
    }


def _label_block_report(entry: dict, case_dir: Path) -> dict:
    """Validate the manifest label block, when present.

    A measured label needs a point (two decimals at most), a tolerance and
    at least one source row. A not-measurable label needs the locality text
    and its rows only, so a case is never forced to invent a coordinate.
    """
    label = entry.get("label")
    model_input = _case_model_input(case_dir)
    measured = model_input is not None
    report: dict = {"present": isinstance(label, dict), "measured": measured}
    problems: list[str] = []
    if isinstance(label, dict):
        for key in ("locality_text", "identifier_kind"):
            if not str(label.get(key) or "").strip():
                problems.append(f"label.{key} is empty")
        if not label.get("source_ids"):
            problems.append("label.source_ids is empty")
        if measured:
            # Coordinates never enter the manifest: the public-file rule
            # keeps them in the case's own inputs, capped at 2 dp. The
            # manifest names where they live.
            point = (model_input.get("label") or {}) if model_input else {}
            lat = point.get("point_lat")
            lon = point.get("point_lon")
            tolerance = point.get("tolerance_km")
            if not isinstance(lat, (int, float)) or not -90.0 <= float(lat) <= 90.0:
                problems.append("model-input label.point_lat is missing or out of range")
            if not isinstance(lon, (int, float)) or not -180.0 <= float(lon) <= 180.0:
                problems.append("model-input label.point_lon is missing or out of range")
            if not isinstance(tolerance, (int, float)) or float(tolerance) < 0.0:
                problems.append("model-input label.tolerance_km is missing or negative")
            for key in ("point_lat", "point_lon"):
                value = point.get(key)
                if isinstance(value, (int, float)) and round(float(value), 2) != float(value):
                    problems.append(f"model-input label.{key} has more than 2 decimals")
    else:
        problems.append("manifest entry has no label block")
    report["problems"] = problems
    report["ok"] = not problems
    report["basis"] = (
        str(label.get("basis")) if isinstance(label, dict) and label.get("basis") else None
    )
    return report


def freeze_assessment(
    entry: dict,
    leak: dict,
    label: dict,
    ready_for_freeze_review: bool,
) -> dict:
    """Work out the case's freeze state from the checks, not from a field.

    ``frozen`` needs the manifest's own signature fields, so a script can
    never sign a label. Everything short of that is computed.
    """
    freeze_status = str(entry.get("freeze_status") or "")
    signoff = entry.get("signoff") if isinstance(entry.get("signoff"), dict) else {}
    signed = bool(signoff.get("frozen_by")) and bool(signoff.get("frozen_at"))

    blockers: list[str] = []
    if leak["verdict"] != LEAK_PASS:
        blockers.extend(leak["reasons"] or ["leak check did not pass"])
    for problem in label.get("problems", []):
        blockers.append(f"label block: {problem}")
    provenance = label.get("provenance") or {"rows": [], "clean": False}
    bad_rows = [item for item in provenance["rows"] if item["status"] != "ok"]
    if not provenance.get("clean") and (provenance["rows"] or not label.get("problems")):
        detail = ", ".join(f"{item['source_id']}={item['status']}" for item in bad_rows)
        if not provenance["rows"]:
            detail = "no label source row names the label locality"
        blockers.append(f"label provenance is not usable at the cutoff ({detail})")
    if not ready_for_freeze_review:
        blockers.append("the existing review gates do not all pass")

    if freeze_status == FREEZE_SIGNED and signed and not blockers:
        state = FREEZE_SIGNED
    elif freeze_status == FREEZE_BLOCKED or (
        blockers and not label["clean"]
    ) or leak["scored_rows"] == 0:
        state = FREEZE_BLOCKED
    elif blockers:
        state = FREEZE_PROPOSED
    else:
        state = FREEZE_READY
    return {
        "state": state,
        "signed": signed,
        "blockers": blockers,
        "label_clean": label["clean"],
        "leak_verdict": leak["verdict"],
    }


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

    cutoff_date = entry.get("cutoff_date")
    leak = leak_check(case_dir, cutoff_date)
    label_block = _label_block_report(entry, case_dir)
    provenance = label_provenance(
        case_dir, label_source_ids(entry, case_dir), cutoff_date
    )
    label = {**label_block, "provenance": provenance, "clean": bool(provenance["clean"] and label_block["ok"])}
    freeze = freeze_assessment(entry, leak, label, ready)

    return {
        "case_id": case_id,
        "leak": leak,
        "label": label,
        "freeze": freeze,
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

    states = [entry["freeze"]["state"] for entry in entries]
    return {
        "entries": entries,
        "summary": {
            "cases": len(entries),
            "ready_for_freeze_review": sum(
                1 for entry in entries if entry["ready_for_freeze_review"]
            ),
            "leak_clean": sum(
                1 for entry in entries if entry["leak"]["verdict"] == LEAK_PASS
            ),
            "freeze_ready_pending_signoff": states.count(FREEZE_READY),
            "not_freezable": states.count(FREEZE_BLOCKED),
            "frozen": states.count(FREEZE_SIGNED),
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
    model = data.get("model", "bearing_distance")
    if model not in _MODELS:
        raise ValueError(
            f"{where} model must be 'bearing_distance' or 'route_corridor'"
        )
    label = data.get("label")

    if model == "route_corridor":
        if not isinstance(label, dict):
            raise ValueError(f"{where} needs a label object")
        route = data.get("route")
        if not isinstance(route, dict):
            raise ValueError(f"{where} route_corridor needs a route object")
        for key in ("from_lat", "from_lon", "to_lat", "to_lon"):
            value = _require_number(route, key, f"{where} route")
            if key.endswith("_lat"):
                if not -90.0 <= value <= 90.0:
                    raise ValueError(f"{where} route.{key} must be in [-90, 90]")
            elif not -180.0 <= value <= 180.0:
                raise ValueError(f"{where} route.{key} must be in [-180, 180]")
        for key in ("point_lat", "point_lon", "tolerance_km"):
            _require_number(label, key, f"{where} label")
        if not -90.0 <= float(label["point_lat"]) <= 90.0:
            raise ValueError(f"{where} label.point_lat must be in [-90, 90]")
        if not -180.0 <= float(label["point_lon"]) <= 180.0:
            raise ValueError(f"{where} label.point_lon must be in [-180, 180]")
        if float(label["tolerance_km"]) < 0.0:
            raise ValueError(f"{where} label.tolerance_km must be non-negative")
        width = _require_number(data, "corridor_width_km", where)
        if width < 0.0:
            raise ValueError(f"{where} corridor_width_km must be non-negative")
        return data

    observation = data.get("observation")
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


def _segment_miss_km(
    lat: float,
    lon: float,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
) -> float:
    """Perpendicular distance in km from a point to a route segment.

    The point and the segment are projected onto a local tangent plane
    anchored at the route start: ``x = (lon - lon0) * cos(lat0) * 111.32``
    and ``y = (lat - lat0) * 110.57`` (the same approximate
    kilometres-per-degree constants as the overland plugin). The projection
    parameter is clamped to ``[0, 1]``, so a point beyond either end of the
    segment is measured to the nearest endpoint. This planar approximation
    is documented, not exact; it is good over route scale.
    """
    lat0, lon0 = from_lat, from_lon

    def to_plane(point_lat: float, point_lon: float) -> tuple[float, float]:
        x = (point_lon - lon0) * cos(radians(lat0)) * _KM_PER_DEG_LON_EQ
        y = (point_lat - lat0) * _KM_PER_DEG_LAT
        return x, y

    px, py = to_plane(lat, lon)
    ax, ay = to_plane(from_lat, from_lon)
    bx, by = to_plane(to_lat, to_lon)
    dx, dy = bx - ax, by - ay
    segment_sq = dx * dx + dy * dy
    if segment_sq <= 0.0:
        return hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / segment_sq
    t = min(1.0, max(0.0, t))
    return hypot(px - (ax + t * dx), py - (ay + t * dy))


def _segment_closest_point(
    lat: float,
    lon: float,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
) -> tuple[float, float]:
    """Closest point on the route segment to (lat, lon), as lat/lon.

    Same tangent-plane projection as :func:`_segment_miss_km`, inverted
    back to degrees, so consumers can see *where* the segment comes
    closest instead of comparing a segment-relative miss against the
    segment midpoint.
    """
    lat0, lon0 = from_lat, from_lon

    def to_plane(point_lat: float, point_lon: float) -> tuple[float, float]:
        x = (point_lon - lon0) * cos(radians(lat0)) * _KM_PER_DEG_LON_EQ
        y = (point_lat - lat0) * _KM_PER_DEG_LAT
        return x, y

    px, py = to_plane(lat, lon)
    bx, by = to_plane(to_lat, to_lon)
    segment_sq = bx * bx + by * by
    if segment_sq <= 0.0:
        return from_lat, from_lon
    t = (px * bx + py * by) / segment_sq
    t = min(1.0, max(0.0, t))
    qx, qy = t * bx, t * by
    return (
        lat0 + qy / _KM_PER_DEG_LAT,
        lon0 + qx / (cos(radians(lat0)) * _KM_PER_DEG_LON_EQ),
    )


def private_labels_path() -> Path:
    """Where held-out precise labels may live; never committed.

    ``MH_PRIVATE_DIR`` points at a gitignored directory (see
    ``.env.example``); without it the default is ``private/``. The file is
    optional: the benchmark must work, and report reason, without it.
    """
    import os

    base = os.environ.get("MH_PRIVATE_DIR") or (ROOT / "private")
    return Path(base) / "benchmark-labels.json"


def load_private_labels(path: str | Path | None = None) -> dict[str, dict]:
    """Read ``benchmark-labels.json``; return an empty map when absent.

    Schema::

        {"version": 1,
         "cases": {"1942-ss-iron-crown": {
             "point_lat": -38.2412, "point_lon": 149.5123,
             "tolerance_km": 5.0,
             "provenance": "how this position was established"}}}

    A malformed file raises ``ValueError`` naming the path: silently
    ignoring it would score a case against the wrong label.
    """
    target = Path(path) if path is not None else private_labels_path()
    if not target.is_file():
        return {}
    where = f"private labels {str(target)!r}"
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{where} is not readable JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("cases"), dict):
        raise ValueError(f"{where} must be an object with a cases object")
    labels: dict[str, dict] = {}
    for case_id, label in data["cases"].items():
        if not isinstance(label, dict):
            raise ValueError(f"{where} case {case_id!r} must be an object")
        for key, low, high in (
            ("point_lat", -90.0, 90.0),
            ("point_lon", -180.0, 180.0),
        ):
            value = label.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{where} case {case_id!r} needs numeric {key}")
            if not low <= float(value) <= high:
                raise ValueError(f"{where} case {case_id!r} {key} is out of range")
        labels[str(case_id)] = label
    return labels


def _measurement_entry(
    entry: dict, cases_dir: Path, private_labels: dict[str, dict] | None = None
) -> dict:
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
    cutoff_date = entry.get("cutoff_date")
    leak = leak_check(case_dir, cutoff_date)
    provenance = label_provenance(
        case_dir, label_source_ids(entry, case_dir), cutoff_date
    )
    observation_ids: list[str] = []
    if model_input is not None:
        observed = model_input.get("observation")
        if isinstance(observed, dict) and observed.get("source_id"):
            observation_ids = [str(observed["source_id"]).strip()]
        elif model_input.get("source_id"):
            observation_ids = [str(model_input["source_id"]).strip()]
    observation = label_provenance(case_dir, observation_ids, cutoff_date)
    label_block_entry = entry.get("label")
    label_basis = (
        str(label_block_entry.get("basis"))
        if isinstance(label_block_entry, dict) and label_block_entry.get("basis")
        else None
    )
    circularity = circularity_check(
        label_source_ids(entry, case_dir), observation_ids
    )
    leak_clean = (
        leak["verdict"] == LEAK_PASS
        and provenance["clean"]
        and observation["clean"]
        and circularity["independent"]
    )
    # Overwritten below when a model input exists and is measured.
    label_source = "none"
    leak_block = {
        "verdict": leak["verdict"],
        "scored_rows": leak["scored_rows"],
        "excluded_rows": leak["excluded_rows"],
        "label_provenance": provenance["rows"],
        "observation_provenance": observation["rows"],
        "circularity": circularity,
        "clean": leak_clean,
        "reasons": leak["reasons"]
        + [
            f"label row {item['source_id']} is {item['status']}"
            for item in provenance["rows"]
            if item["status"] != "ok"
        ]
        + [
            f"observation row {item['source_id']} is {item['status']}"
            for item in observation["rows"]
            if item["status"] != "ok"
        ]
        + [
            f"label row {source_id} is also an observation row"
            for source_id in circularity["overlap"]
        ],
    }
    if model_input is None:
        return {
            "case_id": case_id,
            "measured": False,
            "label_basis": label_basis,
            "label_source": label_source,
            "leak": leak_block,
            "covered": None,
            "miss_km": None,
            "radius_km": None,
            "predicted_centre": None,
            "reason": "no model-input.json",
        }

    label = model_input["label"]
    private = (private_labels or {}).get(case_id)
    if private:
        # A held-out precise position replaces the public coarse point. The
        # reported numbers stay rounded; the point itself never enters a
        # report.
        label = {
            **label,
            "point_lat": float(private["point_lat"]),
            "point_lon": float(private["point_lon"]),
            "tolerance_km": float(private.get("tolerance_km", label.get("tolerance_km", 0.0))),
        }
        label_basis = "independent_position"
    label_source = "private_heldout" if private else "public_model_input"
    if model_input.get("model", "bearing_distance") == "route_corridor":
        route = model_input["route"]
        from_lat = float(route["from_lat"])
        from_lon = float(route["from_lon"])
        to_lat = float(route["to_lat"])
        to_lon = float(route["to_lon"])
        # Corridor model: the predicted centre is the route-segment
        # midpoint and the reported radius field is the corridor
        # half-width, so ``covered`` means the label point lies inside the
        # buffered route corridor plus the label tolerance.
        centre_lat = (from_lat + to_lat) / 2.0
        centre_lon = (from_lon + to_lon) / 2.0
        radius_km = float(model_input["corridor_width_km"])
        miss_km = _segment_miss_km(
            float(label["point_lat"]),
            float(label["point_lon"]),
            from_lat,
            from_lon,
            to_lat,
            to_lon,
        )
        covered = miss_km <= radius_km + float(label["tolerance_km"])
        closest_lat, closest_lon = _segment_closest_point(
            float(label["point_lat"]),
            float(label["point_lon"]),
            from_lat,
            from_lon,
            to_lat,
            to_lon,
        )
        return {
            "case_id": case_id,
            "measured": True,
            "label_basis": label_basis,
            "label_source": label_source,
            "leak": leak_block,
            "leak_clean": leak_clean,
            "covered": covered,
            "model": "route_corridor",
            "miss_km": round(miss_km, 2),
            "radius_km": round(radius_km, 2),
            "label_tolerance_km": round(float(label["tolerance_km"]), 2),
            "predicted_centre": {
                "lat": round(centre_lat, 2),
                "lon": round(centre_lon, 2),
            },
            "closest_point": {
                "lat": round(closest_lat, 2),
                "lon": round(closest_lon, 2),
            },
            "reason": (
                "measured from model-input.json (indicative v1 corridor); "
                "miss_km is distance to the segment, predicted_centre is "
                "the segment midpoint"
            ),
        }

    observation = model_input["observation"]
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
        "label_basis": label_basis,
        "label_source": label_source,
        "leak": leak_block,
        "leak_clean": leak_clean,
        "covered": covered,
        "model": "bearing_distance",
        "miss_km": round(miss_km, 2),
        "radius_km": round(radius_km, 2),
        "label_tolerance_km": round(float(label["tolerance_km"]), 2),
        "predicted_centre": {
            "lat": round(centre_lat, 2),
            "lon": round(centre_lon, 2),
        },
        "closest_point": {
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
    rounded to 2 decimal places (public-coordinate precision). For the
    ``route_corridor`` model the centre is the route-segment midpoint,
    ``radius_km`` is the corridor half-width and ``miss_km`` is the
    perpendicular distance from the label point to the route segment.

    Raises ``ValueError`` for a missing cases directory, a manifest entry
    whose case directory does not exist, or an invalid model input, and
    ``OSError``/``json.JSONDecodeError`` for an unreadable or invalid
    manifest.
    """
    base = Path(cases_dir)
    if not base.is_dir():
        raise ValueError(f"benchmark cases directory does not exist: {base}")

    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    private_labels = load_private_labels()
    entries = [
        _measurement_entry(entry, base, private_labels)
        for entry in manifest.get("cases", [])
    ]
    validated = [entry for entry in entries if entry.get("leak_clean") is True]
    return {
        "entries": entries,
        "coverage": {
            "measured": sum(1 for entry in entries if entry["measured"]),
            "covered": sum(1 for entry in entries if entry["covered"] is True),
        },
        # The leak-free view: only a measurement whose evidence and label
        # both precede the cutoff can be called validated.
        "validated": {
            "measured": len(validated),
            "covered": sum(1 for entry in validated if entry["covered"] is True),
            # How many of those compare a model against a label projected
            # from another row's statement: a consistency check, not an
            # accuracy score against an independent wreck position.
            "consistency_only": sum(
                1
                for entry in validated
                if (entry.get("label_basis") or "consistency") == "consistency"
            ),
            "independent_labels": sum(
                1
                for entry in validated
                if entry.get("label_source") == "private_heldout"
            ),
        },
    }


def build_review(manifest_path: str | Path, cases_dir: str | Path) -> dict:
    """The human review packet: one entry per case, with its blockers.

    The packet is the evidence a human needs to sign a freeze, gathered so
    that a review is one sitting instead of one retrieval task per case.
    It contains no new claim: every line is a row, a date or a check that
    already exists in the case.
    """
    base = Path(cases_dir)
    if not base.is_dir():
        raise ValueError(f"benchmark cases directory does not exist: {base}")
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    entries = []
    for entry in manifest.get("cases", []):
        case_id = entry.get("case_id")
        if not case_id:
            raise ValueError("manifest entry has no case_id")
        case_dir = base / case_id
        report = _entry_report(entry, base)
        measured = _measurement_entry(entry, base, load_private_labels())
        measurement = (
            entry.get("measurement")
            if isinstance(entry.get("measurement"), dict)
            else {}
        )
        if measured["measured"] and measured["leak_clean"]:
            status = "measured"
        elif measured["measured"]:
            status = "measured_leaked"
        else:
            status = "not_measurable"
        reason = str(
            measurement.get("reason")
            or ("" if measured["measured"] else "no model-input.json")
        )
        entries.append(
            {
                "case_id": case_id,
                "title": entry.get("title"),
                "cutoff_date": entry.get("cutoff_date"),
                "freeze": report["freeze"],
                "leak": report["leak"],
                "label": report["label"],
                "locality_text": (entry.get("label") or {}).get("locality_text")
                or entry.get("label_coarse"),
                "identifier_kind": (entry.get("label") or {}).get("identifier_kind"),
                "human_checks": entry.get("human_checks") or [],
                "freeze_check_rows": [
                    {
                        "source_id": (row.get("source_id") or "").strip(),
                        "note": (row.get("reliability_notes") or "").strip(),
                    }
                    for row in _data_rows(case_dir)
                    if is_freeze_check_row(row)
                ],
                "measurement": {
                    "status": status,
                    "reason": reason,
                    "leak_clean": measured.get("leak_clean"),
                },
                "label_basis": measured.get("label_basis"),
                "label_source": measured.get("label_source"),
                "independent": (measured.get("leak") or {})
                .get("circularity", {})
                .get("independent"),
            }
        )
    states = [entry["freeze"]["state"] for entry in entries]
    return {
        "entries": entries,
        "summary": {
            "cases": len(entries),
            "freeze_ready_pending_signoff": states.count(FREEZE_READY),
            "not_freezable": states.count(FREEZE_BLOCKED),
            "frozen": states.count(FREEZE_SIGNED),
            "human_check_rows": sum(len(entry["human_checks"]) for entry in entries),
            "freeze_check_rows": sum(
                len(entry["freeze_check_rows"]) for entry in entries
            ),
        },
    }


def render_review(report: dict) -> str:
    """Render a :func:`build_review` report as the review packet markdown."""
    summary = report["summary"]
    lines = [
        "# Freeze review packet",
        "",
        "Generated by `python -m src.benchmark --review`. Regenerate it after any",
        "change to a manifest label, a source row or a cutoff; a test fails when this",
        "file and the generator disagree.",
        "",
        "A case is `freeze_ready_pending_signoff` when the machine checks pass and the",
        "only missing step is a human signature. A case is `not_freezable` when its own",
        "evidence cannot support a label at its cutoff; the blocker names why. Nothing",
        "here is a freeze: only a human signs, by setting `signoff.frozen_by` and",
        "`signoff.frozen_at` in `benchmark/manifest.json`.",
        "",
        "| case | cutoff | state | scored rows | excluded rows |",
        "| --- | --- | --- | --- | --- |",
    ]
    for entry in report["entries"]:
        lines.append(
            f"| {entry['case_id']} | {entry['cutoff_date']} | "
            f"{entry['freeze']['state']} | {entry['leak']['scored_rows']} | "
            f"{len(entry['leak']['excluded_rows'])} |"
        )
    lines.append("")
    lines.append(
        f"{summary['freeze_ready_pending_signoff']} ready for signature, "
        f"{summary['not_freezable']} blocked, {summary['frozen']} signed, "
        f"{summary['freeze_check_rows']} rows naming a before-freeze check, "
        f"{summary['human_check_rows']} human-check lines in total."
    )
    lines.append("")
    for entry in report["entries"]:
        lines.append(f"## {entry['case_id']} — {entry['title']}")
        lines.append("")
        lines.append(f"- cutoff: `{entry['cutoff_date']}`")
        lines.append(f"- state: `{entry['freeze']['state']}`")
        lines.append(f"- label locality: {entry.get('locality_text') or '(none)'}")
        if entry.get("identifier_kind"):
            lines.append(f"- identifier kind: {entry['identifier_kind']}")
        if entry.get("label_basis"):
            lines.append(
                f"- label basis: `{entry['label_basis']}`"
                + (
                    f" (source `{entry['label_source']}`)"
                    if entry.get("label_source")
                    else ""
                )
            )
        if entry.get("independent") is not None:
            lines.append(
                f"- label and observation rows independent: {entry['independent']}"
            )
        lines.append(
            f"- measurement: `{entry['measurement']['status']}`"
            + (
                f" ({entry['measurement']['reason']})"
                if entry["measurement"]["reason"]
                else ""
            )
        )
        scored = entry["leak"]["scored_rows"]
        lines.append(f"- pre-cutoff rows usable: {scored}")
        if entry["leak"]["excluded_rows"]:
            lines.append("- excluded rows:")
            for item in entry["leak"]["excluded_rows"]:
                lines.append(f"  - `{item['source_id']}` — {item['reason']}")
        if entry["freeze"]["blockers"]:
            lines.append("- blocking the freeze:")
            for blocker in entry["freeze"]["blockers"]:
                lines.append(f"  - {blocker}")
        if entry["label"]["provenance"]["rows"]:
            lines.append("- label rows:")
            for item in entry["label"]["provenance"]["rows"]:
                lines.append(f"  - `{item['source_id']}` — {item['status']}")
        if entry["freeze_check_rows"]:
            lines.append("- rows whose notes name a before-freeze check:")
            for item in entry["freeze_check_rows"]:
                note = " ".join(item["note"].split())
                lines.append(f"  - `{item['source_id']}` — {note}")
        if entry["human_checks"]:
            lines.append("- human checks carried from the manifest:")
            for check in entry["human_checks"]:
                lines.append(f"  - {check}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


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
        "--review",
        action="store_true",
        help=(
            "print the human freeze-review packet as markdown "
            "(benchmark/freeze-review.md is its committed copy)"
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
        if args.review:
            sys.stdout.write(render_review(build_review(args.manifest, args.cases_dir)))
            return 0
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
