# Linkage benchmark

A fixed, synthetic measurement of cross-register identity resolution. It
exists because the sweep's thresholds were documented as "uncalibrated
v1 defaults, not measured values", and because a matcher cannot be
improved without a number.

**SYNTHETIC.** Every vessel, port, year and tonnage in
`corpus.py` is invented. No real register row is reproduced, and nothing
here is evidence about a real vessel.

## What it measures

`score.py` runs `src.identity_sweep.find_identity_pairs` at its default
thresholds over two invented registers of the same 47 cases and compares
the returned pairs with the answer key written into each case:

```sh
.venv/bin/python benchmark/linkage/score.py
.venv/bin/python benchmark/linkage/score.py --json
```

It prints exactly one metric line:

```text
METRIC linkage_f1=<value>
```

`linkage_f1` is the harmonic mean of

- precision = correct returned pairs / all returned pairs;
- recall = correct returned pairs / 35 true pairs.

A pair is correct only when it is the exact `(AUCHD entry, STATE entry)`
pair the corpus designates. The 12 lure pairs are cases where the two
rows look alike but describe different vessels; returning one of them is
a false pair. Exit status 0 means the measurement ran, not that the
number passed a gate.

A known-positive control runs before scoring: if the identical-name case
is not returned, the script reports a broken measurement. That separates
"the matcher got worse" from "the harness cannot see the matcher at all".

## Why the corpus has these noise families

| family | real-world shape of the noise | rows |
| --- | --- | --- |
| `exact` | both registers agree | C01-C05 |
| `prefix` | one register keeps `SS`, `H.M.A.S.`, `A.H.S.`, `MV` | C06-C09 |
| `order` | the same words in a different order | C10-C11 |
| `typo-multi` | one word misspelt in a multi-word name (dropped, doubled or transposed letters, vowel substitution) | C12-C18 |
| `typo-single` | a one-word name misspelt | C19-C23 |
| `diacritic` | a letter the other register writes plain: `æ`→`ae`, `ø`→`o`, `ß`→`ss`, `ú`→`u`, `ö`→`o` | C24-C28 |
| `lure-era` | one name reused by a much later vessel | C29-C31 |
| `lure-token` | two vessels sharing one common word | C32-C34 |
| `lure-qualifier` | one name plus a distinguishing extra word | C35 |
| `lure-unrelated` | no name overlap | C36-C37 |
| `lure-compound` | one name, with the type and tonnage fields disagreeing by several times | C38-C40 |
| `numeral` | digits in one register, words or roman numerals in the other | C41-C43 |
| `split` | a compound name written as one word in one register, two in the other | C44-C45 |
| `translation` | the same vessel under its name in another language; no string measure can find this, so C46-C47 are a stated ceiling, not a target | C46-C47 |

The lure families exist so that recall cannot be raised by pairing
everything that looks familiar. Read every case note in `corpus.py`
before changing anything: the `note` field states exactly what each case
tests.

## Rules for using it

- **Do not edit the corpus or this scorer to improve a score.** They are
  the ruler. If a case is wrong, fix it as a separate, stated change and
  re-record the baseline.
- **Report the number, never a target.** A lower number after a change is
  a result, not a defect to hide.
- **A gain is a gain on this corpus only.** It measures invented
  Australian register noise, not real AUCHD or state-register data. The
  license to claim better real-world identity resolution would need a
  labelled sample of real registers, which this repository does not have.
