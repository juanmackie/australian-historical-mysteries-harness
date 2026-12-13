"""Reprint / independence detector (200x plan section 3.1-A L2, section 6-P2).

Colonial newspapers reprinted each other heavily, so several ``sources.csv``
rows can be one syndicated report rather than independent evidence. L2
Sourced requires at least 2 independent sources; this advisory detector
flags pairs of rows whose ``verbatim_quote`` values are near-duplicates, so
a human (or a later, calibrated maturity rule) can discount them.

Scope of this tranche is deliberately narrow:

- Library only. This module is NOT wired into ``src/maturity.py`` or any
  verifier. The default threshold (0.8) is a starting point from the plan,
  not a value calibrated on real reprints/OCR; calibration needs real data.
- Stdlib only, no network.

Similarity is the Jaccard index of word 5-shingles (see :func:`similarity`).
Two documented deviations from ``src.quote_verifier`` matching, which is
case-sensitive provenance checking:

- Similarity lowercases after ``normalize_text``. A reprint that differs
  only in case is still a reprint; provenance is stricter than similarity.
- Punctuation is NOT stripped (words keep trailing punctuation from
  ``normalize_text(...).split()``). Punctuation/OCR differences therefore
  lower similarity, which is acceptable for an advisory detector.

Empty-quote convention: ``jaccard(set(), set()) == 0.0``. The Jaccard index
is undefined (0/0) for two empty sets; returning 1.0 would treat two
missing quotes as identical reprints and cluster them. Returning 0.0 says
"no evidence of similarity". Independently of that convention,
:func:`find_reprint_pairs` / :func:`find_reprint_groups` skip rows whose
quote normalizes to empty, and rows with an empty/missing ``source_id``,
so empty quotes can never appear in a reported pair or group.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from src.quote_verifier import normalize_text

DEFAULT_THRESHOLD = 0.8
DEFAULT_SHINGLE_SIZE = 5


def _validate_shingle_size(size: int) -> None:
    if size < 1:
        raise ValueError(f"shingle size must be >= 1, got {size!r}")


def _validate_threshold(threshold: float) -> None:
    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold must be in [0, 1], got {threshold!r}")


def word_shingles(text: str, size: int = DEFAULT_SHINGLE_SIZE) -> set[tuple[str, ...]]:
    """Word shingles of ``text`` after quote-verifier normalization.

    Words are ``normalize_text(text).lower().split()`` (lowercasing is a
    similarity-only deviation from the case-sensitive quote verifier;
    punctuation is kept). Then:

    - no words -> empty set;
    - fewer words than ``size`` -> a single shingle holding the whole
      text, ``{tuple(words)}``, so short quotes can still match exactly;
    - otherwise every run of ``size`` consecutive words.

    ``size`` must be >= 1.
    """
    _validate_shingle_size(size)
    words = normalize_text(text).lower().split()
    if not words:
        return set()
    if len(words) < size:
        return {tuple(words)}
    return {
        tuple(words[start : start + size])
        for start in range(len(words) - size + 1)
    }


def jaccard(a: Iterable[Any], b: Iterable[Any]) -> float:
    """Jaccard index ``|a & b| / |a | b|`` of two sets (iterables accepted).

    Both empty -> 0.0 by documented convention (see module docstring):
    missing quotes are not evidence of a reprint. One empty and one
    non-empty -> 0.0. Result is in [0, 1].
    """
    set_a, set_b = set(a), set(b)
    union = set_a | set_b
    if not union:
        return 0.0
    return len(set_a & set_b) / len(union)


def similarity(text_a: str, text_b: str, shingle_size: int = DEFAULT_SHINGLE_SIZE) -> float:
    """Shingle-Jaccard similarity of two texts, in [0, 1].

    Case-insensitive (lowercased after ``normalize_text``), unlike the
    quote verifier's case-sensitive provenance match. Two empty texts
    give 0.0 by the ``jaccard`` convention documented above.
    """
    return jaccard(
        word_shingles(text_a, shingle_size),
        word_shingles(text_b, shingle_size),
    )


@dataclass(frozen=True)
class ReprintPair:
    """A pair of sources flagged as likely reprints of one another.

    ``source_a`` < ``source_b`` lexicographically in pairs returned by
    :func:`find_reprint_pairs` (canonical order, input order independent);
    ``similarity`` is in [0, 1] and >= the threshold used.
    """

    source_a: str
    source_b: str
    similarity: float


def _usable_entries(
    rows: Iterable[Mapping[str, Any]], shingle_size: int
) -> list[tuple[str, set[tuple[str, ...]]]]:
    """(source_id, shingles) per usable row, in input order.

    Skips rows with an empty/missing ``source_id`` and rows whose
    ``verbatim_quote`` is missing or normalizes to empty (no shingles).
    Missing keys are read as "" via ``Mapping.get``.
    """
    entries: list[tuple[str, set[tuple[str, ...]]]] = []
    for row in rows:
        source_id = str(row.get("source_id") or "").strip()
        if not source_id:
            continue
        shingles = word_shingles(row.get("verbatim_quote") or "", shingle_size)
        if not shingles:
            continue
        entries.append((source_id, shingles))
    return entries


def find_reprint_pairs(
    rows: Iterable[Mapping[str, Any]],
    threshold: float = DEFAULT_THRESHOLD,
    shingle_size: int = DEFAULT_SHINGLE_SIZE,
) -> list[ReprintPair]:
    """All row pairs whose quote similarity is >= ``threshold``.

    ``rows`` are mappings with ``source_id`` and ``verbatim_quote`` keys
    (as in ``sources.csv``, e.g. ``csv.DictReader`` rows); missing keys
    read as "". Rows with an empty/missing ``source_id`` or an empty
    (after normalization) quote are skipped entirely. ``source_id``
    values are expected unique per case; two rows sharing one id never
    pair with each other (a self-pair is meaningless).

    Candidate pairs come from the prefix filter (Mann et al., VLDB 2016,
    https://www.vldb.org/pvldb/vol9/p636-mann.pdf): tokens are ordered by
    document frequency (rarest first), and an inverted index over each
    row's prefix -- the first ``size - floor(threshold*size) + 2`` tokens
    (capped at ``size``; the extra token is a floating-point safety
    margin) -- yields every pair that can reach ``threshold``. A pair
    at/above threshold overlaps in at least ``threshold*size`` tokens,
    so fewer than that many tokens of either row lie outside the other
    row, and the prefixes must share a token. ``threshold=0.0`` opts out
    of filtering (see below). Shingles are computed once per row. Each
    pair's ids are stored in sorted order
    and the result is sorted by (-similarity, source_a, source_b), so
    output is deterministic regardless of input row order. If rows
    duplicate a ``source_id``, cross-pairs are deduplicated by
    ``(source_a, source_b)`` keeping the maximum similarity, so each
    id pair appears at most once. Note ``threshold=0.0`` includes every
    usable pair, even disjoint quotes at similarity 0.0 (the ``>=``
    rule); use a positive threshold for reprint detection.
    """
    _validate_threshold(threshold)
    _validate_shingle_size(shingle_size)
    entries = _usable_entries(rows, shingle_size)

    best: dict[tuple[str, str], float] = {}

    def consider(index: int, other: int) -> None:
        id_a, shingles_a = entries[index]
        id_b, shingles_b = entries[other]
        if id_a == id_b:
            return
        score = jaccard(shingles_a, shingles_b)
        if score >= threshold:
            first, second = (id_a, id_b) if id_a < id_b else (id_b, id_a)
            key = (first, second)
            if score > best.get(key, -1.0):
                best[key] = score

    if threshold == 0.0:
        # Every usable pair qualifies by definition, disjoint ones too.
        for index in range(len(entries)):
            for other in range(index + 1, len(entries)):
                consider(index, other)
    else:
        frequency: Counter[tuple[str, ...]] = Counter()
        for _source_id, shingles in entries:
            frequency.update(shingles)
        # Probe-then-index per row: candidates for a row are gathered from
        # the inverted lists of its prefix tokens, evaluated, and only then
        # is the row indexed -- so candidate storage stays per-row even
        # when every row shares a prefix token.
        index_by_token: dict[tuple[str, ...], list[int]] = {}
        for index, (_source_id, shingles) in enumerate(entries):
            ordered = sorted(shingles, key=lambda token: (frequency[token], token))
            prefix_len = min(
                len(shingles), len(shingles) - int(threshold * len(shingles)) + 2
            )
            prefix = ordered[:prefix_len]
            probing: set[int] = set()
            for token in prefix:
                probing.update(index_by_token.get(token, ()))
            for previous in probing:
                consider(previous, index)
            for token in prefix:
                index_by_token.setdefault(token, []).append(index)
    pairs = [
        ReprintPair(first, second, score) for (first, second), score in best.items()
    ]
    pairs.sort(key=lambda pair: (-pair.similarity, pair.source_a, pair.source_b))
    return pairs


def find_reprint_groups(
    rows: Iterable[Mapping[str, Any]],
    threshold: float = DEFAULT_THRESHOLD,
    shingle_size: int = DEFAULT_SHINGLE_SIZE,
) -> list[tuple[str, ...]]:
    """Connected components (union-find) of :func:`find_reprint_pairs`.

    Transitivity applies: if A~B and B~C are flagged, A, B and C form one
    group even if A~C itself is below threshold. Only groups of size >= 2
    are returned; each group is a sorted tuple of source_ids and groups
    are sorted by their first id. Deterministic, input-order independent.
    """
    pairs = find_reprint_pairs(rows, threshold=threshold, shingle_size=shingle_size)

    parent: dict[str, str] = {}

    def find(node: str) -> str:
        root = node
        while parent[root] != root:
            root = parent[root]
        while parent[node] != root:  # path compression
            parent[node], node = root, parent[node]
        return root

    for pair in pairs:
        for node in (pair.source_a, pair.source_b):
            parent.setdefault(node, node)
        root_a, root_b = find(pair.source_a), find(pair.source_b)
        if root_a != root_b:
            parent[root_b] = root_a

    members: dict[str, set[str]] = {}
    for node in parent:
        members.setdefault(find(node), set()).add(node)

    groups = [
        tuple(sorted(member_set))
        for member_set in members.values()
        if len(member_set) >= 2
    ]
    groups.sort(key=lambda group: group[0])
    return groups
