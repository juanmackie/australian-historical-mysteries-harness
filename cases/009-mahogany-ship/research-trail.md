# Research trail · Case 009 (The Mahogany Ship)

> **RECORD OF RETRIEVAL, NOT OF DISCOVERY.** No site was visited, no sand was
> disturbed, no dive was made, and no wreck was looked for in the field. A page
> that was fetched is a lead; a page that was read and quoted is a source row.

## What was read, and how

| record | route | result |
| --- | --- | --- |
| Johns, "The Mahogany Ship Story: Re-examining the Evidence" (3rd Mahogany Ship Conference, Warrnambool, 2005) | Wayback capture of the author's site, 2010-02-13; PDF text layer extracted with `pdftotext -layout` | read in full, 30 pages; eleven source rows, each with a page locator |
| Fawcett, "The Donnelly Deception and The Mahogany Ship" (1999) | Wayback capture of hotkey.net.au, 2005-11-20 | read as text; two source rows |
| Wikipedia, "Mahogany Ship", oldid 1387920520 (2026-11-26) | MediaWiki API and `action=raw` | one paragraph used, as intermediary for two records, flagged in every affected row |

## What was blocked or not available

- **Trove article pages.** `nla.gov.au/nla.news-article8601191` (the 1890 Argus
  "An Ancient Wreck" column) redirected to the Trove reader and returned a
  JavaScript and login shell with no article text. The 1910 "The Spanish Galleon"
  column and the 1876 Mason letter were not retrievable for the same reason. No
  Trove newspaper text is used in this case.
- **Trove API.** No `TROVE_API_KEY` is present in this environment.
- **Victorian Heritage Database and AUCHD.** Not fetched in this session; no
  register entry is cited.
- **The Port Fairy arrival record, the Tyers journal manuscript, and the
  identification reports behind the timber genera.** Not obtained. Every one of
  them is a named next step.
- **The Flagstaff Hill and South West TAFE collections.** The 2012-era Flagstaff
  Hill page on the Fawcett research now returns a 404; the archived copies that
  were reachable are listed above.

## The locus question, which this case does not compute

Three separate groups of accounts place the reported wreck(s) in three separate
environments, and the compilation puts the three areas near Levys Point, towards
Sandfly Rise, and near Gorman's Lane running south from Tower Hill [S:SRC-MS02].
The record also carries three pieces of geometry:

1. **A distance, once.** "about two miles on the Belfast side of Warrnambool",
   for a vessel of about three hundred tons "thrown completely into the [sand]
   hummocks" [S:SRC-PG47].
2. **A transit, quoted at second hand.** The 1890 Argus sight-bearing attributed
   to Captain Mills lines the wreck with the old iron church point and the highest
   point of Tower Hill. This session could not open the column, so it is not a
   source row and no line is drawn from it.
3. **An offset between two wrecks.** "an older wreck near Levy's Point and a more
   'modern' wreck about two miles further west" [S:SRC-MS02].

Converting any of these into a search sector needs three things this case does not
have: the position of each named landmark from a gazetteer, a dated magnetic
declination for the period, and the primary wording of the transit. Turning
"about two miles on the Belfast side" into a coordinate-bearing fix would be
manufacturing a fix out of a phrase. That is why `src.run` is used only for the
dating question.

## What must be retrieved next, in order

1. The Trove scan of the *Portland Guardian*, 29 October 1847, p. 3: confirm or
   correct the one distance in the record, and replace `SRC-PG47`'s intermediary
   with the column itself.
2. The Tyers journal entry for 1841, to confirm the wreckage, the keg and the
   "Devot of Havre" compass; then `SRC-TY41` becomes a primary row.
3. The 1890 Argus column and the 1910 "The Spanish Galleon" letter, read as text,
   for the transit wording and the Dennington sighting.
4. The identification reports behind the three timber genera, and the National
   Library catalogue record for the Archibald pieces, to test A-007.
5. The Port Fairy arrival record behind the 1843 dating, to test A-004.
6. Only then: landmark positions from a gazetteer, a sourced declination, and a
   locus model with a stated uncertainty sector.

## Heritage check

Nothing read in this session tied the case to Aboriginal or Torres Strait Islander
cultural heritage material, human remains, or a specific site. The case is
documentary and excludes the one published claim that rests on Indigenous oral
tradition (see the sceptic report, S-09). No site work is in scope. A wreck of this
age is protected under the Underwater Cultural Heritage Act 2018.
