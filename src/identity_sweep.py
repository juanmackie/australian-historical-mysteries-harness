"""Cross-register identity sweep (200x plan sections 3.1-B/C, 4 and 6-P4/P6).

The plan calls name/identity confusion the highest-yield sweep: one vessel
can appear in AUCHD, a state register and a newspaper index with different
dates, tonnages and type spellings. This module pairs rows from different
registers that look like the same vessel and reports what contradicts and
what agrees, so each contradiction can become a small, bounded case.

Scope of this tranche is deliberately narrow:

- Library only. This module is NOT wired into ``src/maturity.py``,
  ``src/run.py`` or any verifier. It is advisory: a human (or a later,
  calibrated maturity rule) decides what a reported pair means.
- Pure functions: no file IO, no network, standard library only.

Thresholds (all uncalibrated v1 defaults, not measured on real registers):

- ``DEFAULT_NAME_THRESHOLD = 0.8``: token-set Jaccard on normalized names.
  Names with extra words score lower (for example 2 shared tokens out of 3
  gives 0.667), so 0.8 tolerates small register spelling differences but
  not an extra distinguishing word.
- ``DEFAULT_MAX_YEAR_DIFF = 2``: years closer than this are treated as
  compatible register noise; a larger gap is a date contradiction.
- ``DEFAULT_MAX_TONNAGE_RATIO = 1.2``: tonnages within 20% are compatible
  (unit/rounding differences); outside that is a tonnage contradiction.
- ``ERA_RULEOUT_YEARS = 25``: a same-name pair whose two known years differ
  by more than this is ruled out entirely as different-era vessels that
  shared a name, and is not returned even as a contradiction. This is a
  fixed rule-out, separate from ``max_year_diff``, because a 30-year gap
  is usually two vessels, not one vessel with bad metadata.

Name normalization (:func:`normalize_vessel_name`) lowercases, removes
periods, turns other punctuation into spaces, collapses whitespace and then
strips leading vessel prefixes (ss, hms, hmas, ahs, rms, mv, sv) repeatedly on
word boundaries, so "H.M.A.S. Sydney", "HMAS Sydney" and "Sydney" all
normalize to "sydney".
Prefix stripping is heuristic: a vessel whose actual name begins with one of
those tokens loses it.

Pairing rules in :func:`find_identity_pairs`:

- Rows are usable only with a non-empty ``source``, ``entry_id`` and a
  normalized ``vessel_name``; missing keys read as empty. Rows from the same
  source never pair (this is a cross-register sweep).
- A pair is a candidate when name similarity is >= ``name_threshold`` and
  the era rule-out does not apply. Every candidate is returned, even with
  zero contradictions: an exact duplicate across registers is a finding,
  and the agreements show why.
- Contradictions are strings such as "year: 1905 vs 1911",
  "tonnage: 900 vs 1500" or "type: barque vs steamer". Values are ordered
  (row_a, row_b) following the canonical pair order.
- Agreements are "name" plus "year", "tonnage" and "type" when both rows
  have the field and it is compatible. Type compatibility uses the coarse
  classes sailing/steam/small/site; an unrecognized type never agrees or
  contradicts.

Empty-name convention: ``name_similarity("", "") == 0.0`` (Jaccard is
undefined for two empty sets; 1.0 would pair two rows with no name
evidence). Rows whose name normalizes to empty are skipped entirely, so
they cannot pair even at ``name_threshold=0.0``.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

DEFAULT_NAME_THRESHOLD = 0.8
DEFAULT_MAX_YEAR_DIFF = 2
DEFAULT_MAX_TONNAGE_RATIO = 1.2
ERA_RULEOUT_YEARS = 25

# Longest first so "hmas" is tried before "hms".
_VESSEL_PREFIXES = ("hmas", "hms", "ahs", "rms", "ss", "mv", "sv")
_PREFIX_RE = re.compile(r"^(?:" + "|".join(_VESSEL_PREFIXES) + r")\b")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")

# Coarse type families, locally mirroring src/scoring.py's sets so this
# module stays standalone. Matching is token-based (not substring-based),
# which avoids traps such as "class" containing "ss".
_SAILING = {"barque", "bark", "ship", "brig", "brigantine", "schooner", "ketch", "yawl"}
_STEAM = {"steamer", "steamship", "ss", "paddle", "paddle-steamer", "tug"}
_SMALL_CRAFT = {"cutter", "lugger", "sloop", "dinghy", "boat"}
_SITE = {"wreck", "site", "hulk", "remains"}


def normalize_vessel_name(name: str | None) -> str:
    """Lowercase, de-punctuate and de-prefix a vessel name.

    Periods are removed (so dotted prefixes such as "H.M.A.S." join into
    "hmas"), other punctuation becomes a space, whitespace collapses, and
    leading prefix tokens are stripped repeatedly on word boundaries::

        "SS Iron Crown" -> "iron crown"
        "H.M.A.S. Sydney" -> "sydney"
        "HMS HMS Victory" -> "victory"
        None or "" -> ""

    Prefix stripping is heuristic and can over-strip a real name that
    begins with one of the prefix tokens.
    """
    text = str(name or "").lower().replace(".", "")
    text = " ".join(_NON_ALNUM.sub(" ", text).split())
    while text:
        stripped = _PREFIX_RE.sub("", text, count=1).strip()
        if stripped == text:
            break
        text = stripped
    return text


def _name_tokens(name: str | None) -> frozenset[str]:
    return frozenset(normalize_vessel_name(name).split())


def _token_similarity(tokens_a: frozenset[str], tokens_b: frozenset[str]) -> float:
    union = tokens_a | tokens_b
    if not union:
        return 0.0
    return len(tokens_a & tokens_b) / len(union)


def name_similarity(a: str | None, b: str | None) -> float:
    """Token-set Jaccard similarity of two normalized vessel names, in [0, 1].

    Both names empty -> 0.0 by the documented convention: two missing
    names are not evidence that two rows are the same vessel. Name order
    and repetition do not matter ("Crown Iron" == "Iron Crown").
    """
    return _token_similarity(_name_tokens(a), _name_tokens(b))


def _parse_number(value: object) -> float | None:
    """Finite float from an int/float/numeric string, else None.

    Booleans, empty strings, non-numeric text, NaN and infinities all give
    None. Commas are removed so "1,500" parses; units such as "950 tons"
    do not, and give None.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).strip().replace(",", "")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    return number if math.isfinite(number) else None


def _parse_year(value: object) -> int | None:
    """Integral year from a number or numeric string, else None."""
    number = _parse_number(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _parse_tonnage(value: object) -> float | None:
    """Positive finite tonnage, else None (zero/negative is not a tonnage)."""
    number = _parse_number(value)
    if number is None or number <= 0:
        return None
    return number


def _type_tokens(vessel_type: object) -> tuple[str, ...]:
    text = str(vessel_type or "").lower()
    return tuple(token for token in _NON_ALNUM.sub(" ", text).split() if token)


def _normalize_type(vessel_type: object) -> str:
    return " ".join(_type_tokens(vessel_type))


def _type_class(vessel_type: object) -> str | None:
    """Coarse class: site, steam, sailing or small, else None (unknown)."""
    tokens = _type_tokens(vessel_type)
    if any(token in _SITE for token in tokens):
        return "site"
    if any(token in _STEAM or token.startswith("steam") for token in tokens):
        return "steam"
    if any(token in _SAILING for token in tokens):
        return "sailing"
    if any(token in _SMALL_CRAFT for token in tokens):
        return "small"
    return None


@dataclass(frozen=True)
class IdentityPair:
    """Two cross-register rows that may describe one vessel.

    ``(source_a, entry_a)`` < ``(source_b, entry_b)`` in canonical order in
    pairs returned by :func:`find_identity_pairs`. ``name_similarity`` is
    in [0, 1] and >= the threshold used. ``contradictions`` and
    ``agreements`` are deterministic tuples of human-readable strings.
    """

    source_a: str
    entry_a: str
    source_b: str
    entry_b: str
    name_similarity: float
    contradictions: tuple[str, ...]
    agreements: tuple[str, ...]


@dataclass(frozen=True)
class _Row:
    source: str
    entry_id: str
    tokens: frozenset[str]  # normalized name tokens
    vessel_type: str  # normalized display form
    type_class: str | None
    year: int | None
    tonnage: float | None


def _usable_rows(rows: Iterable[Mapping[str, Any]]) -> list[_Row]:
    """Parsed rows, canonically sorted by (source, entry_id).

    Skips rows with an empty/missing ``source`` or ``entry_id`` and rows
    whose ``vessel_name`` normalizes to empty (no identity evidence).
    """
    usable: list[_Row] = []
    for row in rows:
        source = str(row.get("source") or "").strip()
        entry_id = str(row.get("entry_id") or "").strip()
        if not source or not entry_id:
            continue
        tokens = _name_tokens(row.get("vessel_name"))
        if not tokens:
            continue
        vessel_type = row.get("vessel_type")
        usable.append(
            _Row(
                source=source,
                entry_id=entry_id,
                tokens=tokens,
                vessel_type=_normalize_type(vessel_type),
                type_class=_type_class(vessel_type),
                year=_parse_year(row.get("year")),
                tonnage=_parse_tonnage(row.get("tonnage")),
            )
        )
    usable.sort(key=lambda row: (row.source, row.entry_id))
    return usable


def _format_number(value: float) -> str:
    return f"{value:g}"


def _build_pair(
    row_a: _Row,
    row_b: _Row,
    similarity: float,
    max_year_diff: int,
    max_tonnage_ratio: float,
) -> IdentityPair:
    contradictions: list[str] = []
    agreements: list[str] = ["name"]

    if row_a.year is not None and row_b.year is not None:
        if abs(row_a.year - row_b.year) > max_year_diff:
            contradictions.append(f"year: {row_a.year} vs {row_b.year}")
        else:
            agreements.append("year")

    if row_a.tonnage is not None and row_b.tonnage is not None:
        ratio = max(row_a.tonnage, row_b.tonnage) / min(row_a.tonnage, row_b.tonnage)
        if ratio > max_tonnage_ratio:
            contradictions.append(
                "tonnage: "
                f"{_format_number(row_a.tonnage)} vs {_format_number(row_b.tonnage)}"
            )
        else:
            agreements.append("tonnage")

    type_a, type_b = row_a.vessel_type, row_b.vessel_type
    if type_a and type_b:
        if type_a == type_b:
            agreements.append("type")
        elif row_a.type_class and row_b.type_class:
            if row_a.type_class == row_b.type_class:
                agreements.append("type")
            else:
                contradictions.append(f"type: {type_a} vs {type_b}")
        # One unrecognized type: make no type claim at all.

    return IdentityPair(
        source_a=row_a.source,
        entry_a=row_a.entry_id,
        source_b=row_b.source,
        entry_b=row_b.entry_id,
        name_similarity=similarity,
        contradictions=tuple(contradictions),
        agreements=tuple(agreements),
    )


def _validate(
    name_threshold: float, max_year_diff: int, max_tonnage_ratio: float
) -> None:
    if not 0.0 <= name_threshold <= 1.0:
        raise ValueError(f"name_threshold must be in [0, 1], got {name_threshold!r}")
    if max_year_diff < 0:
        raise ValueError(f"max_year_diff must be >= 0, got {max_year_diff!r}")
    if max_tonnage_ratio < 1.0:
        raise ValueError(
            f"max_tonnage_ratio must be >= 1, got {max_tonnage_ratio!r}"
        )


def find_identity_pairs(
    rows: Iterable[Mapping[str, Any]],
    *,
    name_threshold: float = DEFAULT_NAME_THRESHOLD,
    max_year_diff: int = DEFAULT_MAX_YEAR_DIFF,
    max_tonnage_ratio: float = DEFAULT_MAX_TONNAGE_RATIO,
) -> list[IdentityPair]:
    """Cross-register candidate pairs for one vessel, sorted deterministically.

    ``rows`` are mappings with ``source``, ``entry_id``, ``vessel_name``,
    ``vessel_type``, ``year`` and ``tonnage`` keys (as in a register CSV,
    for example ``csv.DictReader`` rows); missing keys read as empty.
    ``year`` may be an int or numeric string, ``tonnage`` a float or numeric
    string; unparseable values become None and simply make no year/tonnage
    statement. Rows with an empty source/entry id or empty normalized name
    are skipped.

    Only rows from different sources pair. A pair is returned when name
    similarity is >= ``name_threshold`` and not ruled out as a different
    era (both years known and more than ``ERA_RULEOUT_YEARS`` apart).
    All thresholds are uncalibrated v1 defaults (see the module docstring).

    Candidate pairs come from the prefix filter (Mann et al., VLDB 2016,
    https://www.vldb.org/pvldb/vol9/p636-mann.pdf): name tokens are
    ordered by document frequency (rarest first), and an inverted index
    over each row's prefix -- the first ``size - floor(threshold*size)
    + 2`` tokens (capped at ``size``; the extra token is a
    floating-point safety margin) -- yields every pair whose token
    Jaccard can reach ``name_threshold``, since such a pair overlaps in
    at least ``threshold*size`` tokens of either row. ``name_threshold
    = 0.0`` opts out of filtering and considers every cross-source pair.
    Each pair's entries are in canonical (source, entry_id) order and the
    result is sorted by (-name_similarity, source_a, entry_a, source_b,
    entry_b), so output does not depend on input row order. If rows
    duplicate a (source, entry_id), only the best-ranked pair for that
    (source_a, entry_a, source_b, entry_b) tuple is kept (highest
    similarity, then lexicographic contradictions and agreements), so
    each pair tuple appears at most once; a duplicated row key may
    still appear in pairs with different counterparts.
    """
    _validate(name_threshold, max_year_diff, max_tonnage_ratio)
    usable = _usable_rows(rows)

    pairs: list[IdentityPair] = []

    def consider(index: int, other: int) -> None:
        row_a = usable[index]
        row_b = usable[other]
        if row_a.source == row_b.source:
            return
        similarity = _token_similarity(row_a.tokens, row_b.tokens)
        if similarity < name_threshold:
            return
        if (
            row_a.year is not None
            and row_b.year is not None
            and abs(row_a.year - row_b.year) > ERA_RULEOUT_YEARS
        ):
            return
        pairs.append(
            _build_pair(row_a, row_b, similarity, max_year_diff, max_tonnage_ratio)
        )

    if name_threshold == 0.0:
        for index in range(len(usable)):
            for other in range(index + 1, len(usable)):
                consider(index, other)
    else:
        frequency: Counter[str] = Counter()
        for row in usable:
            frequency.update(row.tokens)
        # Probe-then-index per row (see src/reprint_detector.py): candidate
        # storage stays per-row even when many rows share a prefix token.
        index_by_token: dict[str, list[int]] = {}
        for index, row in enumerate(usable):
            ordered = sorted(row.tokens, key=lambda token: (frequency[token], token))
            prefix_len = min(
                len(row.tokens),
                len(row.tokens) - int(name_threshold * len(row.tokens)) + 2,
            )
            prefix = ordered[:prefix_len]
            probing: set[int] = set()
            for token in prefix:
                probing.update(index_by_token.get(token, ()))
            for previous in probing:
                consider(previous, index)
            for token in prefix:
                index_by_token.setdefault(token, []).append(index)

    pairs.sort(
        key=lambda pair: (
            -pair.name_similarity,
            pair.source_a,
            pair.entry_a,
            pair.source_b,
            pair.entry_b,
            pair.contradictions,
            pair.agreements,
        )
    )
    best: list[IdentityPair] = []
    seen: set[tuple[str, str, str, str]] = set()
    for pair in pairs:
        key = (pair.source_a, pair.entry_a, pair.source_b, pair.entry_b)
        if key in seen:
            continue
        seen.add(key)
        best.append(pair)
    return best


def sweep_summary(pairs: Iterable[IdentityPair]) -> dict[str, Any]:
    """Counts for a sweep result: pairs, pairs with contradictions, kinds.

    ``by_contradiction_kind`` counts each contradiction's field name (the
    text before the first ':'), sorted by kind for deterministic output.
    """
    pair_list = list(pairs)
    kinds: Counter[str] = Counter()
    with_contradictions = 0
    for pair in pair_list:
        if pair.contradictions:
            with_contradictions += 1
        for contradiction in pair.contradictions:
            kinds[contradiction.split(":", 1)[0].strip()] += 1
    return {
        "pairs": len(pair_list),
        "with_contradictions": with_contradictions,
        "by_contradiction_kind": dict(sorted(kinds.items())),
    }
