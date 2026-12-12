"""Navigation primitives for historical bearing-and-distance reconstructions.

Conventions
-----------
* All angles are degrees.
* A declination is the angle from true north to magnetic north, positive east.
  Therefore ``true = magnetic + declination``. In much of Australia the
  declination is east; in the 1917 Irish example that inspired this module it
  was west and negative.
* Distances are kilometres unless a function name says otherwise.
* Positions are WGS84 latitude/longitude in decimal degrees. Calculations use
  a spherical Earth; the error over the tens of kilometres typical of a
  historical report is small, but it is stated as a modelling assumption.

The module is deliberately free of case data. A case supplies its own reference
points, dated declination value and source, and candidate list.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date as Date
from math import asin, atan2, cos, degrees, isfinite, radians, sin, sqrt
from pathlib import Path
from typing import Iterable, Protocol

EARTH_RADIUS_KM = 6371.0088
KM_PER_NAUTICAL_MILE = 1.852
KM_PER_STATUTE_MILE = 1.609344


def normalise_bearing(bearing_deg: float) -> float:
    """Return a bearing in [0, 360)."""
    return float(bearing_deg) % 360.0


def nautical_miles_to_km(value: float) -> float:
    return float(value) * KM_PER_NAUTICAL_MILE


def statute_miles_to_km(value: float) -> float:
    return float(value) * KM_PER_STATUTE_MILE


def _check_lat_lon(lat: float, lon: float) -> None:
    if not (isfinite(lat) and isfinite(lon)):
        raise ValueError(f"latitude and longitude must be finite: {lat!r}, {lon!r}")
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"latitude out of range: {lat}")
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"longitude out of range: {lon}")


@dataclass(frozen=True)
class Declination:
    """A dated magnetic declination with its provenance.

    ``value_deg`` is positive east of true north. ``uncertainty_deg`` is the
    stated one-sigma or plausible range, whichever the source provides; the
    case must say which in ``source``.
    """

    value_deg: float
    uncertainty_deg: float
    source: str
    date: str
    place: str | None = None

    def __post_init__(self) -> None:
        if not isfinite(self.value_deg):
            raise ValueError("declination value must be finite")
        if not isfinite(self.uncertainty_deg) or self.uncertainty_deg < 0:
            raise ValueError("declination uncertainty must be a finite, non-negative number")
        if not str(self.source).strip():
            raise ValueError("declination requires a source")
        if not str(self.date).strip():
            raise ValueError("declination requires a date")

    @property
    def value_rad(self) -> float:
        return radians(self.value_deg)


def compass_to_true(bearing_deg: float, declination: Declination) -> float:
    """Convert a magnetic bearing to true north (east declination is added)."""
    return normalise_bearing(bearing_deg + declination.value_deg)


def true_to_compass(bearing_deg: float, declination: Declination) -> float:
    """Convert a true bearing to magnetic north (east declination is removed)."""
    return normalise_bearing(bearing_deg - declination.value_deg)


def destination_point(
    lat: float, lon: float, bearing_deg: float, distance_km: float
) -> tuple[float, float]:
    """Return the point reached from ``(lat, lon)`` along a great circle.

    Uses the spherical destination formula. The result is ``(lat, lon)`` with
    longitude normalised to [-180, 180).
    """
    _check_lat_lon(lat, lon)
    if not isfinite(bearing_deg):
        raise ValueError("bearing must be finite")
    if not isfinite(distance_km) or distance_km < 0:
        raise ValueError("distance must be a finite, non-negative number")
    phi1, lam1 = radians(lat), radians(lon)
    theta = radians(normalise_bearing(bearing_deg))
    delta = distance_km / EARTH_RADIUS_KM
    phi2 = asin(sin(phi1) * cos(delta) + cos(phi1) * sin(delta) * cos(theta))
    lam2 = lam1 + atan2(
        sin(theta) * sin(delta) * cos(phi1),
        cos(delta) - sin(phi1) * sin(phi2),
    )
    return degrees(phi2), ((degrees(lam2) + 180.0) % 360.0) - 180.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres on the spherical Earth."""
    _check_lat_lon(lat1, lon1)
    _check_lat_lon(lat2, lon2)
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi = phi2 - phi1
    dlam = radians(lon2 - lon1)
    a = sin(dphi / 2.0) ** 2 + cos(phi1) * cos(phi2) * sin(dlam / 2.0) ** 2
    a = min(1.0, max(0.0, a))
    return 2.0 * EARTH_RADIUS_KM * atan2(sqrt(a), sqrt(1.0 - a))


def initial_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial great-circle bearing from point 1 to point 2, in [0, 360)."""
    _check_lat_lon(lat1, lon1)
    _check_lat_lon(lat2, lon2)
    phi1, phi2 = radians(lat1), radians(lat2)
    dlam = radians(lon2 - lon1)
    y = sin(dlam) * cos(phi2)
    x = cos(phi1) * sin(phi2) - sin(phi1) * cos(phi2) * cos(dlam)
    return normalise_bearing(degrees(atan2(y, x)))


@dataclass(frozen=True)
class ReferencePoint:
    """A known place from which a historical observer took a bearing."""

    name: str
    lat: float
    lon: float

    def __post_init__(self) -> None:
        _check_lat_lon(self.lat, self.lon)
        if not str(self.name).strip():
            raise ValueError("reference point requires a name")


@dataclass(frozen=True)
class BearingDistance:
    """A historical observation: bearing and distance from a reference point.

    ``bearing_type`` is ``"true"`` or ``"magnetic"``. A magnetic observation
    needs a :class:`Declination` when reconstructed. Uncertainties are ranges
    stated by the historian: half-widths in degrees and kilometres.
    """

    reference: ReferencePoint
    bearing_deg: float
    distance_km: float
    bearing_type: str = "true"
    bearing_uncertainty_deg: float = 0.0
    distance_uncertainty_km: float = 0.0

    def __post_init__(self) -> None:
        if self.bearing_type not in {"true", "magnetic"}:
            raise ValueError("bearing_type must be 'true' or 'magnetic'")
        if not isfinite(self.bearing_deg):
            raise ValueError("bearing must be finite")
        if not isfinite(self.distance_km) or self.distance_km < 0:
            raise ValueError("distance must be a finite, non-negative number")
        if not isfinite(self.bearing_uncertainty_deg) or self.bearing_uncertainty_deg < 0:
            raise ValueError("bearing uncertainty must be finite and non-negative")
        if not isfinite(self.distance_uncertainty_km) or self.distance_uncertainty_km < 0:
            raise ValueError("distance uncertainty must be finite and non-negative")


@dataclass(frozen=True)
class ReconstructedPosition:
    """A reconstructed position with its uncertainty.

    ``uncertainty_radius_km`` is a conservative radius: distance uncertainty
    plus the arc length spanned by bearing and declination uncertainty.
    ``uncertainty_polygon`` is a closed ring of ``(lat, lon)`` points built from
    the bearing and distance ranges, or empty when both ranges are zero.
    """

    lat: float
    lon: float
    true_bearing_deg: float
    distance_km: float
    uncertainty_radius_km: float
    uncertainty_polygon: tuple[tuple[float, float], ...] = ()
    method: str = "spherical great-circle destination"


def _uncertainty_polygon(
    reference: ReferencePoint,
    true_bearing: float,
    distance_km: float,
    angular_uncertainty_deg: float,
    distance_uncertainty_km: float,
    points: int,
) -> tuple[tuple[float, float], ...]:
    if points < 8:
        raise ValueError("polygon needs at least 8 points")
    half = max(1, points // 2)
    inner = max(0.0, distance_km - distance_uncertainty_km)
    outer = distance_km + distance_uncertainty_km
    ring: list[tuple[float, float]] = []
    for i in range(half + 1):
        fraction = i / half
        bearing = true_bearing - angular_uncertainty_deg + 2.0 * angular_uncertainty_deg * fraction
        ring.append(destination_point(reference.lat, reference.lon, bearing, outer))
    for i in range(half + 1):
        fraction = i / half
        bearing = true_bearing + angular_uncertainty_deg - 2.0 * angular_uncertainty_deg * fraction
        ring.append(destination_point(reference.lat, reference.lon, bearing, inner))
    ring.append(ring[0])
    return tuple(ring)


def reconstruct(
    observation: BearingDistance,
    declination: Declination | None = None,
    polygon_points: int = 32,
) -> ReconstructedPosition:
    """Reconstruct a position from a bearing and distance.

    A magnetic bearing requires a dated :class:`Declination` with a source.
    A true bearing must not be silently corrected: passing a non-zero
    declination with a true bearing raises.
    """
    if observation.bearing_type == "magnetic":
        if declination is None:
            raise ValueError("a magnetic bearing requires a Declination with a source and date")
        true_bearing = compass_to_true(observation.bearing_deg, declination)
        declination_uncertainty = declination.uncertainty_deg
    else:
        if declination is not None and abs(declination.value_deg) > 1e-12:
            raise ValueError("a true bearing must not be corrected with a non-zero declination")
        true_bearing = normalise_bearing(observation.bearing_deg)
        declination_uncertainty = 0.0

    lat, lon = destination_point(
        observation.reference.lat,
        observation.reference.lon,
        true_bearing,
        observation.distance_km,
    )
    angular_uncertainty = observation.bearing_uncertainty_deg + declination_uncertainty
    radius = observation.distance_uncertainty_km + observation.distance_km * radians(
        angular_uncertainty
    )
    polygon: tuple[tuple[float, float], ...] = ()
    if angular_uncertainty > 0.0 or observation.distance_uncertainty_km > 0.0:
        polygon = _uncertainty_polygon(
            observation.reference,
            true_bearing,
            observation.distance_km,
            angular_uncertainty,
            observation.distance_uncertainty_km,
            polygon_points,
        )
    return ReconstructedPosition(
        lat=lat,
        lon=lon,
        true_bearing_deg=true_bearing,
        distance_km=observation.distance_km,
        uncertainty_radius_km=radius,
        uncertainty_polygon=polygon,
    )


@dataclass(frozen=True)
class CandidatePosition:
    """A surveyed or registered site that could match the reconstruction."""

    candidate_id: str
    lat: float
    lon: float

    def __post_init__(self) -> None:
        _check_lat_lon(self.lat, self.lon)
        if not str(self.candidate_id).strip():
            raise ValueError("candidate requires an id")


@dataclass(frozen=True)
class RankedCandidate:
    rank: int
    candidate_id: str
    distance_km: float
    within_radius: bool


def rank_candidates(
    position: ReconstructedPosition,
    candidates: Iterable[CandidatePosition],
    radius_km: float | None = None,
) -> list[RankedCandidate]:
    """Rank candidates by distance from a reconstructed position.

    ``radius_km`` defaults to the reconstruction's uncertainty radius. Ties are
    broken by candidate id so the output is deterministic.
    """
    limit = position.uncertainty_radius_km if radius_km is None else float(radius_km)
    rows = [
        (
            haversine_km(position.lat, position.lon, candidate.lat, candidate.lon),
            candidate.candidate_id,
        )
        for candidate in candidates
    ]
    rows.sort(key=lambda row: (row[0], row[1]))
    return [
        RankedCandidate(
            rank=index,
            candidate_id=candidate_id,
            distance_km=distance,
            within_radius=distance <= limit,
        )
        for index, (distance, candidate_id) in enumerate(rows, start=1)
    ]


class DeclinationModel(Protocol):
    """Interface for a dated historical geomagnetic field model."""

    def declination(self, lat: float, lon: float, on: Date) -> Declination:
        ...


@dataclass(frozen=True)
class ConstantDeclinationModel:
    """A model that returns one documented value regardless of place or date.

    Use only when the case has a single dated declination source covering the
    whole search area. The returned value keeps its original source and date.
    """

    value: Declination

    def declination(self, lat: float, lon: float, on: Date) -> Declination:
        _check_lat_lon(lat, lon)
        return self.value


class GUFM1Model:
    """Optional interface for the gufm1 historical geomagnetic model.

    gufm1 coefficient files are not bundled with this repository. Supply a
    local coefficient file and implement the evaluation, or convert the
    coefficients to declination values with an external tool and record them
    as :class:`Declination` values. This stub never invents a value.
    """

    def __init__(self, coefficient_path: str | Path | None = None) -> None:
        self.coefficient_path = Path(coefficient_path) if coefficient_path else None

    def declination(self, lat: float, lon: float, on: Date) -> Declination:
        raise NotImplementedError(
            "gufm1 evaluation is not implemented. Obtain the gufm1 coefficients "
            "(Jackson, Jonkers and Walker, 2000) and evaluate them, or import a "
            "dated declination value from a published source. Never guess a value."
        )
