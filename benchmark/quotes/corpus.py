"""Synthetic quote-verification corpus and its answer key.

**SYNTHETIC.** Every excerpt and quote below is invented. The corpus exists
so quote provenance (``src.quote_verifier``) can be measured instead of
assumed, and so the safe envelope of the matcher is written down.

Two verdict classes:

- ``accept``: the quote is the same words as the excerpt, differing only in
  typography that OCR and typesetting produce (whitespace, quotation marks,
  dashes, ellipses, ligatures, soft hyphens, zero-width characters, word
  hyphenation across a line break).
- ``reject``: the quote changes a letter, a digit, a negation, a word, or is
  from another text. Accepting any of these would let a fabricated or
  mis-typed quote pass as provenance.

The policy boundary is the point of the corpus: typography is tolerable,
lexis is not. A matcher that gets fuzzier than that scores better here only
by accepting evidence it must refuse.
"""

from __future__ import annotations

from typing import Any

# Each case: id, verdict, class, note, excerpt, quote.
CASES: tuple[dict[str, Any], ...] = (
    # --- typography the matcher must tolerate -------------------------
    {
        "case_id": "Q01",
        "verdict": "accept",
        "class": "exact",
        "note": "identical text",
        "excerpt": "The barque was last seen off Cape Fictitious in a rising gale.",
        "quote": "The barque was last seen off Cape Fictitious in a rising gale.",
    },
    {
        "case_id": "Q02",
        "verdict": "accept",
        "class": "whitespace",
        "note": "line breaks and runs of spaces",
        "excerpt": "The barque was last seen\noff Cape Fictitious   in a rising gale.",
        "quote": "The barque was last seen off Cape Fictitious in a rising gale.",
    },
    {
        "case_id": "Q03",
        "verdict": "accept",
        "class": "quote-marks",
        "note": "typographic quotation marks in the excerpt",
        "excerpt": "The master called her \u201cthe finest ketch on the coast\u201d.",
        "quote": "The master called her \"the finest ketch on the coast\".",
    },
    {
        "case_id": "Q04",
        "verdict": "accept",
        "class": "apostrophe",
        "note": "typographic apostrophe in the excerpt",
        "excerpt": "They reached the wreck\u2019s stern at low water.",
        "quote": "They reached the wreck's stern at low water.",
    },
    {
        "case_id": "Q05",
        "verdict": "accept",
        "class": "dash",
        "note": "en dash in a date range",
        "excerpt": "She traded the coast run 1841\u20131850 without a loss.",
        "quote": "She traded the coast run 1841-1850 without a loss.",
    },
    {
        "case_id": "Q06",
        "verdict": "accept",
        "class": "ellipsis",
        "note": "single ellipsis character",
        "excerpt": "No wreckage was found\u2026 only an oil slick.",
        "quote": "No wreckage was found... only an oil slick.",
    },
    {
        "case_id": "Q07",
        "verdict": "accept",
        "class": "hyphenation",
        "note": "word hyphenated across a line break in the excerpt",
        "excerpt": "The newspaper reported the loss the following morn-\ning.",
        "quote": "The newspaper reported the loss the following morning.",
    },
    {
        "case_id": "Q08",
        "verdict": "accept",
        "class": "hyphenation",
        "note": "compound hyphenated in the excerpt, joined in the quote",
        "excerpt": "A strong south-\neasterly gale drove her onto the bank.",
        "quote": "A strong south-easterly gale drove her onto the bank.",
    },
    {
        "case_id": "Q09",
        "verdict": "accept",
        "class": "soft-hyphen",
        "note": "soft hyphen inside a word",
        "excerpt": "The ves\u00adsel was never recovered.",
        "quote": "The vessel was never recovered.",
    },
    {
        "case_id": "Q10",
        "verdict": "accept",
        "class": "zero-width",
        "note": "zero-width space inside a word",
        "excerpt": "Her cargo was wool\u200b and tallow.",
        "quote": "Her cargo was wool and tallow.",
    },
    {
        "case_id": "Q11",
        "verdict": "accept",
        "class": "ligature",
        "note": "ff ligature in the excerpt",
        "excerpt": "The a\uFB00idavit names the owner.",
        "quote": "The affidavit names the owner.",
    },
    {
        "case_id": "Q12",
        "verdict": "accept",
        "class": "long-s",
        "note": "long s from early typesetting",
        "excerpt": "The ve\u017Fsel was condemned as unseaworthy.",
        "quote": "The vessel was condemned as unseaworthy.",
    },
    {
        "case_id": "Q13",
        "verdict": "accept",
        "class": "nbsp",
        "note": "non-breaking spaces",
        "excerpt": "Lost\u00a0off\u00a0Cape\u00a0Fictitious.",
        "quote": "Lost off Cape Fictitious.",
    },
    {
        "case_id": "Q14",
        "verdict": "accept",
        "class": "whitespace",
        "note": "carriage returns and tabs",
        "excerpt": "The\tbarque\r\nsank\rbeyond the reef.",
        "quote": "The barque sank beyond the reef.",
    },
    # --- lexis and structure the matcher must refuse ------------------
    {
        "case_id": "Q25",
        "verdict": "accept",
        "class": "dash",
        "note": "non-breaking hyphen and a line-break hyphen in one range",
        "excerpt": "She ran the coast 1841\u20111850 and again in 1852\u2013\n1860.",
        "quote": "She ran the coast 1841-1850 and again in 1852-1860.",
    },
    {
        "case_id": "Q26",
        "verdict": "accept",
        "class": "quote-marks",
        "note": "nested typographic quote inside a quotation",
        "excerpt": "The report said \u201cthe master cried \u2018all hands\u2019 as she struck\u201d.",
        "quote": "The report said \"the master cried 'all hands' as she struck\".",
    },
    # --- lexis and structure the matcher must refuse ------------------
    {
        "case_id": "Q15",
        "verdict": "reject",
        "class": "digit",
        "note": "one digit changed",
        "excerpt": "She was lost on 8 July 1904 with thirty-two hands.",
        "quote": "She was lost on 9 July 1904 with thirty-two hands.",
    },
    {
        "case_id": "Q16",
        "verdict": "reject",
        "class": "negation",
        "note": "a negation removed",
        "excerpt": "The vessel was not sighted again after dusk.",
        "quote": "The vessel was sighted again after dusk.",
    },
    {
        "case_id": "Q17",
        "verdict": "reject",
        "class": "name",
        "note": "a different vessel name",
        "excerpt": "The Nemesis was last seen off Wollongong.",
        "quote": "The Kormoran was last seen off Wollongong.",
    },
    {
        "case_id": "Q18",
        "verdict": "reject",
        "class": "letter",
        "note": "one letter changed",
        "excerpt": "The barque was leaking badly at the time.",
        "quote": "The barque was leaking badly at the tide.",
    },
    {
        "case_id": "Q19",
        "verdict": "reject",
        "class": "word",
        "note": "a word removed",
        "excerpt": "No wreckage or oil slick was found by the searchers.",
        "quote": "No wreckage was found by the searchers.",
    },
    {
        "case_id": "Q20",
        "verdict": "reject",
        "class": "other-text",
        "note": "a quote from a different page",
        "excerpt": "The tide ran strongly against the rescue boats.",
        "quote": "The court found the master had acted prudently.",
    },
    {
        "case_id": "Q21",
        "verdict": "reject",
        "class": "empty",
        "note": "an empty quote proves nothing",
        "excerpt": "The tide ran strongly against the rescue boats.",
        "quote": "   ",
    },
    {
        "case_id": "Q22",
        "verdict": "reject",
        "class": "hyphen-presence",
        "note": "hyphen added where the source has no line break",
        "excerpt": "The owners co-operated with the inquiry.",
        "quote": "The owners co-operated with the in-quiry.",
    },
    {
        "case_id": "Q23",
        "verdict": "reject",
        "class": "apostrophe-letter",
        "note": "apostrophe dropped from a possessive, changing the word",
        "excerpt": "They recovered the wreck's bell in 1972.",
        "quote": "They recovered the wrecks bell in 1972.",
    },
    {
        "case_id": "Q27",
        "verdict": "reject",
        "class": "digit-letter",
        "note": "OCR confusion between the digit one and the letter l",
        "excerpt": "Her register number was 1142 and her tonnage 900.",
        "quote": "Her register number was ll42 and her tonnage 900.",
    },
    {
        "case_id": "Q28",
        "verdict": "reject",
        "class": "punctuation-structure",
        "note": "an em dash replaced by a full stop, splitting a clause",
        "excerpt": "The master\u2014a careful man\u2014refused to sail that night.",
        "quote": "The master. A careful man refused to sail that night.",
    },
    {
        "case_id": "Q24",
        "verdict": "reject",
        "class": "truncation",
        "note": "quote stops mid-word",
        "excerpt": "The survivors were rescued after thirty-six hours.",
        "quote": "The survivors were rescued after",
    },
)


def excerpt_text(case: dict[str, Any]) -> str:
    """The excerpt as it would sit in an evidence file."""
    return str(case["excerpt"])


def quote_text(case: dict[str, Any]) -> str:
    """The quote as it would sit in ``sources.csv``."""
    return str(case["quote"])


def accept_cases() -> frozenset[str]:
    return frozenset(c["case_id"] for c in CASES if c["verdict"] == "accept")


def reject_cases() -> frozenset[str]:
    return frozenset(c["case_id"] for c in CASES if c["verdict"] == "reject")
