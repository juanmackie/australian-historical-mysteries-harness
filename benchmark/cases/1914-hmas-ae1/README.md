# HMAS AE1 · proposed retrodiction freeze note

Status: **proposed, not frozen.** A human reviewer must confirm the
label, identifier kind, cutoff, and split assignment before any
benchmark use. This agent does not freeze labels.

Local repo rule, applied throughout: a model output from this case is a
search-priority hypothesis only. Identification in the held-out label
below rests on work by people outside this harness.

## Cutoff

- `discovery_cutoff_date` used for evidence screening: **2017-12-20**
  (the evening the expedition located the submarine, per the label
  sources below). Evidence content must be pre-2017 facts.
- Three of the six rows are provisional, with caveats in `sources.csv`:
  SRC-AE01 and SRC-AE02 (modern pages with no date in the fetched text)
  and SRC-AE06 (a post-cutoff page reprinting 1914 newspaper text).
- Times of day quoted by the rows are not reproduced in this directory,
  to keep it clean under the decimal-coordinate scan.

## Held-out label (human to confirm; do not tune on this case)

Coarse label only: **HMAS AE1 (E-class submarine) — located by the
expedition vessel MV Fugro Equator on 20 December 2017, off the Duke of
York Islands, Papua New Guinea.**

Label sources, for human confirmation of identifier kind against the
expedition reports:

- Silentworld Foundation project page:
  https://silentworldfoundation.org.au/projects/hmas-ae1/
- AWM media release, HMAS AE1:
  https://www.awm.gov.au/media/press-releases/hmas-ae1

No precise position, depth figure, or site-condition detail is recorded
in this case directory. The seed note in
`benchmark/retrodiction-seeds.md` (seed 2) records the same limits and
flags that identifier strength must be confirmed by a human.

**Identifier caveat.** The published identification rests on a
photomosaic of the site compared against the submarine's construction
plans (Silentworld page and AWM label), not on a nameplate or other
inscribed identifier. That is a morphology-based match. A human must
confirm it against the expedition reports (the Fugro Equator report and
the April 2018 RV Petrel baseline survey) before freeze.

## Split assignment (proposal only)

Proposed split: **heldout** (planned 60/40 split, plan section 6-P3).

A human must confirm this assignment together with the label source,
identifier kind, and cutoff. If the human reviewer instead places this
case in tuning, or drops it because every row is a secondary summary
with no 1914 primary record, that decision supersedes this proposal.
Circularity risk is real: several pre-cutoff search narratives derive
from the same archival research that later scoped the successful
search, so any coverage number for this case must be read with that
caveat.

## Evidence provenance (live pages fetched this session)

| source_id | publisher / date basis | live page |
|---|---|---|
| SRC-AE01 | Silentworld Foundation; page undated in fetched text | https://silentworldfoundation.org.au/projects/hmas-ae1/ |
| SRC-AE02 | Australian War Memorial; page undated in fetched text | https://www.awm.gov.au/articles/encyclopedia/ww1_navy/ae1_ae2 |
| SRC-AE03 | Naval Historical Society of Australia; September 2006 | https://navyhistory.au/disappearance-of-ae1-14-september-1914-still-a-mystery/ |
| SRC-AE04 | Sydney Morning Herald; page dated 2014-09-14 | https://www.smh.com.au/national/descendants-of-submariners-lost-on-the-ae1-100-years-ago-sunday-at-ceremony-in-png-20140913-10giij.html |
| SRC-AE05 | ABC News; posted 2014-09-10 | https://www.abc.net.au/news/2014-09-10/navy-renews-search-for-long-lost-ww1-submarine/5732506 |
| SRC-AE06 | The Age; page dated 2020-09-13, reprinting 1914-09-21 | https://www.theage.com.au/world/oceania/from-the-archives-1914-35-missing-as-australian-submarine-lost-at-sea-20200911-p55upd.html |

Each row's `url_or_reference` in `sources.csv` is the local excerpt
under `evidence/`, hashed in `file_hash_sha256`. Excerpts are short
fair-dealing snippets only.

## Contamination exclusions

Excluded as evidence rows, and used only as label sources above:

- 2017-12-21 announcement coverage (the Defence Ministers statement and
  the AWM media release) and later retrospective or memorial pages.
- Post-cutoff site description, imagery, depth figures, and accounts of
  how the successful search area was scoped.
- The Silentworld page's 2017 expedition narrative and its 2018
  follow-up sections. Only its pre-2017 factual claims are excerpted.

Fetched or attempted this session but not used as rows:

- Sea Power Centre HMAS AE1 page (RAN): HTTP 403.
- Australian National Maritime Museum collection records: HTTP 403.
- Trove newspaper search, and a Trove article page surfaced by search:
  HTTP 418 both times.
- Australian E Class Submarines "Loss of AE1" page: HTTP 403.
- AWM media release: used as a label source only, because it is
  post-discovery.

## Human freeze checks required

- Confirm identifier kind (morphology and photomosaic against
  construction plans) against the expedition reports.
- Confirm the SRC-AE01 and SRC-AE02 pre-2017 claims against 1914-1916
  records or Foster (2006).
- Replace or confirm SRC-AE06 against a Trove scan of the 1914 article.
- Confirm the 1914 details in SRC-AE03, SRC-AE04 and SRC-AE05 against a
  1914 record.
- Resolve or preserve the two-day/three-day search discrepancy.
- Confirm the discovery date and the split assignment.
- Record the heritage and consultation gate check. AE1 is a war grave
  of 35 officers and men in PNG waters.

## What remains missing or not sourced

- **Trove 1914 newspaper reporting.** No article-level row is included.
  Trove fetches returned HTTP 418 this session. No article ID, page
  locator, or quotation from Trove is recorded.
- **1914 primary records** (signal logs, the destroyer's report, the
  Naval Board file): not retrieved.
- **FindAE1 and Fugro expedition reports**: not used as row sources;
  they are named for the identifier check only.
- **Foster (2006), *AE1 - Entombed But Not Forgotten***: not retrieved.

## Deliberate omissions

- `case-config.json` is omitted. The case type would be a marine
  search-area ranking, but no course, speed, bearing, or distance inputs
  are sourced at a precision this case can honestly state; the locality
  framings are hypotheses (H-001 to H-003), not model inputs. Inventing
  inputs would fabricate a runnable case. Consequence: maturity stops at
  L2.
- `candidates.csv` is header-only, using the Case 000 header shape. No
  pre-cutoff candidate register or site row was sourced this session,
  and no position fields are populated.

## Verification run this session (accessed 2026-12-12)

- Quote verifier, library call `verify_case_quotes` on this directory:
  `rows_checked=6`, `ok=True`, `failures=0`; each of SRC-AE01 to
  SRC-AE06 passed individually.
- Source-table validation, `validate_case` on this directory: PASS, 85
  checks, 0 errors, 0 warnings.
- Claim lint: `python -m src.claim_lint benchmark/cases/1914-hmas-ae1`
  exit 0, no findings in 3 files scanned (claim, hypotheses, README).
- Maturity, `assess_case` on this directory: level 2, `Sourced`. Unmet
  criteria are the L3 items only (no ranked results and no
  case-config, per the omission above).
- Decimal-coordinate scan over this directory (grep for a digit, a
  literal dot, and a digit): no matches. Times of day from the sources
  are therefore not reproduced anywhere in this directory.

## Measurement: not measurable at v1

Status: **no `model-input.json` is added.** No v1 measurement entry
exists for this case, and none is forced.

### Missing ingredient

- **No bearing and distance statement.** No row gives a reference
  point, a bearing and a distance to the submarine, so the
  `bearing_distance` model has no observation to read.
- **No route statement with endpoints.** SRC-AE04 gives a patrol
  order ("east of Cape Gazelle") and SRC-AE06 a return sighting
  ("returning from patrol duty"), but no course, speed, leg or
  turning point. The `route_corridor` model needs a segment. Only the
  Rabaul to Cape Gazelle transit is directly implied, and that is not
  the ordered patrol ground.
- The label is not the blocker: "off the Duke of York Islands" is a
  coarse public locality that could be reduced to an island coordinate
  with a documented tolerance. There is simply no observation model to
  compare it with.

### Why the nearest corridor reading is not a meaningful measurement

Public geography, using 2-dp coordinates from
<https://en.wikipedia.org/wiki/Rabaul>,
<https://en.wikipedia.org/wiki/Cape_Gazelle> and
<https://en.wikipedia.org/wiki/Duke_of_York_Islands>, gives a Rabaul
to Cape Gazelle segment of about 28 km. The Duke of York Islands point
is about 19 km beyond Cape Gazelle, on the patrol side. The corridor
half-widths the rows justify are much larger:

- SRC-AE03 records a 1914 search of "30 miles" of neighbouring
  waters, about 48 km; and
- the whole Rabaul to Duke of York span is about 30 km.

Any of these widths covers the label by construction, so the result
would restate the width assumption rather than test the evidence.
Narrowing the width until the result changes would be tuning on the
label, which this case forbids.

### What would make it measurable at v2

- A pre-cutoff record with a bearing and distance from a named point,
  or a course, speed and time for the patrol or return leg.
- A sourced patrol-area polygon. The current corridor model supports
  one segment only.

### Verification

- `python -m src.benchmark --measure`: this case is
  `measured=false`, `reason="no model-input.json"`, and the
  `covered`, `miss_km`, `radius_km` and `predicted_centre` fields are
  null.
- `tests/test_benchmark.py` asserts this state explicitly.
- No decimal coordinates are added to this directory.
