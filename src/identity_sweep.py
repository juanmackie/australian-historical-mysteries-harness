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
- Measured, not judged: ``benchmark/linkage/score.py`` scores the defaults
  against a synthetic answer key (``METRIC linkage_f1``), including lure
  pairs that must stay unpaired. Change a rule, re-run it.
- Cost: candidate generation is proportional to shared character
  trigrams, so a sweep over a few thousand rows takes seconds, not
  milliseconds (about 6,200 invented rows: 0.3 s with exact-token
  blocking only, 5 s with the character pass and its score cache). The
  pass buys the one-word typo and joined-compound cases; a small register
  used by the runners and cases is unaffected.

Thresholds (v1 defaults, measured against the synthetic linkage corpus
and still not measured on real registers):

- ``DEFAULT_NAME_THRESHOLD = 0.8``: the bar the name evidence must reach.
  The primary measure is token-set Jaccard on normalized names; names with
  extra words score lower (2 shared tokens out of 3 gives 0.667), so 0.8
  tolerates small register spelling differences but not an extra
  distinguishing word. The same number is the floor for the two fallbacks
  (:func:`token_alignment_similarity` and :func:`_joined_name_identical`),
  so there is one threshold to reason about, not three.
- ``DEFAULT_MAX_YEAR_DIFF = 2``: years closer than this are treated as
  compatible register noise; a larger gap is a date contradiction.
- ``DEFAULT_MAX_TONNAGE_RATIO = 1.2``: tonnages within 20% are compatible
  (unit/rounding differences); outside that is a tonnage contradiction.
- ``ERA_RULEOUT_YEARS = 25``: a same-name pair whose two known years differ
  by more than this is ruled out entirely as different-era vessels that
  shared a name, and is not returned even as a contradiction. This is a
  fixed rule-out, separate from ``max_year_diff``, because a 30-year gap
  is usually two vessels, not one vessel with bad metadata.

Name normalization (:func:`normalize_vessel_name`) folds accents and
transliterates the non-ASCII Latin letters NFKD leaves atomic
(:func:`fold_accents`), lowercases, removes periods, turns other punctuation
into spaces, collapses whitespace and then strips leading vessel prefixes
(ss, hms, hmas, ahs, rms, mv, sv) repeatedly on word boundaries, so
"H.M.A.S. Sydney", "HMAS Sydney", "Mæander"/"Maeander" and "Sydney" all
normalize to one key. Prefix stripping is heuristic: a vessel whose actual
name begins with one of those tokens loses it.

Token canonicalization (:func:`_name_token_list`) then rewrites spelled and
roman numerals as digits ("forty seven" -> "47", "IX" -> "9"), so a number
written two ways is not a different name.

Pairing rules in :func:`find_identity_pairs`:

- Rows are usable only with a non-empty ``source``, ``entry_id`` and a
  normalized ``vessel_name``; missing keys read as empty. Rows from the same
  source never pair (this is a cross-register sweep).
- A pair is a candidate when the name evidence reaches ``name_threshold``
  and the era rule-out does not apply. Every candidate is returned, even
  with zero contradictions: an exact duplicate across registers is a
  finding, and the agreements show why. A single contradiction is
  reported, never acted on: registers copy rows with a stale year, a
  wrong tonnage or a stale rig word.
- The one veto is two independent fields disagreeing at once
  (:func:`_is_contradicted_identity`): a differing type class together
  with a tonnage ratio of at least ``SEVERE_TONNAGE_RATIO``. That is a
  different hull, not one hull with bad metadata.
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
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

DEFAULT_NAME_THRESHOLD = 0.8
DEFAULT_MAX_YEAR_DIFF = 2
DEFAULT_MAX_TONNAGE_RATIO = 1.2
ERA_RULEOUT_YEARS = 25
# Shortest token that may be treated as a misspelt version of another
# token. Below this, a shared letter or two scores high without evidence.
MIN_VARIANT_TOKEN = 3
# Tonnage ratio that cannot be rounding or a gross/net register
# difference. The compatible ratio above is 1.2 (20 percent); a factor of
# two is a different hull.
SEVERE_TONNAGE_RATIO = 2.0

# Longest first so "hmas" is tried before "hms".
_VESSEL_PREFIXES = ("hmas", "hms", "ahs", "rms", "ss", "mv", "sv")
_PREFIX_RE = re.compile(r"^(?:" + "|".join(_VESSEL_PREFIXES) + r")\b")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")

# Letters that neither NFKD decomposition nor accent stripping reduces to an
# ASCII letter (UAX #15 compatibility equivalence leaves them atomic), mapped
# to the spelling a plain-ASCII register would use. Templates follow the
# Latin-ASCII transliteration table (Unicode CLDR's Latin_ASCII.txt):
# ae/oe/ss/d/th/l forms.
_TRANSLITERATION = str.maketrans(
    {
        "\u00e6": "ae",  # ae ligature
        "\u00c6": "AE",
        "\u0153": "oe",  # oe ligature
        "\u0152": "OE",
        "\u00f8": "o",  # o with stroke
        "\u00d8": "O",
        "\u00df": "ss",  # sharp s
        "\u00f0": "d",  # eth
        "\u00d0": "D",
        "\u00fe": "th",  # thorn
        "\u00de": "TH",
        "\u0142": "l",  # l with stroke
        "\u0141": "L",
        "\u0111": "d",  # d with stroke
        "\u0110": "D",
    }
)


def fold_accents(text: str) -> str:
    """Reduce accented and non-ASCII Latin letters to their ASCII spelling.

    Compatibility decomposition (NFKD) turns ``é`` into ``e`` plus a
    combining mark, which is then dropped; the letters NFKD leaves atomic
    (``æ``, ``ø``, ``ß``, ``ð``, ``þ``, ``ł``, ``đ``) are transliterated
    with :data:`_TRANSLITERATION`. Other scripts are left untouched, so a
    name in Cyrillic or Chinese is not silently emptied.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return stripped.translate(_TRANSLITERATION)

# Coarse type families, locally mirroring src/scoring.py's sets so this
# module stays standalone. Matching is token-based (not substring-based),
# which avoids traps such as "class" containing "ss".
_SAILING = {"barque", "bark", "ship", "brig", "brigantine", "schooner", "ketch", "yawl"}
_STEAM = {"steamer", "steamship", "ss", "paddle", "paddle-steamer", "tug"}
_SMALL_CRAFT = {"cutter", "lugger", "sloop", "dinghy", "boat"}
_SITE = {"wreck", "site", "hulk", "remains"}


def normalize_vessel_name(name: str | None) -> str:
    """Lowercase, de-punctuate, de-accent and de-prefix a vessel name.

    Accented and non-ASCII Latin letters are folded to their ASCII spelling
    first (``Mæander`` -> ``maander``, ``Dún Aengus`` -> ``dun aengus``) so
    that one register writing the plain letter does not read as a different
    name. Periods are then removed (so dotted prefixes such as "H.M.A.S."
    join into "hmas"), other punctuation becomes a space, whitespace
    collapses, and leading prefix tokens are stripped repeatedly on word
    boundaries::

        "SS Iron Crown" -> "iron crown"
        "H.M.A.S. Sydney" -> "sydney"
        "HMS HMS Victory" -> "victory"
        None or "" -> ""

    Prefix stripping is heuristic and can over-strip a real name that
    begins with one of the prefix tokens.
    """
    text = fold_accents(str(name or "")).lower().replace(".", "")
    text = " ".join(_NON_ALNUM.sub(" ", text).split())
    while text:
        stripped = _PREFIX_RE.sub("", text, count=1).strip()
        if stripped == text:
            break
        text = stripped
    return text


# Spelled cardinals a register may use where another writes digits, and
# roman numerals up to twelve. Words combine ("forty seven" -> 47), so the
# token count matches the digit form.
_UNIT_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}
_TEEN_WORDS = {
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_TENS_WORDS = {
    "ten": 10,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_ROMAN_WORDS = {
    "ii": 2,
    "iii": 3,
    "iv": 4,
    "vi": 6,
    "vii": 7,
    "viii": 8,
    "ix": 9,
    "xi": 11,
    "xii": 12,
    "xx": 20,
}


def _canonical_number_tokens(words: list[str]) -> list[str]:
    """Rewrite spelled and roman numerals as digits, merging a tens word.

    ``forty seven`` becomes one token ``47`` so it lines up with ``47`` from
    the other register, and ``ix`` becomes ``9``. Only unambiguous tokens
    are rewritten: single-letter roman numerals (``i``, ``v``, ``x``) are
    left alone because they are also plausible initials.
    """
    out: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        if word in _TENS_WORDS:
            tens = _TENS_WORDS[word]
            if index + 1 < len(words) and words[index + 1] in _UNIT_WORDS:
                out.append(str(tens + _UNIT_WORDS[words[index + 1]]))
                index += 2
                continue
            out.append(str(tens))
            index += 1
            continue
        if word in _UNIT_WORDS:
            out.append(str(_UNIT_WORDS[word]))
            index += 1
            continue
        if word in _TEEN_WORDS:
            out.append(str(_TEEN_WORDS[word]))
            index += 1
            continue
        if word in _ROMAN_WORDS:
            out.append(str(_ROMAN_WORDS[word]))
            index += 1
            continue
        out.append(word)
        index += 1
    return out


def _name_token_list(name: str | None) -> tuple[str, ...]:
    """Normalized name tokens in their original order.

    Order matters for one rule only -- joining a compound name written as
    two words ("Gold Fields" -> "goldfields") -- so the list is kept
    alongside the set.
    """
    return tuple(_canonical_number_tokens(normalize_vessel_name(name).split()))


def _name_tokens(name: str | None) -> frozenset[str]:
    return frozenset(_name_token_list(name))


def _name_trigrams(name: str | None) -> frozenset[str]:
    """Character trigrams of a padded normalized name.

    The name is padded with spaces so a one- or two-letter name still has
    trigrams, and so a word boundary is part of the key ("north beacon"
    keeps "h b" and "n n"). Trigram blocking is what lets a misspelt
    one-word name reach the scorer at all: with exact-token blocking it
    shares no token with its variant and is never compared.
    """
    padded = f" {normalize_vessel_name(name)} "
    return frozenset(
        padded[index : index + 3] for index in range(len(padded) - 2)
    )


def _token_similarity(tokens_a: frozenset[str], tokens_b: frozenset[str]) -> float:
    union = tokens_a | tokens_b
    if not union:
        return 0.0
    return len(tokens_a & tokens_b) / len(union)


@lru_cache(maxsize=200_000)
def jaro_winkler_similarity(a: str, b: str) -> float:
    """Jaro-Winkler similarity of two strings, in [0, 1].

    The Jaro part counts characters that match within a sliding window of
    ``max(len) // 2 - 1`` positions and halves the transposition count; the
    Winkler part adds a bonus of ``0.1`` per shared leading character (up
    to four) when the Jaro value already exceeds ``0.7``. This is the
    string comparator used in the Fellegi-Sunter model of record linkage,
    where it gives partial credit for typographical variation instead of
    treating a misspelt word as a different word.

    Both strings are compared as given; callers normalise first. The
    result is cached: a register repeats its words, so the same token pairs
    are scored once per sweep rather than once per candidate pair. The
    cache is bounded and keyed on the two strings, so it cannot change a
    result.
    """
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    window = max(la, lb) // 2 - 1
    if window < 0:
        window = 0
    flags_a = [False] * la
    flags_b = [False] * lb
    matches = 0
    for i, char in enumerate(a):
        low = max(0, i - window)
        high = min(i + window, lb - 1)
        for j in range(low, high + 1):
            if not flags_b[j] and b[j] == char:
                flags_a[i] = flags_b[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    k = 0
    transpositions = 0
    for i in range(la):
        if flags_a[i]:
            while not flags_b[k]:
                k += 1
            if a[i] != b[k]:
                transpositions += 1
            k += 1
    transpositions //= 2
    jaro = (
        matches / la + matches / lb + (matches - transpositions) / matches
    ) / 3.0
    if jaro <= 0.7:
        return jaro
    prefix = 0
    for char_a, char_b in zip(a[:4], b[:4]):
        if char_a != char_b:
            break
        prefix += 1
    return jaro + prefix * 0.1 * (1.0 - jaro)


def _perfect_matching(
    tokens_a: tuple[str, ...], tokens_b: tuple[str, ...], floor: float
) -> list[float] | None:
    """One-to-one token alignment where every pair scores at least ``floor``.

    Returns the aligned similarities (one per token) or ``None`` when the
    token counts differ or no perfect matching reaches the floor. Kuhn's
    augmenting-path algorithm, so a greedy first choice cannot block a
    later token; token counts are register-scale (single digits), so the
    cubic bound is irrelevant.

    An aligned token pair must either be the same token or both be at
    least :data:`MIN_VARIANT_TOKEN` characters long. Two-letter strings
    reach a high Jaro-Winkler score on a shared letter alone ("an" and "a"
    score 0.85), which is a shorter string, not a misspelling.
    """
    if len(tokens_a) != len(tokens_b) or not tokens_a:
        return None
    edges: list[list[int]] = []
    weights: dict[tuple[int, int], float] = {}
    for i, token_a in enumerate(tokens_a):
        allowed = []
        for j, token_b in enumerate(tokens_b):
            score = jaro_winkler_similarity(token_a, token_b)
            weights[(i, j)] = score
            comparable = token_a == token_b or (
                len(token_a) >= MIN_VARIANT_TOKEN
                and len(token_b) >= MIN_VARIANT_TOKEN
            )
            if comparable and score >= floor:
                allowed.append(j)
        edges.append(allowed)
    match_b = [-1] * len(tokens_b)

    def assign(i: int, seen: list[bool]) -> bool:
        for j in edges[i]:
            if seen[j]:
                continue
            seen[j] = True
            if match_b[j] == -1 or assign(match_b[j], seen):
                match_b[j] = i
                return True
        return False

    for i in range(len(tokens_a)):
        if not assign(i, [False] * len(tokens_b)):
            return None
    return [weights[(match_b[j], j)] for j in range(len(tokens_b))]


def _joined_name_identical(row_a: _Row, row_b: _Row) -> bool:
    """True when the two names are the same string once the spaces go.

    ``gold fields`` and ``goldfields`` are one name, not two. The joined
    form must reach :data:`MIN_VARIANT_TOKEN` characters (so initials are
    not glued together) and the two rows must share a character trigram,
    the same character evidence the other rescues require.
    """
    joined = "".join(row_a.name_tokens)
    if joined != "".join(row_b.name_tokens) or len(joined) < MIN_VARIANT_TOKEN:
        return False
    return bool(row_a.trigrams & row_b.trigrams)


def token_alignment_similarity(
    tokens_a: tuple[str, ...], tokens_b: tuple[str, ...], floor: float
) -> float | None:
    """Average one-to-one token similarity, or ``None`` when unusable.

    Only names with the same number of tokens qualify: an extra
    distinguishing word means a different name, not a variant spelling.
    Every aligned token pair must reach ``floor``, and the average must
    reach it too, so one good token cannot carry an unrelated one.

    Callers also require at least one shared character trigram; that turns
    the aligned pair into character evidence a reader can see, and it is
    the precondition the trigram block enumerates.
    """
    aligned = _perfect_matching(tokens_a, tokens_b, floor)
    if aligned is None:
        return None
    average = sum(aligned) / len(aligned)
    return average if average >= floor else None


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
    tokens: frozenset[str]  # normalized name tokens, set form
    name_tokens: tuple[str, ...]  # the same tokens, in original order
    trigrams: frozenset[str]  # padded-name trigrams, for candidate blocking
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
        name_tokens = _name_token_list(row.get("vessel_name"))
        if not name_tokens:
            continue
        tokens = frozenset(name_tokens)
        vessel_type = row.get("vessel_type")
        usable.append(
            _Row(
                source=source,
                entry_id=entry_id,
                tokens=tokens,
                name_tokens=name_tokens,
                trigrams=_name_trigrams(row.get("vessel_name")),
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


def _is_contradicted_identity(row_a: _Row, row_b: _Row) -> bool:
    """True when two independent fields each rule out one vessel.

    A single contradiction stays a reported contradiction: copied register
    rows really do carry a wrong year, a wrong tonnage or a stale rig
    word. Two unrelated disagreements are different: a sailing vessel and
    a steamer whose tonnages differ by a factor of two or more are not one
    hull with bad metadata, whatever the names say. This is the
    Fellegi-Sunter idea of weighing a whole comparison rather than
    deciding on one field, kept to the two fields whose scales are not
    guesswork.
    """
    if not (
        row_a.type_class
        and row_b.type_class
        and row_a.type_class != row_b.type_class
    ):
        return False
    if row_a.tonnage is None or row_b.tonnage is None:
        return False
    ratio = max(row_a.tonnage, row_b.tonnage) / min(row_a.tonnage, row_b.tonnage)
    return ratio >= SEVERE_TONNAGE_RATIO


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

    Only rows from different sources pair. A pair is returned when the name
    evidence reaches ``name_threshold``, the two fields in
    :func:`_is_contradicted_identity` do not both rule it out, and it is not
    ruled out as a different era (both years known and more than
    ``ERA_RULEOUT_YEARS`` apart). ``name_similarity`` on a returned pair is
    the token-set Jaccard when that already reached the threshold, the
    aligned token score when the typo rescue applied, or 1.0 when the
    joined-compound rule applied; it is always >= ``name_threshold``.

    Candidate pairs come from two filters: the prefix filter over name
    tokens, and a character-trigram filter that catches misspelt one-word
    names the token filter cannot see. The token prefix filter (Mann et al., VLDB 2016,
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
            # Token-set Jaccard reads a misspelt word as a different word.
            # Fall back to a one-to-one token alignment scored by the
            # Jaro-Winkler comparator so a typographical variant of the same
            # name is still a candidate.
            aligned = token_alignment_similarity(
                row_a.name_tokens, row_b.name_tokens, name_threshold
            )
            # Both rescues require a shared character trigram: it is the
            # character evidence a reader can check, and it is also the
            # trigram block's precondition, so candidate generation cannot
            # lose a pair the gate would accept.
            if aligned is not None and (row_a.trigrams & row_b.trigrams):
                similarity = aligned
            elif _joined_name_identical(row_a, row_b):
                # A compound name written as one word in one register and
                # two in the other is the same name.
                similarity = 1.0
            else:
                return
        if _is_contradicted_identity(row_a, row_b):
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

        # The prefix filter above is complete for token-set Jaccard, but a
        # misspelt one-word name shares no token at all, so the alignment
        # rule in ``consider`` would never see its variant. A second pass
        # over shared character trigrams supplies those candidates. Scored
        # the same way, so this only widens candidate generation.
        index_by_trigram: dict[str, list[int]] = {}
        for index, row in enumerate(usable):
            probing = set()
            for trigram in row.trigrams:
                probing.update(index_by_trigram.get(trigram, ()))
            for previous in probing:
                consider(previous, index)
            for trigram in row.trigrams:
                index_by_trigram.setdefault(trigram, []).append(index)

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
