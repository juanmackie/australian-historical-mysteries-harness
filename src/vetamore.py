"""Multi-observation bearing reconstruction (the Vetamore technique).

Reimplemented from the method described in the Vetamore case study
(https://github.com/byrohan/Vetamore; ideas only, no code copied — see
``references/upstream-audit.md``): a historical account gives distances
and directions from two or more known reference points on an unknown
compass convention. Instead of trusting one reading, test every
combination of convention (true vs magnetic with a dated declination)
and distance unit (nautical vs statute miles), score each combination
by how well its projected endpoints agree (the endpoint gap), and
compute three position estimates per combination:

- endpoint midpoint: project each stated distance, average the points;
- bearing-ray intersection: least-squares crossing of the bearing rays
  (ranges not used);
- reciprocal bearings: find the point that sees each reference in
  the opposite direction to the one reported from it.

Rank every candidate in the case catalogue by distance to each
estimate. Report the plurality winner with its win fraction, and
call it consistent only when it ranks first under every combination
and mode; the endpoint gap of the winning
combination is the convention check that does not use any candidate.
Also fit the single common rotation that best closes the endpoints and
compare it with the predicted declination as a diagnostic.

Outputs are search-priority estimates, not identifications: ranking
first under every combination still needs an independent physical or
archival identifier. Precise coordinates stay in the case inputs;
analysis rows carry distances and ranks, and the runner publishes only
rounded public positions.

Stdlib only, spherical Earth via :mod:`src.navigation` primitives.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, degrees, isfinite, radians, sin, sqrt
from typing import Iterable, Mapping

from src.navigation import (
    CandidatePosition,
    Declination,
    ReferencePoint,
    compass_to_true,
    destination_point,
    haversine_km,
    initial_bearing_deg,
    nautical_miles_to_km,
    normalise_bearing,
    statute_miles_to_km,
)

CONVENTIONS = ("true", "magnetic")
UNITS = ("nautical", "statute")
MAX_REPORTS = 20
# A winning combination is only decisive when its endpoint gap is at least
# this many times smaller than the runner-up's. Below it, compass-point
# rounding cannot tell the conventions apart, and reporting one as "the"
# convention would be a guess dressed as a result.
AMBIGUITY_MARGIN_RATIO = 1.5

_UNIT_KM = {
    "nautical": nautical_miles_to_km,
    "statute": statute_miles_to_km,
    "km": float,
}


@dataclass(frozen=True)
class DirectionReport:
    """One reported direction+distance from a known reference point.

    ``distance`` is in ``unit`` (``nautical``/``statute`` miles are the
    ambiguous historical "miles"; ``km`` is explicit). The compass
    convention is deliberately not recorded here: combinations test it.
    """

    reference: ReferencePoint
    bearing_deg: float
    distance: float
    unit: str = "nautical"

    def __post_init__(self) -> None:
        if self.unit not in _UNIT_KM:
            raise ValueError(
                f"unit must be one of {sorted(_UNIT_KM)}, got {self.unit!r}"
            )
        if not isfinite(self.bearing_deg) or not isfinite(self.distance):
            raise ValueError("bearing and distance must be finite")
        if self.distance < 0:
            raise ValueError("distance must be non-negative")


@dataclass(frozen=True)
class ModeEstimate:
    mode: str
    lat: float
    lon: float


@dataclass(frozen=True)
class ConventionResult:
    """One convention+unit combination and its three estimates."""

    convention: str
    unit: str
    endpoint_gap_km: float
    estimates: tuple[ModeEstimate, ...]
    endpoints: tuple[tuple[float, float], ...]
    optimal_rotation_deg: float


@dataclass(frozen=True)
class CandidateDistance:
    convention: str
    unit: str
    mode: str
    candidate_id: str
    distance_km: float
    rank: int


@dataclass(frozen=True)
class VetamoreAnalysis:
    results: tuple[ConventionResult, ...]
    candidate_distances: tuple[CandidateDistance, ...]
    best_convention: str
    best_unit: str
    primary_lat: float
    primary_lon: float
    mode_spread_km: float
    # Strict consistency: set only when the same candidate ranks first
    # under every combination and mode. ``winner_id`` is the plurality
    # winner regardless, with its win fraction for honest reporting.
    consistent_winner_id: str | None
    winner_id: str | None = None
    winner_wins: int = 0
    winner_total: int = 0
    winner_fraction: float = 0.0
    # How clearly the winning combination beat the runner-up. Compass-point
    # rounding makes several convention/unit combinations close the endpoints
    # almost equally well, so a near-tie must not read as a finding.
    gap_margin_ratio: float = 0.0
    convention_ambiguous: bool = False

    def best_result(self) -> ConventionResult:
        return next(
            r
            for r in self.results
            if r.convention == self.best_convention and r.unit == self.best_unit
        )

    def comparison_rows(self) -> list[dict[str, object]]:
        """CSV-ready distance-rank rows for every combination+mode."""
        gaps = {(r.convention, r.unit): r.endpoint_gap_km for r in self.results}
        return [
            {
                "convention": row.convention,
                "unit": row.unit,
                "mode": row.mode,
                "endpoint_gap_km": round(gaps[(row.convention, row.unit)], 3),
                "candidate_id": row.candidate_id,
                "distance_km": round(row.distance_km, 3),
                "rank": row.rank,
            }
            for row in self.candidate_distances
        ]


def _wrap_deg(value: float) -> float:
    return (value + 180.0) % 360.0 - 180.0


def _centroid(points: list[tuple[float, float]]) -> tuple[float, float]:
    x = y = z = 0.0
    for lat, lon in points:
        phi, lam = radians(lat), radians(lon)
        x += cos(phi) * cos(lam)
        y += cos(phi) * sin(lam)
        z += sin(phi)
    norm = sqrt(x * x + y * y + z * z)
    if norm < 1e-9:
        # Antipodal (or near-antipodal) points: the mean direction is
        # dominated by floating-point noise, not a usable centroid.
        raise ValueError("points cancel out; no centroid")
    return degrees(atan2(z, sqrt(x * x + y * y))), degrees(atan2(y, x))


def _true_bearings(
    reports: list[DirectionReport],
    convention: str,
    declinations: Mapping[str, Declination],
) -> list[float]:
    bearings: list[float] = []
    for report in reports:
        if convention == "true":
            bearings.append(normalise_bearing(report.bearing_deg))
        else:
            declination = declinations.get(report.reference.name)
            if declination is None:
                raise ValueError(
                    f"magnetic combination needs a declination for {report.reference.name!r}"
                )
            bearings.append(compass_to_true(report.bearing_deg, declination))
    return bearings


def _distances_km(reports: list[DirectionReport], unit: str) -> list[float]:
    # Explicit km reports stay km; ambiguous "miles" reports take the
    # combination's unit.
    return [
        float(r.distance) if r.unit == "km" else _UNIT_KM[unit](r.distance)
        for r in reports
    ]


def _solve_bearings(
    reports: list[DirectionReport],
    true_bearings: list[float],
    *,
    reciprocal: bool,
    start: tuple[float, float],
) -> tuple[float, float] | None:
    """Levenberg-Marquardt solve for the point matching all bearings.

    Forward mode minimises (bearing ref->point) - stated. Reciprocal
    mode minimises (bearing point->ref) - (stated + 180). Residuals in
    degrees; numeric Jacobian in degrees of lat/lon. Steps are damped
    and only accepted when they reduce the residual norm (a plain
    Gauss-Newton step can overshoot and oscillate forever — regression
    geometry in tests/test_vetamore.py). Returns None when no point
    matches to tolerance, so the caller can degrade that mode instead
    of aborting the whole analysis.
    """
    lat, lon = start

    def residuals(lat_: float, lon_: float) -> list[float]:
        # Normalise first: Jacobian probes step past ±180 routinely.
        lon_ = ((lon_ + 180.0) % 360.0) - 180.0
        out: list[float] = []
        for report, stated in zip(reports, true_bearings):
            ref = report.reference
            if reciprocal:
                actual = initial_bearing_deg(lat_, lon_, ref.lat, ref.lon)
                out.append(_wrap_deg(actual - (stated + 180.0)))
            else:
                actual = initial_bearing_deg(ref.lat, ref.lon, lat_, lon_)
                out.append(_wrap_deg(actual - stated))
        return out

    lam = 1e-3
    current = residuals(lat, lon)
    current_norm = sum(v * v for v in current)
    for _ in range(200):
        if max(abs(v) for v in current) < 1e-9:
            return lat, lon
        step = 1e-5
        jac: list[list[float]] = []
        for axis in (0, 1):
            if axis == 0:
                shifted = residuals(lat + step, lon)
            else:
                shifted = residuals(lat, lon + step)
            jac.append([(s - b) / step for s, b in zip(shifted, current)])
        a11 = sum(v * v for v in jac[0])
        a22 = sum(v * v for v in jac[1])
        a12 = sum(x * y for x, y in zip(jac[0], jac[1]))
        b1 = -sum(x * r for x, r in zip(jac[0], current))
        b2 = -sum(y * r for y, r in zip(jac[1], current))
        accepted = False
        for _attempt in range(60):
            d11 = a11 + lam * (a11 if a11 > 0 else 1.0)
            d22 = a22 + lam * (a22 if a22 > 0 else 1.0)
            det = d11 * d22 - a12 * a12
            if abs(det) < 1e-18:
                return None
            dlat = (b1 * d22 - b2 * a12) / det
            dlon = (d11 * b2 - a12 * b1) / det
            largest = max(abs(dlat), abs(dlon))
            if largest > 5.0:
                scale = 5.0 / largest
                dlat *= scale
                dlon *= scale
            trial_lat = max(-89.0, min(89.0, lat + dlat))
            trial_lon = ((lon + dlon + 180.0) % 360.0) - 180.0
            trial = residuals(trial_lat, trial_lon)
            trial_norm = sum(v * v for v in trial)
            if trial_norm < current_norm:
                lat, lon = trial_lat, trial_lon
                current, current_norm = trial, trial_norm
                lam = max(lam / 3.0, 1e-12)
                accepted = True
                break
            lam *= 10.0
            if lam > 1e15:
                return None
        if not accepted:
            return None
    return (lat, lon) if max(abs(v) for v in current) < 1e-6 else None


def _optimal_rotation(
    reports: list[DirectionReport],
    true_bearings: list[float],
    distances_km: list[float],
) -> float:
    """Common bearing rotation (deg) minimising the endpoint gap.

    Coarse grid over the full circle-step range, then golden-section
    refinement around the best grid point — the gap objective is not
    unimodal over a wide range, and high-latitude declinations can
    exceed ±45 degrees.
    """

    def gap(delta: float) -> float:
        endpoints = [
            destination_point(r.reference.lat, r.reference.lon, b + delta, d)
            for r, b, d in zip(reports, true_bearings, distances_km)
        ]
        widest = 0.0
        for i in range(len(endpoints)):
            for j in range(i + 1, len(endpoints)):
                widest = max(widest, haversine_km(*endpoints[i], *endpoints[j]))
        return widest

    grid = [float(d) for d in range(-180, 180)]
    best_delta = min(grid, key=gap)
    lo, hi = best_delta - 1.0, best_delta + 1.0
    golden = (sqrt(5.0) - 1.0) / 2.0
    x1 = hi - golden * (hi - lo)
    x2 = lo + golden * (hi - lo)
    f1, f2 = gap(x1), gap(x2)
    for _ in range(80):
        if f1 > f2:
            lo = x1
            x1, f1 = x2, f2
            x2 = lo + golden * (hi - lo)
            f2 = gap(x2)
        else:
            hi = x2
            x2, f2 = x1, f1
            x1 = hi - golden * (hi - lo)
            f1 = gap(x1)
    return (lo + hi) / 2.0


def analyse_reports(
    reports: Iterable[DirectionReport],
    declinations: Mapping[str, Declination] | None = None,
    candidates: Iterable[CandidatePosition] = (),
) -> VetamoreAnalysis:
    """Run the full Vetamore comparison over every combination.

    Combinations: convention true (always) and magnetic (only when a
    declination is supplied for every reference), crossed with unit
    nautical/statute for ambiguous "miles" reports (explicit km
    reports stay km). The best combination is the smallest endpoint
    gap; the primary estimate is its endpoint midpoint.

    The best combination is only called decisive when its endpoint gap is at
    least :data:`AMBIGUITY_MARGIN_RATIO` times smaller than the runner-up's.
    Compass-point rounding routinely puts the runner-up inside that margin, in
    which case ``convention_ambiguous`` is True and ``gap_margin_ratio``
    records how close it was: the estimate is still returned, but a reader
    must not treat the convention as settled. ``benchmark/reconstruction``
    measures both numbers on generated positions.
    """
    report_list = list(reports)
    if len(report_list) > MAX_REPORTS:
        raise ValueError(
            f"at most {MAX_REPORTS} direction reports are supported, got {len(report_list)}"
        )
    if len(report_list) < 2:
        raise ValueError("the Vetamore technique needs at least two direction reports")
    if len({r.reference.name for r in report_list}) < 2:
        raise ValueError(
            "direction reports need at least two distinct reference points"
        )
    decl = dict(declinations or {})
    conventions = ["true"]
    if all(r.reference.name in decl for r in report_list):
        conventions.append("magnetic")
    if any(r.unit in ("nautical", "statute") for r in report_list):
        units = ["nautical", "statute"]
    else:
        units = ["km"]
    candidate_list = list(candidates)

    results: list[ConventionResult] = []
    for convention in conventions:
        true_bearings = _true_bearings(report_list, convention, decl)
        for unit in units:
            distances = _distances_km(report_list, unit)
            endpoints = [
                destination_point(r.reference.lat, r.reference.lon, b, d)
                for r, b, d in zip(report_list, true_bearings, distances)
            ]
            gap = 0.0
            for i in range(len(endpoints)):
                for j in range(i + 1, len(endpoints)):
                    gap = max(gap, haversine_km(*endpoints[i], *endpoints[j]))
            try:
                midpoint = _centroid(endpoints)
            except ValueError:
                midpoint = endpoints[0]  # antipodal endpoints: degrade
            try:
                ray = _solve_bearings(
                    report_list, true_bearings, reciprocal=False, start=midpoint
                )
            except (ValueError, OverflowError):
                ray = None
            try:
                rec = _solve_bearings(
                    report_list, true_bearings, reciprocal=True, start=midpoint
                )
            except (ValueError, OverflowError):
                rec = None
            # A mode whose solve fails is omitted (degraded), never
            # fatal: the midpoint estimate always exists.
            estimate_list = [ModeEstimate("midpoint", midpoint[0], midpoint[1])]
            if ray is not None:
                estimate_list.append(ModeEstimate("ray_intersection", ray[0], ray[1]))
            if rec is not None:
                estimate_list.append(ModeEstimate("reciprocal", rec[0], rec[1]))
            estimates = tuple(estimate_list)
            results.append(
                ConventionResult(
                    convention=convention,
                    unit=unit,
                    endpoint_gap_km=gap,
                    estimates=estimates,
                    endpoints=tuple(endpoints),
                    optimal_rotation_deg=_optimal_rotation(
                        report_list, true_bearings, distances
                    ),
                )
            )

    def _combo_order(result: ConventionResult) -> tuple[float, int, int]:
        unit_index = UNITS.index(result.unit) if result.unit in UNITS else 0
        return (
            result.endpoint_gap_km,
            CONVENTIONS.index(result.convention),
            unit_index,
        )

    best = min(results, key=_combo_order)
    primary = best.estimates[0]  # midpoint mode
    spread_points = [(e.lat, e.lon) for e in best.estimates]
    gaps = sorted(result.endpoint_gap_km for result in results)
    best_gap = gaps[0] if gaps else 0.0
    runner_up = gaps[1] if len(gaps) > 1 else best_gap
    margin_ratio = (runner_up / best_gap) if best_gap > 0.0 else float("inf")

    mode_spread = 0.0
    for i in range(len(spread_points)):
        for j in range(i + 1, len(spread_points)):
            mode_spread = max(
                mode_spread, haversine_km(*spread_points[i], *spread_points[j])
            )

    distances: list[CandidateDistance] = []
    for result in results:
        for estimate in result.estimates:
            ranked = sorted(
                (
                    haversine_km(estimate.lat, estimate.lon, c.lat, c.lon),
                    c.candidate_id,
                )
                for c in candidate_list
            )
            for rank, (distance, candidate_id) in enumerate(ranked, start=1):
                distances.append(
                    CandidateDistance(
                        convention=result.convention,
                        unit=result.unit,
                        mode=estimate.mode,
                        candidate_id=candidate_id,
                        distance_km=distance,
                        rank=rank,
                    )
                )
    winner: str | None = None
    winner_wins = 0
    winner_total = 0
    if candidate_list:
        wins: dict[str, int] = {}
        totals: dict[str, float] = {}
        counts: dict[str, int] = {}
        for row in distances:
            totals[row.candidate_id] = (
                totals.get(row.candidate_id, 0.0) + row.distance_km
            )
            counts[row.candidate_id] = counts.get(row.candidate_id, 0) + 1
            if row.rank == 1:
                wins[row.candidate_id] = wins.get(row.candidate_id, 0) + 1
        winner = min(
            candidate_list,
            key=lambda c: (
                -wins.get(c.candidate_id, 0),
                totals[c.candidate_id] / counts[c.candidate_id],
                c.candidate_id,
            ),
        ).candidate_id
        winner_wins = wins.get(winner, 0)
        winner_total = sum(len(r.estimates) for r in results)
    winner_fraction = (winner_wins / winner_total) if winner_total else 0.0
    consistent_winner = (
        winner
        if winner is not None and winner_total > 0 and winner_fraction == 1.0
        else None
    )
    return VetamoreAnalysis(
        results=tuple(results),
        candidate_distances=tuple(distances),
        best_convention=best.convention,
        best_unit=best.unit,
        gap_margin_ratio=margin_ratio,
        convention_ambiguous=margin_ratio < AMBIGUITY_MARGIN_RATIO,
        primary_lat=primary.lat,
        primary_lon=primary.lon,
        mode_spread_km=mode_spread,
        consistent_winner_id=consistent_winner,
        winner_id=winner,
        winner_wins=winner_wins,
        winner_total=winner_total,
        winner_fraction=winner_fraction,
    )


def parse_observations(
    spec: object,
    source_ids: Iterable[str] | None = None,
) -> tuple[list[DirectionReport], dict[str, Declination]]:
    """Validate an observations.json spec into reports + declinations.

    The file is agent-writable case input, so every field is checked
    and errors name ``inputs/observations.json``. When ``source_ids``
    is given (the case's sources.csv ids), every observation and
    declination must carry a ``source_id`` present in that set — a
    report with no opened source behind it is not evidence.
    """
    prefix = "inputs/observations.json"
    if not isinstance(spec, dict):
        raise ValueError(f"{prefix}: top level must be an object")
    allowed_ids = set(source_ids) if source_ids is not None else None

    def check_source_id(owner: str, value: object) -> str:
        if allowed_ids is None:
            return str(value or "")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{prefix}: {owner} requires a source_id")
        if value.strip() not in allowed_ids:
            raise ValueError(
                f"{prefix}: {owner} source_id {value.strip()!r} is not in sources.csv"
            )
        return value.strip()

    raw_observations = spec.get("observations")
    if not isinstance(raw_observations, list) or not (
        2 <= len(raw_observations) <= MAX_REPORTS
    ):
        raise ValueError(
            f"{prefix}: observations must be a list of 2..{MAX_REPORTS} reports"
        )
    reports: list[DirectionReport] = []
    for index, item in enumerate(raw_observations):
        owner = f"observations[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{prefix}: {owner} must be an object")
        ref_raw = item.get("reference")
        if not isinstance(ref_raw, dict):
            raise ValueError(f"{prefix}: {owner}.reference must be an object")
        try:
            reference = ReferencePoint(
                str(ref_raw.get("name") or ""),
                float(ref_raw["lat"]),
                float(ref_raw["lon"]),
            )
            bearing = float(item["bearing_deg"])
            distance = float(item["distance"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(
                f"{prefix}: {owner} has invalid numeric fields: {error}"
            ) from error
        check_source_id(owner, item.get("source_id"))
        try:
            reports.append(
                DirectionReport(
                    reference,
                    bearing,
                    distance,
                    str(item.get("distance_unit", "nautical")),
                )
            )
        except ValueError as error:
            raise ValueError(f"{prefix}: {owner}: {error}") from error

    raw_declinations = spec.get("declinations") or {}
    if not isinstance(raw_declinations, dict):
        raise ValueError(
            f"{prefix}: declinations must be an object keyed by reference name"
        )
    declinations: dict[str, Declination] = {}
    for name, values in raw_declinations.items():
        owner = f"declinations[{name!r}]"
        if not isinstance(values, dict):
            raise ValueError(f"{prefix}: {owner} must be an object")
        source_id = check_source_id(owner, values.get("source_id"))
        source_text = str(values.get("source") or "").strip()
        source = (
            f"{source_id}: {source_text}"
            if source_id and source_text
            else (source_id or source_text)
        )
        try:
            declinations[str(name)] = Declination(
                value_deg=float(values["value_deg"]),
                uncertainty_deg=float(values["uncertainty_deg"]),
                source=source,
                date=str(values["date"]),
                place=str(values["place"]) if values.get("place") else None,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{prefix}: {owner} is invalid: {error}") from error
    referenced = {r.reference.name for r in reports}
    unused = sorted(set(declinations) - referenced)
    if unused:
        raise ValueError(
            f"{prefix}: declinations keys {unused} match no observation reference "
            f"{sorted(referenced)} (typo? magnetic combination would be skipped)"
        )
    return reports, declinations
