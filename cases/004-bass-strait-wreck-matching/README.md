# Case 004 · Bass Strait register-loss matching

**Status: L1 Scoped only (machine-computed).** This is the first real pilot
case, scoped to maturity L1. It has no sources, no candidates, no model, no
results and no sceptic report. No wreck identity is claimed. A match would be a
search-priority hypothesis, not a discovery.

## Question

Within the Bass Strait sector from Cape Otway to Wilsons Promontory, seaward to
40°S, can each register loss entry that has no known site be matched to at most
one later-surveyed unidentified site, and can every other surveyed site be
excluded by loss date, vessel type, tonnage, or a reported bearing and distance
from a named headland?

The full scope, bounds and heritage gate are in `claim.md`. The matching-method
hypotheses are in `hypotheses.md`.

## Files

| file | contents |
| --- | --- |
| `claim.md` | narrowest testable question, provisional bounds, heritage gate |
| `hypotheses.md` | H-001 to H-004 on coverage, discrimination, field independence and site identity |
| `assumptions-log.md` | scope decisions and `TBD` modelling assumptions |
| `sources.csv` | header only; no source has been read yet |
| `candidates.csv` | header only; no register entry has been imported yet |
| `research-trail.md` | scoping decisions, register entry points fetched on 2026-12-12, next retrieval list |
| `README.md` | this status page |

There is deliberately no `case-config.json` (no numeric inputs yet) and no
`verification/sceptic-report.md` (L4 is not claimed).

## Next steps (in order)

Human prerequisites:

- [ ] Obtain register exports and their access/licence terms: Heritage
      Victoria shipwrecks, AUCHD, and the NSW maritime heritage database if the
      sector moves. Keep raw files under `cache/` or `raw/`.
- [ ] Supply a `TROVE_API_KEY` in the environment or `.env` for live Trove API
      searches. Web reading may be used meanwhile.

Agent or human work:

- [ ] Count register coverage by year and type inside the sector; fix or move
      the 1850-1914 window and the 50+ gross ton bound.
- [ ] Choose one bounded loss/site pair: a loss report naming a headland with a
      bearing and distance, and one surveyed unidentified site.
- [ ] Retrieve the loss report (Trove or register), record a verbatim quote and
      locator, and look for an independent second version.
- [ ] Establish the bearing convention, distance unit, declination source and
      uncertainty sector.
- [ ] Add source rows, then candidate rows, then `case-config.json`.
- [ ] Run the case, then the Sceptic pass, then verification.

## Heritage and privacy

Wrecks in the window may be protected under the Underwater Cultural Heritage
Act 2018. Do not approach, map in detail, or publish positions of war graves or
sites with human remains. Precise coordinates stay only in a gitignored private
file and are referred to the heritage authority before any public release. If
Aboriginal or Torres Strait Islander cultural heritage, language, songlines,
sacred sites, human remains, or Indigenous data enter the scope, stop beyond
public bibliographic scoping and consult the Traditional Owners or custodians
and the relevant authority. No salvage, dive, or site-access work is in scope.

## Notes

- `CASEBOOK.md` has no row for this case yet. The file is outside this task's
  allowed file scope, so the row is left for the integrating agent.
- The register entry points checked on 2026-12-12 and their fetch results
  (including HTTP 403/418 blocks) are recorded in `research-trail.md`.
