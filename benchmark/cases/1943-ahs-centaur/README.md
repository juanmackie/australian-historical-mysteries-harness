# AHS Centaur · proposed retrodiction freeze note

Status: **proposed, not frozen.** A human reviewer must confirm the
label, identifier kind, cutoff, and split assignment before any
benchmark use. This agent does not freeze labels.

Local repo rule, applied throughout: a model output from this case is
a search-priority hypothesis only. Identification in the held-out
label below rests on work by people outside this harness.

## Cutoff

- `discovery_cutoff_date` used for evidence screening: **2009-12-20**
  (the sonar contact confirmed and announced that day, per the label
  sources below). Evidence facts must predate that date.
- Six of the seven evidence rows are modern pages that summarise
  pre-cutoff facts. Each carries the strict `PROVISIONAL` prefix in
  `sources.csv`, and automated filters must exclude them regardless of
  the `date` column. Only SRC-CT04 (Naval Historical Review, June
  1988) is a dated pre-cutoff publication.

## Held-out label (human to confirm; do not tune on this case)

Coarse label only: **AHS Centaur (2/3 Australian Hospital Ship) —
the wreck's discovery was announced on 20 December 2009, and visual
confirmation followed on 10 January 2010 by her hospital-ship
markings (4-foot green hospital band, large red crosses, white-on-black
number 47, paravane, raised Blue Funnel star), off North Stradbroke
Island, Queensland.**

Identifier claim: the published visual identification rests on
hospital-ship markings filmed at the site, including the number 47
that designated her as Australian Hospital Ship 47. That is a strong
marking-based identifier, not a nameplate. A human must confirm it
against the ROV dive report before freeze.

Label sources, for human confirmation of identifier kind:

- Australian War Memorial, Centaur (Hospital ship) encyclopedia
  article: https://www.awm.gov.au/articles/encyclopedia/centaur
- 2/3 AHS Centaur Association, David Mearns search diary:
  https://centaur.org.au/finding-the-centaur/david-mearns-search-diary/
- Queensland Historical Atlas, Shipwrecks as graves:
  https://www.qhatlas.com.au/content/shipwrecks-graves

No coordinates or depth figure is recorded (SRC-CT02's bearing-and-
distance wording is a coarse locality framing, not a fix); no
site-condition detail is
recorded in this case directory. The seed note in
`benchmark/retrodiction-seeds.md` (seed 3) records the same limits.

## Split assignment (proposal only)

Proposed split: **heldout** (planned 60/40 split, plan section 6-P3).

A human must confirm this assignment together with the label source,
identifier kind, and cutoff. If the human reviewer instead places this
case in tuning, or drops it because six of seven rows are provisional
modern summaries and no 1943 primary record is included, that
decision supersedes this proposal. Circularity risk is real: the
search diary's high-probability area derives from the same Rippon
navigation study that scoped the successful search, so any coverage
number for this case must be read with that caveat.

## Evidence provenance (live pages fetched this session)

| source_id | publisher / date basis | live page |
|---|---|---|
| SRC-CT01 | Australian War Memorial encyclopedia; page undated in fetched text | https://www.awm.gov.au/articles/encyclopedia/centaur |
| SRC-CT02 | Australian War Memorial collection record 014898; record date not stated | https://www.awm.gov.au/collection/014898 |
| SRC-CT03 | 2/3 AHS Centaur Association, Mearns search diary; entries 14 Dec 2009 to 12 Jan 2010, only 14 and 19 Dec excerpted | https://centaur.org.au/finding-the-centaur/david-mearns-search-diary/ |
| SRC-CT04 | Naval Historical Society of Australia, Tony Stephens; Naval Historical Review, June 1988 | https://navyhistory.au/the-tragedy-of-the-centaur/ |
| SRC-CT05 | State Library of Queensland, Myles Sinnamon; published 2013-05-12 | https://www.slq.qld.gov.au/about/news-and-media/news/sinking-ahs-centaur |
| SRC-CT06 | Queensland State Archives, Dr Julie Ustinoff; first published April 2009, reposted 2016 | https://blogs.archives.qld.gov.au/2016/05/13/the-ahs-centaur-attack/ |
| SRC-CT07 | Queensland Historical Atlas, Martin Gibbs; page undated in fetched text | https://www.qhatlas.com.au/content/shipwrecks-graves |

Each row's `url_or_reference` in `sources.csv` is the local excerpt
under `evidence/`, hashed in `file_hash_sha256`. Excerpts are short
fair-dealing snippets only.

## Contamination exclusions

Excluded as evidence rows, and used only in the label above:

- 2009-12-20 announcement coverage and the 10-12 January 2010 ROV and
  memorial diary entries, including all position, depth, wreck-
  condition, and marking descriptions.
- Post-cutoff retrospective or memorial pages returned by search this
  session (for example AWM blog posts, ABC/BBC/SMH coverage, and
  Queensland Government media releases).
- Wikipedia and other encyclopaedia summaries surfaced by search:
  not used as rows.

Fetched or attempted this session but **not** used as rows:

- Department of Veterans' Affairs Anzac Portal, Sinking of the
  Centaur: fetch aborted; not used.
- Trove newspaper article and its plain-text rendition: HTTP 418 on
  both. No article-level row, identifier, or quotation is recorded.
- Australian War Memorial blog posts and press releases, State
  Library of Queensland "Discovery of the Centaur" (2010), and the
  AWM 80th-anniversary release: post-cutoff retrospectives, not used.

## War grave and heritage gate

- *Centaur* is the war grave of 268 people, a hospital ship attacked
  without warning. She is protected under the Commonwealth
  *Historic Shipwrecks Act 1976* [S:SRC-CT07].
- A human heritage and war-grave check is required before any
  real-case progression: confirm the current Queensland and
  Commonwealth management arrangements, any memorial or permit
  conditions, and that no case activity implies site access. This is
  desk benchmark material only.

## Human freeze checks required

- Confirm the label, identifier kind, cutoff, and split assignment.
- Confirm the visual-identification features (hospital band, red
  crosses, number 47, paravane, Blue Funnel star) against the ROV dive
  report; only the search-diary summary is sourced here.
- Confirm the AWM encyclopedia and catalogue record dates, and that
  the fetched versions predate the cutoff.
- Re-verify the State Library of Queensland and Queensland State
  Archives rows against their originals or against 1943 records:
  both are post-cutoff pages quoting or summarising pre-cutoff text.
- Confirm the archived June 1988 Naval Historical Review text relied
  on for SRC-CT04.
- Retrieve Trove 1943 newspaper reporting at freeze time from a scan;
  the fetches were blocked this session.
- Confirm whether the 1943 inquiry transcript (NAA A4311 658/3,
  linked from the AWM page) can be added as a primary row.
- Record the war-grave and heritage gate check described above.

## What remains missing or not sourced

- **Trove May 1943 newspaper reporting.** Trove fetches returned HTTP
  418 this session. No article ID, page locator, or quotation from
  Trove is recorded.
- **NAA inquiry transcript A4311 658/3.** Linked from the AWM page;
  not retrieved this session.
- **1943 primary records** (ship's log, survivor statements, Board of
  Inquiry file): not retrieved.
- **AWM record dates** for the encyclopedia article and collection
  record 014898: not stated on the fetched pages.
- **ROV dive report and identifier authority record:** held outside
  this case; label-side confirmation only.
- **Queensland Museum and RAN Sea Power Centre:** searches this
  session surfaced only general maritime-history pages, not a
  Centaur-specific record; none is used as a row.

## Deliberate omissions

- `case-config.json` is omitted. The case type would be a marine
  search-area ranking, but no course, speed, bearing, or distance
  inputs are sourced at a precision this case can honestly state; the
  locality framings are hypotheses (H-001 to H-003), not model inputs.
  Inventing inputs would fabricate a runnable case. Consequence:
  maturity stops at L2.
- `candidates.csv` is header-only, using the Case 000 header shape. The
  *Kyogle* distractor is described in SRC-CT03 but no candidate row is
  populated: no pre-cutoff candidate register with source-backed
  fields was assembled this session, and writing a row without those
  fields would invent entries.

## Verification run this session (accessed 2026-12-12)

- Quote verifier, library call `verify_case_quotes` on this
  directory: `rows_checked=7`, `ok=True`, `failures=0`; each of
  SRC-CT01 to SRC-CT07 passed individually.
- Source-table validation, `validate_case` on this directory:
  PASS, 99 checks, 0 errors, 0 warnings.
- Claim lint: `python -m src.claim_lint benchmark/cases/1943-ahs-centaur`
  exit 0, no findings in 3 files scanned (claim, hypotheses, README).
- Maturity, `assess_case` on this directory: level 2, `Sourced`.
  Unmet criteria are the L3 items only (no ranked results and no
  case-config, per the omissions above).
- Benchmark report, `python -m src.benchmark`: 4 entries, all
  `ready_for_freeze_review`, `frozen=0`. This case reports
  `provisional_rows=6`, `dated_rows=1`, `freeze_check_rows=6`.
- Decimal-coordinate scan over this directory, `benchmark/manifest.json`
  and `tests/test_benchmark.py` (digit-dot-digit pattern): no matches.
- Full test suite: `python -m unittest discover -s tests`, all passing
  (exact count in that run's own output).

## Model input (measurement v1, indicative)

`model-input.json` (bearing_distance, the default model) records one
indicative measurement. It is a cross-source consistency check, not a
frozen benchmark score, and it must not be tuned on.

### Derivation

- Observation, SRC-CT02 only: "Point Lookout, on Stradbroke Island,
  bearing W.S.W distant twenty four miles". The reference point is the
  Point Lookout town centre. The bearing runs from Centaur to Point
  Lookout, so the reciprocal 67.5 degrees true is applied from the
  reference and the distance 24 nautical miles is read as 44.45 km.
- Label: the held-out coarse locality "off North Stradbroke Island"
  from this README and the manifest. The label point is the public
  coordinate of North Stradbroke Island, not a wreck position.

### Assumptions (documented, not measured)

- W.S.W. = 247.5 degrees bore from Centaur to Point Lookout; the
  reciprocal 67.5 degrees true is applied from the reference. (An
  initial v1 applied 247.5 from the reference — the wrong direction,
  corrected after review before any use.) No magnetic correction is
  applied: the source does not say which bearing type it is.
- 24 nautical miles = 44.45 km: maritime context, 1 nmi = 1852 m.
  24 statute miles would be 38.62 km.
- `bearing_uncertainty_deg` = 22.5: half of a 45 degree compass octant,
  for a bearing given to one compass point.
- `distance_uncertainty_km` = 10.0: a rounded whole-mile figure plus a
  night visual range estimate. It is about 22 percent of the range,
  the same relative scale as the Iron Crown v1 input (20 km at 92.6 km).
- `tolerance_km` = 50: the island envelope (about 38 km long and 11 km
  wide) plus the ambiguity of "off" the island.
- Coordinates are public geography at 2 decimal places: Point Lookout
  town centre 27.43 S, 153.54 E; North Stradbroke Island
  27.58 S, 153.47 E (Wikipedia pages fetched this session).

### Measured result

`python -m src.benchmark --measure` reports for this case: `measured`
true, `covered` true, `miss_km` 58.62, `radius_km` 19.73,
`label_tolerance_km` 50, `predicted_centre` -27.28, 153.96 (2 dp).

The predicted centre is 58.62 km from the island-scale label point.
Neither the radius (19.73 km) alone nor the 50 km label tolerance
alone covers it; only radius + tolerance (69.73 km) does. Sensitivity:
24 statute miles on the same reciprocal bearing gives miss 52.94 km
(radius 17.84 km), likewise covered only via radius + tolerance. The
verdict therefore depends on the documented tolerance assumption and
must not be tuned on.

### Leakage and circularity caveats

- SRC-CT02 is PROVISIONAL and undated (see `sources.csv`). Its
  description is a later summary of 1943 facts, and a human must
  confirm a pre-cutoff version before freeze.
- The label locality is island-scale and coarse. The observation is
  independent of it: the label point is not derived from the bearing
  statement. The measurement tests whether two frozen framings agree;
  it does not test the discovery position.
- The locality wording also appears in SRC-CT07, a modern summary that
  mentions the December 2009 find. That row is provisional, and the
  label remains held-out material.
- The bearing and the distance are single-source and unverified. A
  copied or miscopied catalogue description would move the predicted
  centre.
- Public geography only: no wreck coordinate and no depth is recorded.
