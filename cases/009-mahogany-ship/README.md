# Case 009 · The Mahogany Ship

**Status: L4 Contested (machine-computed).** Sourced, dated and attacked, with the
machine-checkable ceiling reached. L5 (review-ready) and L6 (resolved) are human
gates and are not claimed. No wreck has been found, located or identified, and no
site is known. Nothing here authorises fieldwork.

## Question

**Q1 (computed).** For each reported find or witness account in the Mahogany Ship
record, what date interval do the cited records allow, and does any interval
require an origin earlier than European settlement of the district, about 1828?

**Q2 (argued).** Given those intervals and the reported descriptions, which
candidate identities for the reported wreck or wrecks are excluded, and which
remain open?

The full scope, the reason Q2 is not computed, and the heritage gate are in
`claim.md`. The falsifiers are in `hypotheses.md`.

## What the run says

`python -m src.run 009-mahogany-ship` ranks five dated items by interval width.
Read the `feasible` column, not the rank.

| item | interval | reading |
| --- | --- | --- |
| Amphora found near Levys Point, 1943 | 1800-1943 | 19th-century North African type; cannot be 16th century |
| Keg and Devot of Havre compass, 1841 wreckage | 1522-1841 | bounded only by the year it was recorded |
| Three alleged wreck timbers (Eucalyptus, Syzygium, Syncarpia) | 1522-1980 | **undated**: the bounds are the case's own study window |
| White oak slab, Sandfly Rise, 2000 | 1522-2000 | **undated**: the Halladale attribution is an assumption, not a bound |
| Donnelly's 1901 account of 1836 | 1901-1843, **infeasible** | contradicts his own 1881 statement and the 1843 arrival dating |

The honest summary: **no recovered find can be dated from the cited records, and
no interval requires a pre-settlement origin.** One witness account is inconsistent
with its own timeline, on one researcher's dating.

The prose answer to Q2, defended and then attacked: the identity consistent with
both the date filter and the material evidence is a vessel built ashore by escaped
convicts after they took the 36-ton schooner *Unity* in 1813; the Portuguese,
Spanish and Chinese readings are excluded by the timbers and by every reported
description, and the later wrecks explain individual flotsam. That remains a
hypothesis with an untested prediction: a standingway or slipway under the dunes.

## Files

| file | contents |
| --- | --- |
| `claim.md` | narrowest testable question, why Q2 is not computed, scope, heritage gate |
| `hypotheses.md` | H-001 to H-006, each with a falsifier and a status |
| `assumptions-log.md` | thirteen scope and modelling assumptions, with sensitivity |
| `research-trail.md` | what was read, what was blocked, the locus geometry, next retrieval order |
| `sources.csv` | 15 rows: a 2005 conference paper by page, a 1999 research article, and two records quoted through an encyclopaedia paragraph |
| `evidence/` | one excerpt per source row, each with a SHA-256 recorded in `sources.csv` |
| `candidates.csv` | the eight candidate identities, with no invented positions |
| `inputs/items.csv` | the five dated items |
| `inputs/constraints.csv` | the five dated constraints |
| `case-config.json` | type `dating-provenance`, study window 1522-2000 |
| `results/` | `dating_ranked.csv`, `dating_ranked.md`, `dating_report.json` |
| `verification/sceptic-report.md` | ten adversarial findings, including why the run's top row is not its best evidence |

## Next steps, in order

Human prerequisites:

- [ ] Supply a `TROVE_API_KEY`, or open the 1847, 1876, 1890 and 1910 newspaper
      columns by hand, so the case's oldest and only distance-bearing record stops
      being quoted at second hand.
- [ ] Obtain the Tyers journal entry for 1841 from the State Library of Victoria.
- [ ] Obtain the timber identification reports and the National Library catalogue
      record for the Archibald pieces.
- [ ] Confirm Donnelly's Port Fairy arrival date from the record behind the 1999
      article.

Agent or human work:

- [ ] Replace `SRC-PG47` and `SRC-TY41` with the primary rows and re-run.
- [ ] Re-run with the 1836 bound (assumption A-003) and record the difference: the
      1840-1841 candidates then fail on date alone.
- [ ] Only when the landmarks, the declination source and the transit wording are
      in hand: model the locus question and give it an uncertainty sector.

## Heritage and privacy

No coordinates are published because none exists. A wreck of this age is protected
under the Underwater Cultural Heritage Act 2018: do not approach, disturb, map in
detail, or dive on any site. Tower Hill and the Warrnambool coast are Peek Whurrong
country; the case is documentary and excludes Indigenous cultural heritage,
songlines, sacred sites, human remains and Indigenous data. If any of that enters
the scope, stop beyond public bibliographic scoping and consult the Traditional
Owners or custodians and the relevant authority. See
`methodology/ethics-and-restrictions.md`.

## Solve loop

```sh
python -m src.agent_driver solve cases/009-mahogany-ship --budget-seconds 1800
```

The deterministic stages will validate the sources, verify every quote against its
excerpt, and run the claim-language lint. The case is at the machine-checkable
ceiling, so the loop's useful work here is the retrieval listed above, not a level
push.
