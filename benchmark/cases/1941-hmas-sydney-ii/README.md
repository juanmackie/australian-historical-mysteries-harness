# HMAS Sydney II · proposed retrodiction freeze note

Status: **proposed, not frozen.** A human reviewer must confirm the
label, identifier kind, cutoff, and split assignment before any
benchmark use. This agent does not freeze labels.

Local repo rule, applied throughout: a model output from this case is
a search-priority hypothesis only. Identification in the held-out
label below rests on work by people outside this harness.

## Cutoff

- `discovery_cutoff_date` used for evidence screening: **2008-03-12**
  (00:00). Both cases in this paired seed share the same cutoff. On
  the afternoon of 12 March 2008 the search found HSK *Kormoran*,
  and HMAS *Sydney II* was found on 16 March 2008. Evidence facts
  must predate the cutoff, so nothing from either discovery enters
  either evidence set.
- Four of the six evidence rows are modern pages that summarise
  pre-cutoff facts. Each carries the strict `PROVISIONAL` prefix in
  `sources.csv`, and automated filters must exclude them regardless
  of the `date` column. Two rows are dated pre-cutoff publications:
  SRC-SY03 (Wartime No. 7, 1999) and SRC-SY05 (Naval Historical
  Review, December 2003).

## Held-out label (human to confirm; do not tune on this case)

Coarse label only: **HMAS Sydney II (RAN light cruiser) - found on
16 March 2008 by the Finding Sydney Foundation search team;
identification rested on ROV imagery matched feature by feature
against builder's plans. Coarse locality only: off the Western
Australian coast (as sourced).**

Identifier claim: a builder's-plans match over ROV imagery, not a
nameplate. A human must confirm it against the ROV inspection report
before freeze.

Label sources, for human confirmation of identifier kind:

- Western Australian Museum, Finding HMAS Sydney (II):
  https://museum.wa.gov.au/explore/sydney/history-hmas-sydney-ii/finding-hmas-sydney-ii/index.html
- Australian War Memorial, HMAS Sydney II and the Kormoran:
  https://www.awm.gov.au/articles/encyclopedia/hmas_sydney

No coordinates or depth figure is recorded in this case directory.
The seed note in `benchmark/retrodiction-seeds.md` (seed 1) records
the same limits.

## Paired-seed leakage (human freeze must confirm independence)

This case is one half of a paired seed with HSK *Kormoran*
(`benchmark/cases/1941-hsk-kormoran/`). The two cases must be frozen
independently:

- No evidence row or hypothesis in this case uses the other ship's
  discovery date, position, or imagery as a search clue.
- Detmers' reported battle position is pre-cutoff evidence
  admissible in both cases. It is cited independently in each case
  from fetched pages, and duplicate excerpts across the two case
  directories are expected; each directory hashes its own copy.
- A human must confirm this independence before either label is
  used: that this evidence set contains no post-cutoff
  discovery-derived clue, and that the *Kormoran* case does not
  either.

## Split assignment (proposal only)

Proposed split: **heldout** (planned 60/40 split, plan section 6-P3).

A human must confirm this assignment together with the label source,
identifier kind, and cutoff. The pair should be kept together in the
same split or one case excluded from tuning: a model tuned on one
half could leak into the other.

## Evidence provenance (live pages fetched this session)

| source_id | publisher / date basis | live page |
|---|---|---|
| SRC-SY01 | Western Australian Museum, Battle with the HSK Kormoran page; undated | https://museum.wa.gov.au/explore/sydney/history-hmas-sydney-ii/battle-hsk-kormoran |
| SRC-SY02 | Western Australian Museum, Finding Sydney page; undated | https://museum.wa.gov.au/explore/sydney/history-hmas-sydney-ii/finding-hmas-sydney-ii/index.html |
| SRC-SY03 | Australian War Memorial, Rick Pelvin; Wartime No. 7, Spring 1999 | https://www.awm.gov.au/articles/encyclopedia/hmas_sydney/inquiry |
| SRC-SY04 | Australian War Memorial encyclopedia; undated | https://www.awm.gov.au/articles/encyclopedia/hmas_sydney |
| SRC-SY05 | Naval Historical Society, Mearns and Hore; Naval Historical Review, December 2003 | https://navyhistory.au/hmas-sydney-an-end-to-the-controversy/ |
| SRC-SY06 | Western Australian Museum, Battle with the HSK Kormoran page; undated | https://museum.wa.gov.au/explore/sydney/history-hmas-sydney-ii/battle-hsk-kormoran |

Each row's `url_or_reference` in `sources.csv` is the local excerpt
under `evidence/`, hashed in `file_hash_sha256`. Excerpts are short
fair-dealing snippets only.

## Contamination exclusions

Excluded as evidence rows, and used only in the label above:
17 March 2008 discovery coverage, ROV imagery, wreck-condition
descriptions, and all position and depth text. The Western Australian
Museum's Finding Sydney page contains discovery passages; only its
pre-cutoff drift paragraph is excerpted. Post-cutoff retrospectives
surfaced by search (AWM blog posts, the 2024 ABC article, the Cole
Inquiry page) are not used. Wikipedia is not used.

Fetched or attempted this session but **not** used as rows:

- National Archives of Australia fact sheet, The sinking of HMAS
  Sydney: fetch aborted.
- NAA fact sheet PDF: HTTP 403.
- Sea Power Centre, HMAS Sydney (II): HTTP 403.
- Royal Australian Navy, The loss of HMAS Sydney (II): HTTP 403.
- Trove: no article-level row. No Trove article identifier was
  sourced in this session, so no Trove fetch is recorded.

## War grave and heritage gate

- *Sydney* is the war grave of 645 officers and men. The wreck sites
  were declared restricted zones with non-disturbance parameters at
  discovery.
- A human heritage and war-grave check is required before any
  real-case progression: confirm current Commonwealth management
  arrangements and that no case activity implies site access. This
  is desk benchmark material only.

## Human freeze checks required

- Confirm the label, identifier kind, cutoff, and split assignment.
- Confirm paired-seed independence, as described above.
- Confirm the builder's-plans identification against the ROV
  inspection report; only the museum summary is sourced here.
- Confirm the AWM encyclopedia and inquiry page dates, and that the
  fetched versions predate the cutoff.
- Re-verify the 1999 and December 2003 articles against archived
  copies of those editions.
- Retrieve NAA records and Trove 1941 newspaper reporting at freeze
  time from scans; the fetches were blocked this session.
- Confirm whether the 1941 interrogation transcript or the original
  action report can be added as a primary row.
- Record the war-grave and heritage gate check described above.

## What remains missing or not sourced

- **NAA fact sheet and records guide.** Fetch aborted or returned
  HTTP 403 this session.
- **Trove November 1941 newspaper reporting.** No article ID,
  page locator, or quotation is recorded.
- **1941 primary records** (interrogation transcript, action report
  original, Board of Inquiry file): not retrieved.
- **AWM page dates** for the encyclopedia article: not stated on
  the fetched page.
- **ROV inspection report and builder's plans:** held outside this
  case; label-side confirmation only.

## Deliberate omissions

- `case-config.json` is omitted. The case type would be a marine
  search-area ranking, but no course, speed, bearing, or distance
  inputs are sourced at a precision this case can honestly state;
  the localities are hypotheses (H-001 to H-003), not model inputs.
  Inventing inputs would fabricate a runnable case. Consequence:
  maturity stops at L2.
- `candidates.csv` is header-only, using the Case 000 header shape.
  No pre-cutoff candidate register with source-backed fields was
  assembled this session, and writing a row without those fields
  would invent entries.

## Measurement (v1, indicative)

Verdict: **not measurable at v1.** No `model-input.json` is written for
this case, so `python -m src.benchmark --measure` reports `measured`
false with reason `no model-input.json`.

### Candidate observations reviewed

- SRC-SY01: "120 nautical miles west of Shark Bay, Western Australia".
  This is where Detmers' account places the action, not where Sydney
  came to rest. Sydney was hit, steamed slowly south for hours, was
  last seen about ten miles away, and was gone from view by midnight.
  Reading the battle position as the sinking position would misstate
  the row.
- SRC-SY02: the CSIRO and Bureau of Meteorology drift analysis. This
  is method evidence produced in the lead-up to the 2008 search, and
  its conclusion concerns where Kormoran's rafts probably launched,
  not where Sydney lies. Using it as the observation would import
  label-side search method into the evidence side.
- SRC-SY06: the Trocas raft recovery "west-north-west of Carnarvon".
  It recovered Kormoran survivors and does not locate Sydney.
- SRC-SY03 and SRC-SY05: a search recommendation and the provenance of
  Detmers' action report. Neither gives a position.

### Missing ingredients

1. A pre-cutoff absolute position, bearing-and-distance line, or route
   for Sydney's resting place. None is in the frozen rows.
2. A label point and tolerance. The held-out label is coast-scale
   ("off the Western Australian coast"), so it names no point. Choosing
   one now would tune on the 16 March 2008 discovery.

A human would have to set a coarse label point and a tolerance
independent of the discovery, and a pre-cutoff primary row would have
to supply the observation, before this case could be measured.

### Paired independence

This verdict uses no Kormoran discovery material: not the 12 March
2008 find, its position, its depth, or its imagery. Detmers' reported
battle position is admissible pre-cutoff evidence in both cases, but
this case does not use it as a Sydney observation (see above), and it
would not identify a resting place if it did. The same independence
check is recorded in the Kormoran README.

### No model input written

No `model-input.json` is written because both ingredients are missing.
An input with an invented label point would produce a number, not a
measurement.

## Verification run this session (accessed 2026-12-12)

- Quote verifier, library call `verify_case_quotes` on this
  directory: `rows_checked=6`, `ok=True`, `failures=0`; each of
  SRC-SY01 to SRC-SY06 passed individually.
- Source-table validation, `validate_case` on this directory:
  PASS, 85 checks, 0 errors, 0 warnings.
- Claim lint: `python -m src.claim_lint
  benchmark/cases/1941-hmas-sydney-ii` exit 0, no findings in 3
  files scanned (claim, hypotheses, README).
- Maturity, `assess_case` on this directory: level 2, `Sourced`.
  Unmet criteria are the L3 items only (no ranked results and no
  case-config, per the omissions above).
- Benchmark report, `python -m src.benchmark`: 7 entries, all
  `ready_for_freeze_review`, `frozen=0`. This case reports
  `provisional_rows=4`, `dated_rows=2`, `freeze_check_rows=6`.
- Decimal-coordinate scan over this directory,
  `benchmark/manifest.json` and `tests/test_benchmark.py`
  (digit-dot-digit pattern): no matches.
- Full test suite: `python -m unittest discover -s tests`, all passing
  (exact count in that run's own output; benchmark assertions updated
  for 7 cases).
