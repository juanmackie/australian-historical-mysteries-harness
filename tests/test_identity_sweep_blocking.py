"""Tests for the trigram candidate filter: it must not lose a scored pair.

Candidate generation is an optimisation, never a decision. These tests
build the answer independently -- every cross-source pair of rows,
scored pair by pair with no blocking at all -- and require the filtered
path to return exactly that set. A missed candidate would otherwise look
exactly like a rejected match in the output.
"""

import importlib.util
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.identity_sweep import (  # noqa: E402
    DEFAULT_NAME_THRESHOLD,
    ERA_RULEOUT_YEARS,
    _name_tokens,
    _name_trigrams,
    _parse_year,
    _Row,
    _name_token_list,
    _parse_tonnage,
    _token_similarity,
    _type_class,
    find_identity_pairs,
    _is_contradicted_identity,
    token_alignment_similarity,
)


def _load_corpus():
    path = ROOT / "benchmark" / "linkage" / "corpus.py"
    spec = importlib.util.spec_from_file_location("linkage_corpus_oracle", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pair_keys(pairs):
    return {
        (pair.source_a, pair.entry_a, pair.source_b, pair.entry_b)
        for pair in pairs
    }


def _oracle_keys(rows, threshold=DEFAULT_NAME_THRESHOLD):
    """Every cross-source pair the name rule accepts, scored with no blocking.

    Mirrors the documented gate (token-set Jaccard, or the token alignment
    fallback, then the era rule-out) pair by pair. Slow by construction:
    it is the answer, not the implementation.
    """
    keys = set()
    for index, row_a in enumerate(rows):
        source_a = str(row_a.get("source") or "").strip()
        tokens_a = _name_tokens(row_a.get("vessel_name"))
        year_a = _parse_year(row_a.get("year"))
        if not source_a or not tokens_a:
            continue
        for row_b in rows[index + 1 :]:
            source_b = str(row_b.get("source") or "").strip()
            tokens_b = _name_tokens(row_b.get("vessel_name"))
            year_b = _parse_year(row_b.get("year"))
            if not source_b or not tokens_b or source_a == source_b:
                continue
            if (
                year_a is not None
                and year_b is not None
                and abs(year_a - year_b) > ERA_RULEOUT_YEARS
            ):
                continue
            trigrams_a = _name_trigrams(row_a.get("vessel_name"))
            trigrams_b = _name_trigrams(row_b.get("vessel_name"))
            aligned = token_alignment_similarity(
                _name_token_list(row_a.get("vessel_name")),
                _name_token_list(row_b.get("vessel_name")),
                threshold,
            )
            joined_a = "".join(_name_token_list(row_a.get("vessel_name")))
            joined_b = "".join(_name_token_list(row_b.get("vessel_name")))
            name_ok = (
                _token_similarity(tokens_a, tokens_b) >= threshold
                or (aligned is not None and bool(trigrams_a & trigrams_b))
                or (
                    joined_a == joined_b
                    and len(joined_a) >= 3
                    and bool(trigrams_a & trigrams_b)
                )
            )
            if not name_ok:
                continue
            if _is_contradicted_identity(
                _Row(
                    source=source_a,
                    entry_id=str(row_a.get("entry_id") or ""),
                    tokens=tokens_a,
                    name_tokens=_name_token_list(row_a.get("vessel_name")),
                    trigrams=_name_trigrams(row_a.get("vessel_name")),
                    vessel_type="",
                    type_class=_type_class(row_a.get("vessel_type")),
                    year=year_a,
                    tonnage=_parse_tonnage(row_a.get("tonnage")),
                ),
                _Row(
                    source=source_b,
                    entry_id=str(row_b.get("entry_id") or ""),
                    tokens=tokens_b,
                    name_tokens=_name_token_list(row_b.get("vessel_name")),
                    trigrams=_name_trigrams(row_b.get("vessel_name")),
                    vessel_type="",
                    type_class=_type_class(row_b.get("vessel_type")),
                    year=year_b,
                    tonnage=_parse_tonnage(row_b.get("tonnage")),
                ),
            ):
                continue
            entry_a = str(row_a.get("entry_id") or "").strip()
            entry_b = str(row_b.get("entry_id") or "").strip()
            first, second = sorted([(source_a, entry_a), (source_b, entry_b)])
            keys.add((first[0], first[1], second[0], second[1]))
    return keys


def _random_rows(rng, count):
    letters = "abcdeilmnorstw "
    rows = []
    for index in range(count):
        length = rng.randint(1, 12)
        name = "".join(rng.choice(letters) for _ in range(length)).strip()
        if not name:
            name = "an"
        rows.append(
            {
                "source": "A" if index % 2 else "B",
                "entry_id": f"E{index}",
                "vessel_name": name,
                "vessel_type": "steamer",
                "year": 1900,
                "tonnage": 500,
            }
        )
    return rows


class NameTrigramTests(unittest.TestCase):
    def test_one_letter_name_still_has_trigrams(self):
        self.assertEqual(_name_trigrams("A"), frozenset({" a "}))

    def test_padding_marks_word_boundaries(self):
        self.assertIn("h b", _name_trigrams("North Beacon"))

    def test_empty_name_has_no_trigrams(self):
        self.assertEqual(_name_trigrams(""), frozenset())


class BlockingCompletenessTests(unittest.TestCase):
    def test_corpus_pairs_match_the_unblocked_oracle(self):
        corpus = _load_corpus()
        rows = corpus.rows()
        self.assertEqual(
            _pair_keys(find_identity_pairs(rows)), _oracle_keys(rows)
        )

    def test_random_rows_match_the_unblocked_oracle(self):
        rng = random.Random(20261213)
        for _ in range(20):
            rows = _random_rows(rng, 30)
            self.assertEqual(
                _pair_keys(find_identity_pairs(rows)), _oracle_keys(rows)
            )

    def test_single_word_typo_variant_is_reached(self):
        pairs = find_identity_pairs(
            [
                {
                    "source": "A",
                    "entry_id": "1",
                    "vessel_name": "Mallambool",
                    "vessel_type": "steamer",
                    "year": 1900,
                    "tonnage": 800,
                },
                {
                    "source": "B",
                    "entry_id": "2",
                    "vessel_name": "Mallanbool",
                    "vessel_type": "steamer",
                    "year": 1900,
                    "tonnage": 800,
                },
            ]
        )
        self.assertEqual(len(pairs), 1)

    def test_two_letter_tokens_are_not_variants(self):
        # "an" and "a" reach Jaro-Winkler 0.85 on one shared letter; that is
        # a shorter string, not a misspelling, so the length rule rejects it.
        pairs = find_identity_pairs(
            [{"source": "A", "entry_id": "1", "vessel_name": "an"},
             {"source": "B", "entry_id": "2", "vessel_name": "a"}]
        )
        self.assertEqual(pairs, [])

    def test_a_variant_must_share_a_trigram(self):
        # "iec" and "icew" align at 0.825 with no character trigram in
        # common: character evidence is what makes a variant believable, and
        # it is also the block's precondition.
        pairs = find_identity_pairs(
            [{"source": "A", "entry_id": "1", "vessel_name": "iec"},
             {"source": "B", "entry_id": "2", "vessel_name": "icew"}]
        )
        self.assertEqual(pairs, [])

    def test_dissimilar_single_words_stay_apart(self):
        pairs = find_identity_pairs(
            [
                {"source": "A", "entry_id": "1", "vessel_name": "Mallambool"},
                {"source": "B", "entry_id": "2", "vessel_name": "Tandarra"},
            ]
        )
        self.assertEqual(pairs, [])


if __name__ == "__main__":
    unittest.main()
