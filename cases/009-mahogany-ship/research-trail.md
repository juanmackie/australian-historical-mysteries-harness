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

## The locus question, partly computed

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

The bearing-and-distance method was applied to the one item with a distance, and
the result is recorded in `methodology/mahogany-locus-control.md` (run
`python methodology/mahogany_locus_control.py`):

- Two statute miles from Warrnambool towards Belfast, using the modern coast
direction as a stated stand-in for "the Belfast side" (±10°) and the reported
distance (±0.5 mile), puts the 1847 wreck near -38.38, 142.44: roughly
1.7 km west of Levys Point and 3.3 km from Dennington, with a 1.4 km radius.
- The mile unit barely matters: the nautical reading moves the point 0.5 km west,
inside the stated uncertainty.
- The result is the Armstrong Bay stretch, which is the area later work favours,
but it is a stretch of coast, not a site. The choice of which Warrnambool the
1847 column means moves the point by about a kilometre.

The geomagnetic step of the method does not apply here, for two independent
reasons. No account gives a compass bearing: the 1890 and 1910 accounts are
transits between fixed landmarks, and a transit is fixed by the landmarks'
true positions, so a declination has nothing to correct. And IGRF starts in
1900, so the model refuses 1847 and 1890; the historical field model that covers
them is GUFM1, which is not implemented in this repository.

Three things would still be needed to model the transits: the primary wording of
the 1890 and 1910 accounts, positions for the landmarks they name (the demolished
iron church, the two sandhills, Gorman's Lane, Sandfly Rise), and a pre-1900
field model if a compass bearing ever appears.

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
6. Gazetteer or historic-plan positions for the landmarks the transits name: the
   old iron church point, the two sandhills west of the Merri, Gorman's Lane and
   Sandfly Rise. OpenStreetMap locates Warrnambool, Port Fairy, Levys Point,
   Dennington, Illowa and Tower Hill; the other four are absent from it, so the
   three-area reading cannot be tested until they are located.
7. A pre-1900 field model (GUFM1 covers 1590-1990) or a contemporary chart's
   variation note. This is needed only if a compass bearing turns up: nothing in
   the record has one, which is why the locus control applies no declination.

## Heritage check

Nothing read in this session tied the case to Aboriginal or Torres Strait Islander
cultural heritage material, human remains, or a specific site. The case is
documentary and excludes the one published claim that rests on Indigenous oral
tradition (see the sceptic report, S-09). No site work is in scope. A wreck of this
age is protected under the Underwater Cultural Heritage Act 2018.
