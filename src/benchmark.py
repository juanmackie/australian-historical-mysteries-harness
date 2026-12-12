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
from src.source_table import validate_case

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "benchmark" / "manifest.json"
DEFAULT_CASES_DIR = ROOT / "benchmark" / "cases"

PROVISIONAL_PREFIXES = ("PROVISIONAL", "MODERN SUMMARY (PROVISIONAL)")
_FREEZE_PENDING_RE = re.compile(r"before freeze", re.IGNORECASE)

_MODELS = ("bearing_distance", "route_corridor")
# Approximate kilometres per degree, the same constants as the overland
# plugin's local tangent plane (110.57 for latitude; 111.32 at the equator
# for longitude, scaled by cos(latitude)).
_KM_PER_DEG_LAT = 110.57
_KM_PER_DEG_LON_EQ = 111.32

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

    label = model_input["label"]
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
