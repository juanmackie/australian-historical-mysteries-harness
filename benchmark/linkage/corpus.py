"""Synthetic cross-register linkage corpus and its answer key.

**SYNTHETIC - NOT A REAL RECORD.** Every vessel, port, year and tonnage
below is invented. No real register row is reproduced and no statement
here is evidence about any real vessel.

Purpose: give ``benchmark/linkage/score.py`` a fixed answer key for
cross-register identity resolution (:func:`src.identity_sweep.
find_identity_pairs`), so a matcher change can be measured instead of
judged by a threshold nobody calibrated.

Shape of the corpus
-------------------
Two registers of the same 47 cases, ``AUCHD`` (rows ``A01``..``A47``)
and ``STATE`` (rows ``B01``..``B47``). A case carries one row per
register; ``pair`` says whether the two rows describe one vessel.

The noise families are the ones registers actually show (see
``benchmark/linkage/README.md`` for the sourcing of each family):

``exact``             both registers agree on the name.
``prefix``            one register keeps a ``SS``/``H.M.A.S.`` style prefix.
``order``             the same words in a different order.
``typo-multi``        a spelling error in one word of a multi-word name.
``typo-single``       a spelling error in a one-word name.
``diacritic``         a letter the other register writes without its accent
                      or transliteration.
``lure-era``          one name, two vessels far apart in date.
``lure-token``        two vessels sharing one common word.
``lure-qualifier``    one name plus a distinguishing extra word.
``lure-unrelated``    no name overlap.
``lure-compound``     one name, but several independent fields disagree.
``numeral``           one register writes a number as digits, the other as
                      words or roman numerals.
``split``             one register writes a compound name as two words.
``translation``       the same vessel under its name in another language: no
                      string measure can find this, so it is a stated
                      ceiling of the corpus, not a target.

Truth is fixed by construction, not by any algorithm's output: it is the
``pair`` flag written with each case. No rule in this module reads
:mod:`src.identity_sweep`.
"""

from __future__ import annotations

from typing import Any

# Each case: case_id, family, note, a, b, pair.
# Rows use the documented input schema of find_identity_pairs
# (source, entry_id, vessel_name, vessel_type, year, tonnage) plus
# nothing else, so a matcher cannot rely on a private extra field.
CASES: tuple[dict[str, Any], ...] = (
    # --- exact ---------------------------------------------------------
    {
        "case_id": "C01",
        "family": "exact",
        "note": "identical name, same vessel",
        "a": ("Amber Tern", "steamer", 1903, 880),
        "b": ("Amber Tern", "steamer", 1903, 880),
        "pair": True,
    },
    {
        "case_id": "C02",
        "family": "exact",
        "note": "identical name, same vessel",
        "a": ("Granite Wake", "barque", 1879, 402),
        "b": ("Granite Wake", "barque", 1879, 402),
        "pair": True,
    },
    {
        "case_id": "C03",
        "family": "exact",
        "note": "identical name, same vessel",
        "a": ("Verity Dale", "schooner", 1868, 121),
        "b": ("Verity Dale", "schooner", 1868, 121),
        "pair": True,
    },
    {
        "case_id": "C04",
        "family": "exact",
        "note": "identical name, same vessel",
        "a": ("Osprey Bank", "steamer", 1912, 1540),
        "b": ("Osprey Bank", "steamer", 1912, 1540),
        "pair": True,
    },
    {
        "case_id": "C05",
        "family": "exact",
        "note": "identical name, same vessel",
        "a": ("Hollow Point", "ketch", 1895, 64),
        "b": ("Hollow Point", "ketch", 1895, 64),
        "pair": True,
    },
    # --- prefix --------------------------------------------------------
    {
        "case_id": "C06",
        "family": "prefix",
        "note": "one register writes the SS prefix",
        "a": ("SS Marlin Crest", "steamer", 1901, 1200),
        "b": ("Marlin Crest", "steamer", 1901, 1200),
        "pair": True,
    },
    {
        "case_id": "C07",
        "family": "prefix",
        "note": "dotted prefix in one register",
        "a": ("H.M.A.S. Saltpan", "steamer", 1918, 700),
        "b": ("Saltpan", "steamer", 1918, 700),
        "pair": True,
    },
    {
        "case_id": "C08",
        "family": "prefix",
        "note": "hospital-ship prefix in one register",
        "a": ("A.H.S. Copper Beech", "steamer", 1910, 2100),
        "b": ("Copper Beech", "steamer", 1910, 2100),
        "pair": True,
    },
    {
        "case_id": "C09",
        "family": "prefix",
        "note": "motor-vessel prefix, apostrophe kept in both",
        "a": ("MV Wren's Reef", "steamer", 1925, 220),
        "b": ("Wren's Reef", "steamer", 1925, 220),
        "pair": True,
    },
    # --- order ---------------------------------------------------------
    {
        "case_id": "C10",
        "family": "order",
        "note": "same words, reversed order",
        "a": ("North Beacon", "steamer", 1888, 640),
        "b": ("Beacon North", "steamer", 1888, 640),
        "pair": True,
    },
    {
        "case_id": "C11",
        "family": "order",
        "note": "same words, reversed order",
        "a": ("Silent Harbour", "barque", 1875, 350),
        "b": ("Harbour Silent", "barque", 1875, 350),
        "pair": True,
    },
    # --- typo-multi ----------------------------------------------------
    {
        "case_id": "C12",
        "family": "typo-multi",
        "note": "one letter dropped",
        "a": ("Ironbark Reach", "steamer", 1899, 950),
        "b": ("Ironbrak Reach", "steamer", 1899, 950),
        "pair": True,
    },
    {
        "case_id": "C13",
        "family": "typo-multi",
        "note": "two letters transposed",
        "a": ("Tallow Creek", "schooner", 1872, 98),
        "b": ("Tallwo Creek", "schooner", 1872, 98),
        "pair": True,
    },
    {
        "case_id": "C14",
        "family": "typo-multi",
        "note": "one letter doubled",
        "a": ("Silica Bay", "barque", 1881, 310),
        "b": ("Sillica Bay", "barque", 1881, 310),
        "pair": True,
    },
    {
        "case_id": "C15",
        "family": "typo-multi",
        "note": "one letter doubled",
        "a": ("Cormorant Spit", "ketch", 1892, 55),
        "b": ("Cormorrant Spit", "ketch", 1892, 55),
        "pair": True,
    },
    {
        "case_id": "C16",
        "family": "typo-multi",
        "note": "vowel substitution homophone",
        "a": ("Blue Wren", "steamer", 1885, 480),
        "b": ("Blew Wren", "steamer", 1885, 480),
        "pair": True,
    },
    {
        "case_id": "C17",
        "family": "typo-multi",
        "note": "two letters transposed",
        "a": ("Paper Nautilus", "barque", 1866, 240),
        "b": ("Papre Nautilus", "barque", 1866, 240),
        "pair": True,
    },
    {
        "case_id": "C18",
        "family": "typo-multi",
        "note": "one letter doubled twice",
        "a": ("Kelp Forest", "steamer", 1908, 660),
        "b": ("Kelp Forresst", "steamer", 1908, 660),
        "pair": True,
    },
    # --- typo-single ---------------------------------------------------
    {
        "case_id": "C19",
        "family": "typo-single",
        "note": "one-word name, one letter dropped",
        "a": ("Mallambool", "steamer", 1900, 800),
        "b": ("Mallanbool", "steamer", 1900, 800),
        "pair": True,
    },
    {
        "case_id": "C20",
        "family": "typo-single",
        "note": "one-word name, two letters transposed",
        "a": ("Tandarra", "schooner", 1877, 140),
        "b": ("Tandarar", "schooner", 1877, 140),
        "pair": True,
    },
    {
        "case_id": "C21",
        "family": "typo-single",
        "note": "one-word name, one letter dropped",
        "a": ("Wyrallah", "ketch", 1890, 45),
        "b": ("Wyralah", "ketch", 1890, 45),
        "pair": True,
    },
    {
        "case_id": "C22",
        "family": "typo-single",
        "note": "one-word name, one letter dropped",
        "a": ("Cudgegong", "steamer", 1906, 1020),
        "b": ("Cudgegon", "steamer", 1906, 1020),
        "pair": True,
    },
    {
        "case_id": "C23",
        "family": "typo-single",
        "note": "one-word name, two letters transposed",
        "a": ("Mirrimbul", "barque", 1883, 275),
        "b": ("Mirrumbul", "barque", 1883, 275),
        "pair": True,
    },
    # --- diacritic -----------------------------------------------------
    {
        "case_id": "C24",
        "family": "diacritic",
        "note": "ae ligature written as its two ASCII letters",
        "a": ("M\u00e6ander", "steamer", 1904, 900),
        "b": ("Maeander", "steamer", 1904, 900),
        "pair": True,
    },
    {
        "case_id": "C25",
        "family": "diacritic",
        "note": "o-slash transliterated",
        "a": ("K\u00f8benhavn", "barque", 1870, 300),
        "b": ("Kobenhavn", "barque", 1870, 300),
        "pair": True,
    },
    {
        "case_id": "C26",
        "family": "diacritic",
        "note": "sharp s written as ss",
        "a": ("Adler Stra\u00dfe", "steamer", 1911, 1400),
        "b": ("Adler Strasse", "steamer", 1911, 1400),
        "pair": True,
    },
    {
        "case_id": "C27",
        "family": "diacritic",
        "note": "acute accent dropped",
        "a": ("D\u00fan Aengus", "barque", 1869, 260),
        "b": ("Dun Aengus", "barque", 1869, 260),
        "pair": True,
    },
    {
        "case_id": "C28",
        "family": "diacritic",
        "note": "umlaut dropped",
        "a": ("\u00d6rnen", "schooner", 1887, 110),
        "b": ("Ornen", "schooner", 1887, 110),
        "pair": True,
    },
    # --- lure-era ------------------------------------------------------
    {
        "case_id": "C29",
        "family": "lure-era",
        "note": "one name, 62 years apart: two vessels",
        "a": ("Copper Kettle", "steamer", 1840, 200),
        "b": ("Copper Kettle", "steamer", 1902, 900),
        "pair": False,
    },
    {
        "case_id": "C30",
        "family": "lure-era",
        "note": "one name, 44 years apart: two vessels",
        "a": ("Wattle Grove", "barque", 1855, 300),
        "b": ("Wattle Grove", "steamer", 1899, 820),
        "pair": False,
    },
    {
        "case_id": "C31",
        "family": "lure-era",
        "note": "one name, 68 years apart: two vessels",
        "a": ("Sea Pink", "schooner", 1862, 90),
        "b": ("Sea Pink", "steamer", 1930, 1200),
        "pair": False,
    },
    # --- lure-token ----------------------------------------------------
    {
        "case_id": "C32",
        "family": "lure-token",
        "note": "two vessels share the word Amber",
        "a": ("Amber Gull", "steamer", 1901, 700),
        "b": ("Amber Petrel", "steamer", 1907, 720),
        "pair": False,
    },
    {
        "case_id": "C33",
        "family": "lure-token",
        "note": "two vessels share the word Silent",
        "a": ("Silent Reef", "barque", 1890, 260),
        "b": ("Silent Range", "barque", 1893, 265),
        "pair": False,
    },
    {
        "case_id": "C34",
        "family": "lure-token",
        "note": "two vessels share the word Granite",
        "a": ("Granite Spit", "steamer", 1874, 480),
        "b": ("Granite Strath", "steamer", 1876, 470),
        "pair": False,
    },
    # --- lure-qualifier ------------------------------------------------
    {
        "case_id": "C35",
        "family": "lure-qualifier",
        "note": "extra distinguishing word: a different vessel",
        "a": ("Hollow Bank", "steamer", 1897, 620),
        "b": ("Hollow Bank East", "steamer", 1897, 620),
        "pair": False,
    },
    # --- lure-unrelated ------------------------------------------------
    {
        "case_id": "C36",
        "family": "lure-unrelated",
        "note": "no name overlap",
        "a": ("Yarrow Vale", "barque", 1884, 190),
        "b": ("Tamarind Sky", "barque", 1884, 190),
        "pair": False,
    },
    {
        "case_id": "C37",
        "family": "lure-unrelated",
        "note": "no name overlap",
        "a": ("Quartz Gully", "steamer", 1891, 530),
        "b": ("Mount Venom", "steamer", 1891, 530),
        "pair": False,
    },
    # --- lure-compound -------------------------------------------------
    {
        "case_id": "C38",
        "family": "lure-compound",
        "note": "one name, one year missing, type and tonnage disagree 15x",
        "a": ("Redwater", "steamer", None, 60),
        "b": ("Redwater", "barque", 1901, 900),
        "pair": False,
    },
    {
        "case_id": "C39",
        "family": "lure-compound",
        "note": "one name, type disagrees and tonnage disagrees 3.1x",
        "a": ("Flint Shoal", "steamer", 1900, 1000),
        "b": ("Flint Shoal", "barque", 1909, 320),
        "pair": False,
    },
    {
        "case_id": "C40",
        "family": "lure-compound",
        "note": "misspelt name, type disagrees and tonnage disagrees 3.5x",
        "a": ("Barrow Fen", "steamer", 1895, 900),
        "b": ("Barow Fen", "barque", 1904, 260),
        "pair": False,
    },
    # --- numeral -------------------------------------------------------
    {
        "case_id": "C41",
        "family": "numeral",
        "note": "digits in one register, words in the other",
        "a": ("Alert 47", "steamer", 1902, 780),
        "b": ("Alert Forty Seven", "steamer", 1902, 780),
        "pair": True,
    },
    {
        "case_id": "C42",
        "family": "numeral",
        "note": "roman numeral in one register, word in the other",
        "a": ("Queenscliff IX", "ketch", 1889, 58),
        "b": ("Queenscliff Nine", "ketch", 1889, 58),
        "pair": True,
    },
    {
        "case_id": "C43",
        "family": "numeral",
        "note": "digits in one register, word in the other",
        "a": ("Swan 12", "barque", 1875, 210),
        "b": ("Swan Twelve", "barque", 1875, 210),
        "pair": True,
    },
    # --- split ---------------------------------------------------------
    {
        "case_id": "C44",
        "family": "split",
        "note": "one word in one register, two in the other",
        "a": ("Goldfields", "steamer", 1897, 1100),
        "b": ("Gold Fields", "steamer", 1897, 1100),
        "pair": True,
    },
    {
        "case_id": "C45",
        "family": "split",
        "note": "one word in one register, two in the other",
        "a": ("Saltwater", "schooner", 1871, 96),
        "b": ("Salt Water", "schooner", 1871, 96),
        "pair": True,
    },
    # --- translation ---------------------------------------------------
    {
        "case_id": "C46",
        "family": "translation",
        "note": "German name in the state register, English name in AUCHD",
        "a": ("Silver Falcon", "barque", 1893, 340),
        "b": ("Silberfalke", "barque", 1893, 340),
        "pair": True,
    },
    {
        "case_id": "C47",
        "family": "translation",
        "note": "German name in the state register, English name in AUCHD",
        "a": ("Queensland Star", "steamer", 1901, 920),
        "b": ("Stern von Queensland", "steamer", 1901, 920),
        "pair": True,
    },
)

SOURCE_A = "AUCHD"
SOURCE_B = "STATE"


def _row(source: str, entry_id: str, fields: tuple) -> dict[str, Any]:
    name, vessel_type, year, tonnage = fields
    return {
        "source": source,
        "entry_id": entry_id,
        "vessel_name": name,
        "vessel_type": vessel_type,
        "year": year,
        "tonnage": tonnage,
    }


def rows() -> list[dict[str, Any]]:
    """Every row of both registers, in case order (A then B per case)."""
    out: list[dict[str, Any]] = []
    for case in CASES:
        number = case["case_id"][1:]
        out.append(_row(SOURCE_A, f"A{number}", case["a"]))
        out.append(_row(SOURCE_B, f"B{number}", case["b"]))
    return out


def truth() -> frozenset[tuple[str, str]]:
    """The ``(AUCHD entry, STATE entry)`` pairs that describe one vessel."""
    return frozenset(
        (f"A{case['case_id'][1:]}", f"B{case['case_id'][1:]}")
        for case in CASES
        if case["pair"]
    )


def negative_pairs() -> frozenset[tuple[str, str]]:
    """The pairs that must stay unpaired, for reporting a false match by name."""
    return frozenset(
        (f"A{case['case_id'][1:]}", f"B{case['case_id'][1:]}")
        for case in CASES
        if not case["pair"]
    )


def family_of_a(entry_id: str) -> str | None:
    """Noise family of one AUCHD row, used only for the per-family report."""
    for case in CASES:
        if f"A{case['case_id'][1:]}" == entry_id:
            return case["family"]
    return None
