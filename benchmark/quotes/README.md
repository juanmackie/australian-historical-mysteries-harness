# Quote verification benchmark

A fixed, synthetic measurement of quote provenance (`src.quote_verifier`). It
exists because every real source row depends on this check, and because the
matcher's tolerance was a guess: it either rejected real OCR text or accepted
text it should refuse.

**SYNTHETIC.** Every excerpt and quote in `corpus.py` is invented.

## What it measures

```sh
python benchmark/quotes/score.py
python benchmark/quotes/score.py --json
```

One metric line:

```text
METRIC quote_f1=<value>
```

`quote_f1` is the harmonic mean of precision and recall over 28 invented
cases, where the positive class is "accepted". Two rejection classes are
dangerous and are counted separately in `--json`:

- a `reject` case accepted is a **false accept** — a quote that changes a
  digit, a negation, a name or a letter passing as provenance;
- an `accept` case rejected is a **false reject** — a real quote from OCR
  text refused, which blocks evidence for no reason.

## The policy the corpus encodes

Tolerated, because it is typography (a glyph choice cannot turn one word or
number into another): whitespace and line breaks, curly quotes and
apostrophes, en/em dashes, the minus sign, ellipses, non-breaking and
non-breaking-hyphen characters, soft hyphens, zero-width characters, NFKC
compatibility forms, the long s, and a word hyphenated across a line break.

Refused, because it is lexis: a changed digit, letter, negation, name or
word; a quote from another text; an empty quote; a hyphen the source never
had; and a fragment that stops on a function word without terminal
punctuation while the source continues.

## Limits, stated

- **OCR letter substitution is out of scope by policy.** A quote that reads
  `wreek` for `wreck` is refused. Accepting letter-level fuzziness would also
  accept `1905` for `1904`, which is exactly the failure the verifier exists
  to catch. The cost is real: heavily OCR'd text needs a hand-corrected
  excerpt, not a looser matcher.
- **The hyphenation tier is loose inside a document that has a hyphenated
  line break.** In such a document, `co-operate` and `cooperate` compare
  equal. The alternative — matching hyphenation only in the exact spot — is
  not decidable without layout data.
- **It measures one rule, not the whole provenance chain.** Hash, excerpt
  presence and UTF-8 validity are covered by `tests/test_quote_verifier.py`;
  this corpus covers the text comparison only.

## Rules for using it

Do not edit the corpus or this scorer to raise a score. If a case is wrong,
fix it as a separate stated change and re-record the baseline. `methodology/
gate.py` fails below `quote_f1` 0.95, so a matcher change cannot quietly
regress the ruler.
