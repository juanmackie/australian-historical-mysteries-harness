# SS Nemesis · proposed retrodiction freeze note

Status: **proposed, not frozen.** A human reviewer must confirm the
label, identifier kind, cutoff, and split assignment before any
benchmark use. This agent does not freeze labels.

Local repo rule, applied throughout: a model output from this case is
a search-priority hypothesis only. Identification in the held-out
label below rests on work by people outside this harness.

## Cutoff

- `discovery_cutoff_date` used for evidence screening: **2022-05**
  (the May 2022 seabed survey off Port Kembla, whose sonar contact was
  reported to Heritage NSW). The exact day is **NOT SOURCED**: the
  pages fetched this session say only "May 2022", so the month bound is
  kept and no day is invented.
- All five evidence rows are modern pages that summarise pre-2022
  facts. Each carries the strict `PROVISIONAL` prefix in `sources.csv`,
  and automated filters must exclude them regardless of the `date`
  column. There is no dated pre-cutoff row.

## Held-out label (human to confirm; do not tune on this case)

Coarse label only: **SS Nemesis - the 73-metre iron steamship lost in
July 1904 with 32 lives on a voyage from Newcastle to Melbourne; a
wreck off the NSW coast near Port Kembla/Wollongong (as sourced),
reported to Heritage NSW after the May 2022 seabed survey, with the
identification announced by Heritage NSW in February 2024.**

Identifier basis, as sourced (not a nameplate):

- The Subsea project page states that "the dimensions, the layout and
  the damage all matched the Nemesis".
- The Heritage NSW information sheet adds a distinctive sheer strake,
  hatch and deck structure, ventilators, engine type and layout mapped
  to surviving ship's plans, and an apparent coal cargo.
- The register entry records that the 2023 interim report regarded the
  wreck as highly likely to be *Nemesis*, but that definitive proof of
  identity was not available, especially because Huddart Parker
  designs were nearly identical.

**Human-confirmation gate:** a human must sight the CSIRO voyage
report (RV *Investigator*) and the Heritage NSW identification report
before this label is used. Matching dimensions, layout, and damage is
a morphology-and-document comparison, not a nameplate.

Label sources, for human confirmation of identifier kind:

- Subsea Pty Ltd, Discovery of the SS Nemesis:
  https://subsea.com.au/projects/ss-nemesis.html
- Heritage NSW maritime heritage register entry (siteid 890):
  https://www.environment.nsw.gov.au/maritimeheritageapp/ViewSiteDetail.aspx?siteid=890
- Heritage NSW media release, February 2024:
  https://www.environment.nsw.gov.au/news/ss-nemesis-120-year-old-shipwreck-mystery-solved-and-search-for-relatives-begins
- CSIRO news, February 2024 (search-retrieved only; direct fetch
  returned HTTP 403 this session):
  https://www.csiro.au/en/news/All/News/2024/February/Solving-the-maritime-mystery-of-the-SS-Nemesis

No coordinates or depth figure is recorded in this case directory. The
seed note in `benchmark/retrodiction-seeds.md` (seed 4) records the same
limits and the 1904 correction (not 1940).

## Split assignment (proposal only)

Proposed split: **heldout** (planned 60/40 split, plan section 6-P3).

A human must confirm this assignment together with the label source,
identifier kind, and cutoff. If the human reviewer instead places this
case in tuning, or drops it because all five rows are provisional modern
summaries and there is no dated pre-cutoff row, that decision supersedes
this proposal. Circularity risk is real: H-001 rests partly on the
decades of searches concentrated at Port Hacking, which were themselves
shaped by the 1904 wreckage evidence, so any coverage number for this
case must be read with that caveat.

## Evidence provenance (live pages fetched this session)

| source_id | publisher / date basis | live page |
|---|---|---|
| SRC-NM01 | Heritage NSW register entry; page version date unknown (currently served page describes 2022-2024 work); date column is the 8 July 1904 departure stated in the entry | https://www.environment.nsw.gov.au/maritimeheritageapp/ViewSiteDetail.aspx?siteid=890 |
| SRC-NM02 | Subsea Pty Ltd project page; no page date (text refers to the February 2024 announcement); date column is the 9 July 1904 departure stated on the page | https://subsea.com.au/projects/ss-nemesis.html |
| SRC-NM03 | Sutherland Shire Historical Society; George Cotis compilation dated November 2022 from Fred Matson's 1984 notes | https://www.shirehistory.org/uploads/1/0/9/1/109164607/shipwrecks_of_port_hacking_-_george_cotis_from_fred_matson_notes_1984.pdf |
| SRC-NM04 | Heritage NSW information sheet; dated 2024 | https://media.news.com.au/DTinteractive/Nemesis.pdf |
| SRC-NM05 | Heritage NSW information sheet; dated 2024 | https://media.news.com.au/DTinteractive/Nemesis.pdf |

Each row's `url_or_reference` in `sources.csv` is the local excerpt
under `evidence/`, hashed in `file_hash_sha256`. Excerpts are short
fair-dealing snippets only.

## Contamination exclusions

Excluded as evidence rows, and used only in the label above:

- Every post-2022 site fact: sonar, ROV and multibeam imagery, site
  descriptions and depth figures, the February 2024 announcement
  coverage, later retrospective pages, and Wikipedia.
- The register page's statement that Subsea collected ROV footage in
  2021: that is site imagery and is excluded regardless of date. The
  2021 date also conflicts with the May 2022 seabed-survey narrative
  and is flagged for a human to check.
- Post-cutoff pages that summarise pre-cutoff facts are used only as
  `PROVISIONAL` rows, never as dated rows.

Fetched this session but **not** used as rows:

- The Illawarra Heritage Trail page on SS Nemesis: a modern page that
  includes post-2022 discovery narrative and site figures; not
  excerpted.
- The Port Hacking shipwrecks PDF contains 1904 newspaper quotations
  (for example the Western Mail, 16 July 1904), but the compilation is
  dated November 2022 and one row from it is enough; the quoted
  newspapers were not independently sighted.

## What remains missing or not sourced

- **Trove July 1904 newspaper reporting.** A Trove newspaper rendition
  fetch returned HTTP 418 this session. No article-level row,
  identifier, or quotation is recorded; nothing is invented to fill
  this gap.
- **CSIRO news page:** direct fetch returned HTTP 403; its text was
  seen only through web search and is used for the label only.
- **Heritage NSW media release:** direct fetch returned HTTP 403.
- **The 8 versus 9 July 1904 day.** Not resolved. Three rows say 8 July
  and one says 9 July; two of the 8 July rows also give 9 July as the
  last-sighting day. No primary record was fetched.
- **Marine Court of Inquiry records.** Not retrieved. Research guides
  and series listings seen in search results point to marine inquiry
  papers (for example NRS 9851) and the Court's decisions series
  (NRS 10780); a human should search them for the *Nemesis* file.
- **Exact May 2022 contact day:** not sourced (see cutoff above).
- **A dated pre-cutoff row:** no 1904 newspaper scan and no pre-2022
  publication was fetched in full this session.

## Deliberate omissions

- `case-config.json` is omitted. The case type would be a marine
  search-area ranking, but no course, speed, bearing, or distance
  inputs are sourced at a precision this case can honestly state; the
  locality framings are hypotheses (H-001 to H-003), not model inputs.
  Inventing inputs would fabricate a runnable case. Consequence:
  maturity stops at L2.
- `candidates.csv` is header-only, using the Case 000 header shape. No
  pre-cutoff candidate register with source-backed fields was assembled
  this session; writing rows without those fields would invent entries.

## Heritage and war-grave gate

- 32 lives were lost. The information sheet records that the wreck and
  any associated human remains are protected under the Commonwealth
  *Underwater Cultural Heritage Act 2018*, that Heritage NSW manages
  the site, and that it is a grave to be treated with respect.
- A human heritage and war-grave check is required before any real-case
  progression: confirm the current management arrangements and that no
  case activity implies site access. This is desk benchmark material
  only.

## Human freeze checks required

- Confirm the label, identifier kind, cutoff, and split assignment.
- Confirm the register entry's version date, or replace it with an
  archived pre-cutoff copy.
- Confirm the Subsea page's date and its 9 July 1904 statement against a
  primary record.
- Resolve or preserve the 8 versus 9 July discrepancy from a primary
  record (shipping report, inquiry evidence).
- Sight the 1984 Fred Matson notes originals behind SRC-NM03.
- Confirm the information sheet wording against the 1904 newspapers it
  cites (for example the Maitland Mercury and Sydney Morning Herald).
- Retrieve Trove July 1904 reporting from a scan.
- Retrieve the Marine Court of Inquiry file or decision.
- Sight the CSIRO voyage report and the Heritage NSW identification
  report before relying on the identifier.
- Confirm the exact May 2022 contact day if a day-level cutoff is ever
  required; until then keep 2022-05.
- Record the heritage and war-grave gate check described above.

## Verification run this session (accessed 2026-12-12)

- Quote verifier, library call `verify_case_quotes` on this
  directory: `rows_checked=5`, `ok=True`, `failures=0`; each of
  SRC-NM01 to SRC-NM05 passed individually.
- Source-table validation, `validate_case` on this directory:
  PASS, 71 checks, 0 errors, 0 warnings.
- Claim lint: `python -m src.claim_lint benchmark/cases/1904-ss-nemesis`
  exit 0, no findings in 3 files scanned (claim, hypotheses, README).
- Maturity, `assess_case` on this directory: level 2, `Sourced`.
  Unmet criteria are the L3 items only (no ranked results and no
  case-config, per the omissions above).
- Benchmark report, `python -m src.benchmark`: 5 entries, all
  `ready_for_freeze_review`, `frozen=0`. This case reports
  `provisional_rows=5`, `dated_rows=0`, `freeze_check_rows=5`.
- Decimal-coordinate scan over this directory, `benchmark/manifest.json`
  and `tests/test_benchmark.py` (digit-dot-digit pattern): no matches.
- Full test suite: `python -m unittest discover -s tests`, all passing
  (exact count in that run's own output).

## Measurement: not measurable at v1

Status: **no `model-input.json` is added.** No v1 measurement entry
exists for this case, and none is forced.

### Missing ingredient

- **No bearing and distance statement.** No row gives a reference
  point, a bearing and a distance to the vessel, so the
  `bearing_distance` model has no observation to read.
- **No route statement that one segment can represent.** The rows
  give the voyage (Newcastle to Melbourne) and the last sighting (off
  Wollongong), but no position, course, speed or leg. A steamship on
  this voyage followed the coast. One straight segment between the
  ports cuts inland and would measure the difference between a
  great-circle model and a coastal track, not the evidence.
- The label is not the blocker: "near Port Kembla/Wollongong" is a
  coarse public locality that could be reduced to a coastal point with
  a documented tolerance.

### Why the candidate corridors are not meaningful measurements

Public geography, using 2-dp coordinates from
<https://en.wikipedia.org/wiki/Newcastle,_New_South_Wales>,
<https://en.wikipedia.org/wiki/Wollongong>,
<https://en.wikipedia.org/wiki/Port_Kembla,_New_South_Wales>,
<https://en.wikipedia.org/wiki/Port_Hacking> and
<https://en.wikipedia.org/wiki/Melbourne>:

- Newcastle to Wollongong, the implied leg, is about 185 km. The Port
  Kembla label point is about 6 km beyond Wollongong, so any corridor
  wider than the sighting uncertainty covers it.
- Wollongong to Port Hacking, the "turned or driven back towards
  Sydney" reading in SRC-NM01, is about 46 km, and the label point is
  again about 6 km from the Wollongong end.
- Newcastle to Melbourne is about 820 km as a straight segment, and
  the label point is about 79 km from it. The 75 km corridor and 50 km
  tolerance already used for Southern Cloud would cover that too. A
  narrower width would only be chosen after seeing the miss.

Every candidate is either trivially covered or an artefact of the
straight-line model. None discriminates between the case hypotheses.

### What would make it measurable at v2

- A pre-cutoff record with a bearing and distance from a named point,
  or a course, speed and time for the last leg.
- A multi-waypoint coastal route. The current corridor model supports
  one segment only.

### Verification

- `python -m src.benchmark --measure`: this case is
  `measured=false`, `reason="no model-input.json"`, and the
  `covered`, `miss_km`, `radius_km` and `predicted_centre` fields are
  null.
- `tests/test_benchmark.py` asserts this state explicitly.
- No decimal coordinates are added to this directory.
