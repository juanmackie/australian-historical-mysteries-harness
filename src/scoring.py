"""Transparent candidate scoring for historical mystery cases.

Every score is decomposed into named components with a weight, a 0-1 score,
the weighted contribution and a human-readable explanation. Contradictions are
listed separately with a severity and penalty. There is no opaque total: a
reader can reconstruct the arithmetic from the output row.

Weights are case policy, not truth. A case must state them in its assumptions
log and show sensitivity to them where a ranking depends on a close margin.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date as Date
from math import exp, isfinite, log
from typing import Iterable, Mapping

from src.navigation import haversine_km

UNKNOWN_SCORE = 0.5

_SAILING = {"barque", "bark", "ship", "brig", "brigantine", "schooner", "ketch", "yawl"}
_STEAM = {"steamer", "steamship", "ss", "paddle", "paddle-steamer", "tug"}
_SMALL_CRAFT = {"cutter", "lugger", "sloop", "dinghy", "boat"}
_SITE = {"wreck", "site", "hulk", "remains"}

_STOPWORDS = {
    "and",
    "the",
    "of",
    "cargo",
    "general",
    "misc",
    "miscellaneous",
    "unknown",
}


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if isfinite(number) else None


def _split_list(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return tuple(part.strip() for part in re.split(r"[;,|]", str(value)) if part.strip())


def parse_year(value: object) -> float | None:
    """Return a decimal year from YYYY, YYYY-MM or YYYY-MM-DD, else None."""
    if value is None:
        return None
    text = str(value).strip()
    match = re.match(r"^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?$", text)
    if not match:
        return None
    year = int(match.group(1))
    month = int(match.group(2) or 1)
    day = int(match.group(3) or 1)
    try:
        parsed = Date(year, month, day)
    except ValueError:
        return None
    return year + (parsed.timetuple().tm_yday - 1) / 365.25


@dataclass(frozen=True)
class ScoreWeights:
    """Weights and scales for the scoring policy. All values are visible."""

    distance: float = 40.0
    date: float = 20.0
    type_size: float = 20.0
    cargo: float = 10.0
    contradiction_scale: float = 30.0
    distance_scale_km: float = 15.0
    date_tolerance_years: float = 2.0
    date_scale_years: float = 5.0
    postdate_allowance_years: float = 0.5
    size_scale: float = 0.35
    search_radius_km: float = 50.0

    def __post_init__(self) -> None:
        for name in (
            "distance",
            "date",
            "type_size",
            "cargo",
            "contradiction_scale",
            "distance_scale_km",
            "date_scale_years",
            "size_scale",
            "search_radius_km",
        ):
            value = getattr(self, name)
            if not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a positive finite number")
        if self.date_tolerance_years < 0:
            raise ValueError("date tolerance must be non-negative")
        if self.postdate_allowance_years < 0:
            raise ValueError("postdate allowance must be non-negative")


@dataclass(frozen=True)
class Candidate:
    """A surveyed or registered candidate site."""

    candidate_id: str
    lat: float
    lon: float
    name: str | None = None
    event_date: str | None = None
    site_type: str | None = None
    length_m: float | None = None
    beam_m: float | None = None
    tonnage: float | None = None
    cargo: str | None = None
    materials: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()
    notes: str | None = None

    @classmethod
    def from_mapping(cls, row: Mapping[str, object]) -> "Candidate":
        tonnage, length = _parse_size(row.get("tonnage_or_size"))
        lat = _optional_float(row.get("position_lat"))
        lon = _optional_float(row.get("position_lon"))
        if lat is None:
            lat = _optional_float(row.get("public_lat"))
        if lon is None:
            lon = _optional_float(row.get("public_lon"))
        if lat is None or lon is None:
            raise ValueError(f"candidate {row.get('candidate_id')!r} has no usable position")
        return cls(
            candidate_id=str(row.get("candidate_id") or "").strip(),
            lat=lat,
            lon=lon,
            name=(str(row.get("candidate_name_if_any")).strip() or None)
            if row.get("candidate_name_if_any")
            else None,
            event_date=(str(row.get("date_event")).strip() or None) if row.get("date_event") else None,
            site_type=(str(row.get("type_or_rig")).strip() or None) if row.get("type_or_rig") else None,
            length_m=_optional_float(row.get("length_m")) or length,
            beam_m=_optional_float(row.get("beam_m")),
            tonnage=_optional_float(row.get("tonnage")) or tonnage,
            cargo=(str(row.get("cargo_or_materials")).strip() or None)
            if row.get("cargo_or_materials")
            else None,
            materials=_split_list(row.get("materials")),
            source_ids=_split_list(row.get("source_ids")),
            notes=(str(row.get("notes")).strip() or None) if row.get("notes") else None,
        )


def _parse_size(value: object) -> tuple[float | None, float | None]:
    """Parse '900 tons' or '48 m' into (tonnage, length). Never guesses a unit."""
    if value is None:
        return None, None
    text = str(value).strip().lower()
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not match:
        return None, None
    number = float(match.group(1))
    if re.search(r"\b(t|ton|tons|tonnage)\b", text):
        return number, None
    if re.search(r"\b(m|metre|metres|meter|meters)\b", text):
        return None, number
    return None, None


@dataclass(frozen=True)
class EvidenceProfile:
    """What the historical evidence establishes about the lost vessel.

    Unknown fields are allowed and score as neutral, never as zero. The case
    must say why each value is known.
    """

    event_date: str | None = None
    vessel_type: str | None = None
    length_m: float | None = None
    beam_m: float | None = None
    tonnage: float | None = None
    cargo_terms: tuple[str, ...] = ()
    materials: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScoreComponent:
    name: str
    weight: float
    score: float
    contribution: float
    explanation: str


@dataclass(frozen=True)
class Contradiction:
    code: str
    severity: float
    penalty: float
    explanation: str
    eliminates: bool = False


@dataclass
class ScoreBreakdown:
    candidate_id: str
    components: tuple[ScoreComponent, ...]
    contradictions: tuple[Contradiction, ...]
    positive_total: float
    penalty_total: float
    total: float
    eliminated: bool
    rank: int | None = None

    def component(self, name: str) -> ScoreComponent:
        for item in self.components:
            if item.name == name:
                return item
        raise KeyError(name)

    def explanation(self) -> str:
        parts = [f"{c.name}: {c.score:.2f} x {c.weight:g} = {c.contribution:.2f}" for c in self.components]
        if self.contradictions:
            parts.append(
                "contradictions: "
                + "; ".join(f"{c.code} (-{c.penalty:.2f})" for c in self.contradictions)
            )
        return " | ".join(parts)

    def to_row(self) -> dict[str, object]:
        row: dict[str, object] = {
            "rank": self.rank if self.rank is not None else "",
            "candidate_id": self.candidate_id,
            "total": round(self.total, 4),
            "eliminated": "yes" if self.eliminated else "no",
            "positive_total": round(self.positive_total, 4),
            "penalty_total": round(self.penalty_total, 4),
            "contradiction_codes": ";".join(c.code for c in self.contradictions),
            "breakdown": self.explanation(),
        }
        for component in self.components:
            row[f"{component.name}_score"] = round(component.score, 4)
            row[f"{component.name}_contribution"] = round(component.contribution, 4)
        return row


def _type_family(site_type: str | None) -> str | None:
    if not site_type:
        return None
    text = site_type.lower().strip()
    if text in _SITE:
        return "site"
    if any(word in text for word in _STEAM):
        return "steam"
    if any(word in text for word in _SAILING):
        return "sailing"
    if any(word in text for word in _SMALL_CRAFT):
        return "small-craft"
    return text


def type_score(candidate_type: str | None, evidence_type: str | None) -> tuple[float, str]:
    candidate_family = _type_family(candidate_type)
    evidence_family = _type_family(evidence_type)
    if candidate_family is None or evidence_family is None:
        return UNKNOWN_SCORE, "type unknown; neutral score"
    if candidate_family == evidence_family:
        return 1.0, f"type families agree ({evidence_family})"
    if {candidate_family, evidence_family} <= {"sailing", "small-craft"}:
        return 0.6, "both are sail-powered but different rig classes"
    if {candidate_family, evidence_family} <= {"steam", "sailing"}:
        return 0.2, "steam and sail are incompatible propulsion types"
    return 0.3, f"different type families ({candidate_family} vs {evidence_family})"


def _size_score(
    candidate_value: float | None, evidence_value: float | None, scale: float
) -> tuple[float, str]:
    if candidate_value is None or evidence_value is None or candidate_value <= 0 or evidence_value <= 0:
        return UNKNOWN_SCORE, "size unknown; neutral score"
    ratio = candidate_value / evidence_value
    score = exp(-abs(log(ratio)) / scale)
    return score, f"size ratio {ratio:.2f}"


def _tokens(*values: str | None) -> set[str]:
    tokens: set[str] = set()
    for value in values:
        if not value:
            continue
        for token in re.split(r"[^a-z0-9]+", value.lower()):
            if token and token not in _STOPWORDS and len(token) > 1:
                tokens.add(token)
    return tokens


def cargo_score(candidate: Candidate, profile: EvidenceProfile) -> tuple[float, str]:
    candidate_tokens = _tokens(candidate.cargo, *candidate.materials)
    evidence_tokens = _tokens(*profile.cargo_terms, *profile.materials)
    if not candidate_tokens or not evidence_tokens:
        return UNKNOWN_SCORE, "cargo or materials unknown on one side; neutral score"
    overlap = candidate_tokens & evidence_tokens
    union = candidate_tokens | evidence_tokens
    score = len(overlap) / len(union)
    return score, f"cargo token overlap {sorted(overlap) or 'none'} (Jaccard {score:.2f})"


def _date_score(
    candidate_year: float | None, evidence_year: float | None, weights: ScoreWeights
) -> tuple[float, str]:
    if candidate_year is None or evidence_year is None:
        return UNKNOWN_SCORE, "date unknown on one side; neutral score"
    difference = abs(candidate_year - evidence_year)
    if difference <= weights.date_tolerance_years:
        return 1.0, f"dates within {difference:.1f} years (tolerance {weights.date_tolerance_years:g})"
    excess = difference - weights.date_tolerance_years
    score = exp(-excess / weights.date_scale_years)
    return score, f"dates differ by {difference:.1f} years"


def score_candidate(
    candidate: Candidate,
    position_lat: float,
    position_lon: float,
    profile: EvidenceProfile,
    weights: ScoreWeights | None = None,
) -> ScoreBreakdown:
    """Score one candidate and return every component and contradiction."""
    policy = weights or ScoreWeights()
    distance = haversine_km(position_lat, position_lon, candidate.lat, candidate.lon)
    distance_score = exp(-distance / policy.distance_scale_km)
    distance_explanation = (
        f"{distance:.2f} km from the reconstructed position; "
        f"exp(-d/{policy.distance_scale_km:g})"
    )

    candidate_year = parse_year(candidate.event_date)
    evidence_year = parse_year(profile.event_date)
    date_component, date_explanation = _date_score(candidate_year, evidence_year, policy)

    type_value, type_explanation = type_score(candidate.site_type, profile.vessel_type)
    length_value, length_explanation = _size_score(candidate.length_m, profile.length_m, policy.size_scale)
    tonnage_value, tonnage_explanation = _size_score(candidate.tonnage, profile.tonnage, policy.size_scale)
    size_values = [value for value, known in (
        (length_value, candidate.length_m is not None and profile.length_m is not None),
        (tonnage_value, candidate.tonnage is not None and profile.tonnage is not None),
    ) if known]
    size_value = sum(size_values) / len(size_values) if size_values else UNKNOWN_SCORE
    size_explanation = "; ".join(
        item for item in (length_explanation, tonnage_explanation) if "unknown" not in item
    ) or "size unknown; neutral score"
    type_size_value = 0.5 * type_value + 0.5 * size_value
    type_size_explanation = f"{type_explanation}; {size_explanation}"

    cargo_value, cargo_explanation = cargo_score(candidate, profile)

    components = (
        ScoreComponent(
            "distance", policy.distance, distance_score, policy.distance * distance_score,
            distance_explanation,
        ),
        ScoreComponent(
            "date", policy.date, date_component, policy.date * date_component, date_explanation
        ),
        ScoreComponent(
            "type_size", policy.type_size, type_size_value, policy.type_size * type_size_value,
            type_size_explanation,
        ),
        ScoreComponent(
            "cargo", policy.cargo, cargo_value, policy.cargo * cargo_value, cargo_explanation
        ),
    )
    positive_total = sum(component.contribution for component in components)

    contradictions: list[Contradiction] = []

    def add(code: str, severity: float, explanation: str, eliminates: bool = False) -> None:
        contradictions.append(
            Contradiction(
                code=code,
                severity=severity,
                penalty=severity * policy.contradiction_scale,
                explanation=explanation,
                eliminates=eliminates,
            )
        )

    if candidate_year is not None and evidence_year is not None:
        if candidate_year > evidence_year + policy.postdate_allowance_years:
            add(
                "candidate_lost_after_target",
                1.0,
                f"candidate event {candidate.event_date} postdates the target {profile.event_date}",
                eliminates=True,
            )
    if distance > policy.search_radius_km:
        add(
            "position_outside_search_radius",
            0.4,
            f"{distance:.1f} km exceeds the {policy.search_radius_km:g} km search radius",
        )
    if _type_family(candidate.site_type) and _type_family(profile.vessel_type):
        if type_value <= 0.2:
            add("incompatible_type", 0.5, type_explanation)
    if candidate.length_m and profile.length_m:
        ratio = candidate.length_m / profile.length_m
        if ratio > 3.0 or ratio < 1.0 / 3.0:
            add("incompatible_size", 0.5, f"length ratio {ratio:.2f}")
    if not candidate.source_ids:
        add("no_register_source", 0.3, "candidate has no source id in the register")
    if cargo_value == 0.0:
        add("cargo_conflict", 0.2, cargo_explanation)

    penalty_total = sum(item.penalty for item in contradictions)
    eliminated = any(item.eliminates for item in contradictions)
    total = max(0.0, positive_total - penalty_total)
    return ScoreBreakdown(
        candidate_id=candidate.candidate_id,
        components=components,
        contradictions=tuple(contradictions),
        positive_total=positive_total,
        penalty_total=penalty_total,
        total=total,
        eliminated=eliminated,
    )


def rank_candidates(breakdowns: Iterable[ScoreBreakdown]) -> list[ScoreBreakdown]:
    """Rank by total, putting eliminated candidates last, then by id."""
    ordered = sorted(
        breakdowns,
        key=lambda item: (item.eliminated, -item.total, item.candidate_id),
    )
    for index, item in enumerate(ordered, start=1):
        item.rank = index
    return ordered
