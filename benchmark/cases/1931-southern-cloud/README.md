# Southern Cloud (VH-UMF) · proposed retrodiction freeze note

Status: **proposed, not frozen.** A human reviewer must confirm the
label, identifier kind, cutoff bound, and split assignment before any
benchmark use. This agent does not freeze labels.

Local repo rule, applied throughout: a model output from this case is
a search-priority hypothesis only. Identification in the held-out
label below rests on work by people outside this harness.

## Cutoff

- `discovery_cutoff_date` used for evidence screening: **1958-10**
  (month bound only). Evidence facts must predate October 1958.
- Exact encounter day: **not sourced** in the label pages fetched
  this session. A day-level date seen in search snippets during seed
  sourcing was not confirmed on any fetched page this session, so no
  day is invented here and the month bound remains the cutoff.
- All three evidence rows are modern secondary pages summarising
  pre-1958 facts. Each carries an explicit provisional caveat in
  `sources.csv` (`reliability_notes`) and in `claim.md`. None is
  presented as dated 1931 evidence. Page update dates beyond those
  stated on the fetched pages are unstated, pending human freeze
  checks against 1931 primary records.

## Held-out label (human to confirm; do not tune on this case)

Coarse label only: **Tom Sonter, Snowy Mountains Scheme carpenter —
October 1958, Snowy Mountains; VH-UMF airframe and engine components.**

Label sources, for human confirmation of identifier kind against the
primary record:

- Powerhouse Collection object 398471:
  https://collection.powerhouse.com.au/object/398471
- ABC News dated 2026-03-21:
  https://www.abc.net.au/news/2026-03-21/southern-cloud-plane-crash-mystery-snowy-mountains/106441932

No precise position is recorded in this case directory. The seed note
in `benchmark/retrodiction-seeds.md` (seed 6) records the same limits:
departure on 1931-03-21, October 1958 attribution to Tom Sonter, exact
encounter day not sourced there either.

## Split assignment (proposal only)

Proposed split: **heldout** (planned 60/40 split, plan section 6-P3).

A human must confirm this assignment, together with the label source,
identifier kind, and cutoff bound, before freeze. If the human
reviewer instead places this case in tuning, or drops it because all
three rows are provisional modern summaries with no 1931 primary row
yet sourced, that decision supersedes this proposal.

## Evidence provenance (live pages fetched this session)

| source_id | publisher / date basis | live page |
|---|---|---|
| SRC-SC01 | Powerhouse Collection; curatorial note year 2009 | https://collection.powerhouse.com.au/object/398471 |
| SRC-SC02 | ABC News; article date 2026-03-21 | https://www.abc.net.au/news/2026-03-21/southern-cloud-plane-crash-mystery-snowy-mountains/106441932 |
| SRC-SC03 | National Museum of Australia; media release dated 2006-06-01 | https://www.nma.gov.au/about/media/media-releases-listing-by-year/2006/school-yard-sale-brings-clock-to-museum |

Each row's `url_or_reference` in `sources.csv` is the local excerpt
under `evidence/`, hashed in `file_hash_sha256`. Excerpts are short
fair-dealing snippets only. SRC-SC03 was captured via web search
page-content retrieval after a blocked direct fetch (see gaps).

## Contamination exclusions

Excluded as evidence rows, and used only as label sources above:

- Post-October-1958 locality detail, site-visit accounts, memorial
  material, and artefact-removal accounts appearing on the same
  modern pages. Excerpts here select pre-1958-fact sentences only.
- Post-cutoff retrospective framing (anniversary coverage, expert
  commentary) beyond the pre-1958 facts cited in `claim.md`.

Fetched or attempted this session but **not** used as rows beyond the
three above:

- Wikipedia and other encyclopaedia summaries returned by search:
  not used; precise locality strings in such pages must never enter
  this case.
- National Museum clock highlight page: direct fetch blocked; the
  dated 2006 media release was used instead under the SRC-SC03
  caveat.

## Human freeze checks required

- Confirm SRC-SC01 wording against Carter (1963) or Rogers (1987),
  or replace with a 1931 primary record, before freeze.
- Confirm SRC-SC02 weather-practice wording against 1931 primary
  records; confirm whether any post-editor-note update altered it.
- Re-verify SRC-SC03 wording against the live National Museum page
  (direct fetch returned HTTP 403 this session).
- Confirm the exact October 1958 encounter day from a primary source
  if a day-level cutoff is ever required; until then keep 1958-10.
- Confirm identifier kind (airframe and engine components of VH-UMF)
  against a primary or authority record held outside this case.
- Record the heritage and consultation gate check before any
  real-case progression; desk benchmark only.

## What remains missing or not sourced

- **Trove March 1931 newspaper reporting.** No article-level row is
  included. Direct Trove fetches this session returned HTTP 418 for
  both a March 1931 search page and an April 1931 inquiry article
  surfaced by web search. Nothing is invented to fill this gap: no
  article identifier, page locator, or quotation is recorded here
  from search snippets.
- **NAA RecordSearch material.** A National Archives fact-sheet fetch
  aborted this session; no NAA row is included.
- **1931 primary records** (weather logs, inquiry transcript,
  departure records): not retrieved; all three rows remain
  provisional modern summaries until a human replaces or confirms
  them.
- **Exact October 1958 encounter day:** not sourced (see cutoff).

## Deliberate omissions

- `case-config.json` is omitted. The case type would be an
  aviation-loss corridor ranking, but no observation, bearing,
  timing, or distance inputs are sourced at a precision this case can
  honestly state; the corridor framings in the rows conflict and are
  hypotheses (H-001 to H-003), not model inputs. Inventing inputs
  would fabricate a runnable case. Consequence: maturity stops at L2.
- `candidates.csv` is header-only, using the Case 000 header shape.
  No pre-cutoff candidate register was sourced this session, and no
  position fields are populated. Writing candidate rows without
  source rows behind them would invent entries.

## Verification run this session (accessed 2026-12-12)

- Quote verifier, library call `verify_case_quotes` on this
  directory: `rows_checked=3`, `ok=True`, `failures=0`; each of
  SRC-SC01 to SRC-SC03 passed individually.
- Claim lint: `python -m src.claim_lint benchmark/cases/1931-southern-cloud`
  exit 0, no findings in 3 files scanned (claim, hypotheses, README).
- Maturity, `assess_case` on this directory: level 2, `Sourced`.
  Unmet criteria are the L3 items only (no ranked results and no
  case-config, per the omission above).
- Source-table validation, `validate_case` on this directory:
  PASS, 43 checks, 0 errors, 0 warnings.
- Decimal-coordinate scan over this directory (digit-dot-digit
  pattern): no matches. Command and result are reported in the
  commit message trail for this change; no numeric example is
  reproduced here, to keep this file itself clean under that scan.
