# SS Iron Crown · proposed retrodiction freeze note

Status: **proposed, not frozen.** A human reviewer must confirm the
label, identifier kind, cutoff, and split assignment before any
benchmark use. This agent does not freeze labels.

Local repo rule, applied throughout: a model output from this case is
a search-priority hypothesis only. Identification in the held-out
label below rests on work by people outside this harness.

## Cutoff

- `discovery_cutoff_date` used for evidence screening: **2019-04-23**
  (public announcement date in the label sources below). Evidence
  rows must have content predating that date.
- Exact April 2019 contact date: **not sourced** in the label pages
  fetched this session. One fetched label page says the work took
  place in the previous week; no contact day is invented here, and
  the announcement date remains the cutoff.
- Rows accessed in 2026 that summarise older material carry explicit
  caveats in `sources.csv` (`reliability_notes`). Two rows need a
  human version check before freeze: SRC-IC02 (register entry with no
  publication date on the fetched page) and SRC-IC03 (summary whose
  cited reference is Stone 2006, p 436).

## Held-out label (human to confirm; do not tune on this case)

Coarse label only: **SS Iron Crown — 2019 RV Investigator survey off
Victoria.**

Label sources, for human confirmation of identifier kind against the
voyage report:

- CSIRO, 2019-04-23: https://www.csiro.au/en/news/All/News/2019/April/WWII-shipwreck-discovered-SS-Iron-Crown
- ABC News, 2019-04-23: https://www.abc.net.au/news/2019-04-23/ss-iron-crown-wwii-freighter-shipwreck-found-off-victorian-coast/11037402
- SBS News, 2019-04-23: https://www.sbs.com.au/news/article/australian-freighter-ship-from-wwii-found/u0aae4oh0

No precise position, depth figure, or site-condition detail is
recorded in this case directory. The seed note in
`benchmark/retrodiction-seeds.md` (seed 5) records the same limits:
loss on 1942-06-04, announcement on 2019-04-23, exact contact date
not sourced there either.

## Split assignment (proposal only)

Proposed split: **heldout** (planned 60/40 split, plan section 6-P3).

A human must confirm this assignment, together with the label source,
identifier kind, and cutoff, before freeze. If the human reviewer
instead places this case in tuning, or drops it because the register
locality in SRC-IC02 derives from the same archival narrowing later
used to scope the 2019 survey, that decision supersedes this
proposal. That circularity risk is real: H-001 may partly restate a
pre-survey search prior rather than independently predict a result,
and any coverage number for this case must be read with that caveat.

## Evidence provenance (live pages fetched this session)

| source_id | publisher / date basis | live page |
|---|---|---|
| SRC-IC01 | Naval Historical Society of Australia; Bogart, March 1985 edition | https://navyhistory.au/the-war-cruises-of-i27-part-1/3/ |
| SRC-IC02 | Victorian Heritage Database S340; date column is date lost 1942-06-04 recorded in entry | http://vhd.heritage.vic.gov.au/shipwrecks/result_detail/340 |
| SRC-IC03 | Australian Disaster Resilience Knowledge Hub; cited reference Stone 2006, p 436 | https://knowledge.aidr.org.au/resources/maritimecoastal-iron-crown-steamship-sinking-victoria-1942/ |
| SRC-IC04 | Australian War Memorial record 303656; description date 1942-06-04 | https://www.awm.gov.au/collection/303656 |
| SRC-IC05 | Department of Veterans' Affairs, Anzac Portal; published 2018-11-28 | https://anzacportal.dva.gov.au/resources/sydney-shelled |

Each row's `url_or_reference` in `sources.csv` is the local excerpt
under `evidence/`, hashed in `file_hash_sha256`. Excerpts are short
fair-dealing snippets only.

## Contamination exclusions

Excluded as evidence rows, and used only as label sources above:

- 2019-04-23 announcement coverage and later retrospective or
  memorial pages returned by search this session.
- Post-cutoff site description and imagery, and post-cutoff accounts
  of how the 2019 search area was scoped.

Fetched this session but **not** used as rows:

- The DVA main shipping-attacks page: retrieval metadata says
  published 2019-01-15, but the fetched copy shows a later update
  date, so its current wording may include post-cutoff updates.
- An undated Naval Historical Society "On This Day" page for
  1942-06-04: no publication date in fetched text, and its
  air-sighting detail needs a primary record.
- A Master Mariners story on the two sinkings: no publication date
  in fetched text, and several details conflict with the rows used.

## What remains missing or not sourced

- **Trove June 1942 newspaper reporting.** No article-level row is
  included. A Trove search fetch returned HTTP 418 this session and
  web search surfaced no June 1942 article text, article ID, or
  page/column locator. Nothing is invented to fill this gap.
- **NAA material.** No RecordSearch item for the sinking or the
  survivors was sourced this session.
- **Stone (2006), p 436, direct copy.** Not retrieved; SRC-IC03
  relies on the AIDR summary plus its citation line.
- **Register version history for S340** and the **record creation
  date for AWM 303656**: not stated on fetched pages; human check
  pending (see `sources.csv`).
- **Live-page re-verification of SRC-IC05:** direct fetch was
  blocked at access; text was captured by web search page-content
  retrieval. Confirm wording on the live page before freeze.
- **Survivor interview full text** (2003) and any **RAAF air-sighting
  primary record**: seen only in secondary snippets; not used.
- **Exact April 2019 contact date:** not sourced (see cutoff above).

## Deliberate omissions

- `case-config.json` is omitted. The case type would be
  wreck-matching, but no runnable observation/bearing/distance
  case-config inputs are sourced at a precision this case can
  honestly state (the separate measurement input in
  `model-input.json` below is documented there and is not a runnable
  case-config); the locality framings in the rows conflict and are
  hypotheses (H-001 to H-003), not model inputs. Inventing inputs
  would fabricate a runnable case. Consequence: maturity stops at
  L2 (see below).
- `candidates.csv` is header-only, using the Case 000 header shape.
  No pre-cutoff candidate register or site row was sourced this
  session beyond the target vessel herself, and no position fields
  are populated. Writing candidate rows without source rows behind
  them would invent entries.

## Verification run this session (accessed 2026-12-12)

- Quote verifier, library call `verify_case_quotes` on this
  directory: `rows_checked=5`, `ok=True`, `failures=0`; each of
  SRC-IC01 to SRC-IC05 passed individually.
- Claim lint: `python -m src.claim_lint benchmark/cases/1942-ss-iron-crown`
  exit 0, no findings in 3 files scanned (claim, hypotheses, README).
- Maturity, `assess_case` on this directory: level 2, `Sourced`.
  Unmet criteria are the L3 items only (no ranked results and no
  case-config, per the omission above).
- Source-table validation, `validate_case` on this directory:
  PASS, 71 checks, 0 errors, 0 warnings.
- Decimal-coordinate scan over this directory (digit-dot-digit
  pattern): no matches at the time of that scan, which predates the
  model-input section below; the 2-dp public-geography coordinates
  in `model-input.json` are intentional and documented there.

## Model input (measurement v1, indicative)

Status: **indicative only, not a frozen benchmark score.** This section
records the first model-input measurement for this case. It uses only
the coarse public localities already quoted in `sources.csv`, and it is
a cross-source consistency check, not a held-out evaluation.

### Derivation

- **Prediction** (`model-input.json`, from SRC-IC01): "some 50 miles
  Southeast of Cape Howe" is read as 135 degrees true (centre of the
  southeast compass octant) and 50 nautical miles = 92.6 km. The
  centre is the great-circle destination point from Cape Howe.
- **Label** (from SRC-IC02): "44 miles SSW of Gabo Island" is read as
  202.5 degrees true (centre of the SSW octant) and 44 nautical miles
  = 81.5 km from Gabo Island, consistent with the "44 nautical miles"
  wording of SRC-IC03.
- **Reference coordinates:** Cape Howe and Gabo Island are public
  headland and island points, each rounded to two decimal places
  (about 1 km) under the repo public-coordinate rule. Sources:
  <https://en.wikipedia.org/wiki/Cape_Howe> and
  <https://en.wikipedia.org/wiki/Gabo_Island>. No wreck-site
  coordinate and no depth is recorded.

### Assumptions (v1)

- Distance unit: nautical miles, because the context is maritime.
  50 statute miles would be 80.5 km instead of 92.6 km. The choice is
  documented, not measured.
- Bearing: true bearing with no magnetic correction. No primary
  bearing exists in the rows.
- Bearing uncertainty: 22.5 degrees, half of the southeast compass
  octant.
- Distance uncertainty: 20 km.
- Radius (documented approximation):
  `sqrt(distance_uncertainty^2 + (distance * sin(bearing_uncertainty))^2)`.
  This is a small-angle approximation; the arc-length form in
  `src/navigation.reconstruct` would be slightly larger.
- Label tolerance: 30 km, a coarse-locality tolerance assumption.
- Covered means: miss distance <= radius + label tolerance.

### Measured result

`python -m src.benchmark --measure` on 2026-12-12:

- predicted centre: (-38.09, 150.72), rounded to two decimal places;
- radius: 40.69 km;
- miss distance to the label point: 103.54 km;
- covered: **False** (103.54 km > 40.69 km + 30 km = 70.69 km).

The IC01-derived prediction does not cover the IC02-derived label
point at these v1 uncertainties. The two pre-cutoff framings disagree
by about 104 km, which is consistent with the position-framing
discrepancy preserved in `claim.md` (H-001 versus H-002).

### Leakage and interpretation caveats

- The label point is derived from the IC02 register locality text, not
  from an independent discovery position. The register entry may
  post-date the 2019 discovery; the human version check in
  `sources.csv` is still pending.
- IC02 is also a pre-cutoff evidence row used by H-001, so this
  measurement is not independent of the case hypotheses.
- A single measured case is not a benchmark score. Do not tune on this
  case, and do not read the covered value as a held-out result.
- The decimal-coordinate scan reported in the verification section
  above predates this section. This section and `model-input.json`
  intentionally add public 2-decimal-place coordinates and derived
  decimal values; none is a wreck-site position.
