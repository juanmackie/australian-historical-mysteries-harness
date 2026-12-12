# Research trail · Case 004 (Bass Strait matching, scoping)

> **SCOPING RECORD.** No register entry was opened, no vessel was checked, and
> no candidate was named. No source row was added. A register URL is a lead,
> not a source.

## Scoping decisions

1. Direction A from `CASEBOOK.md` (Bass Strait / coastal NSW wreck matching)
   was chosen because it is the recommended pilot and has the highest
   boundedness and falsifiability scores.
2. Bass Strait was chosen over coastal NSW because the Heritage Victoria
   shipwreck list was fetched and shows a large, publicly indexed set for
   Victorian waters. Coastal NSW remains a fallback if the Victorian export is
   thin.
3. The sector was bounded to Cape Otway-Wilsons Promontory, seaward to 40°S,
   so that the search area is finite. The fetched list has more than 100
   location values that name Bass Strait, so the sector is represented. That
   count also includes out-of-sector and scuttling entries, so it is not
   sector coverage. It is still too wide: the next step must reduce it to
   one loss/site pair.
4. The 1850-1914 window and the 50+ gross ton merchant type bound are
   provisional. The fetched list gives name and location only, with no
   per-entry dates or tonnage, so these bounds cannot yet be justified from
   coverage. They must be measured against the export.
5. No `case-config.json` was written because there are no numeric inputs. No
   sceptic report was written because L4 is not claimed.

## Register entry points checked this session (accessed 2026-12-12)

Only facts returned by a fetch are recorded. A search snippet is labelled as
such. No entry fields, vessel names or coordinates were taken from these
pages.

1. **ARHV (Australian Register of Historic Vessels).**
   `https://www.sea.museum/en/collections/arhv` was fetched. It says the ARHV
   is managed by the Australian National Maritime Museum with the Sydney
   Heritage Fleet, features over 800 historic vessels, and that a search
   returns geographical location, type or class, and era. `https://arhv.sea.museum/en/about`
   returned HTTP 403 to this session's fetcher, so the register search
   interface itself was not inspected.
2. **Heritage Victoria shipwreck list.**
   `http://vhd.heritage.vic.gov.au/vhd/heritage_shipwrecks` was fetched. The
   page says "Shipwreck List as of 12/12/2026 - 778 shipwrecks in total".
   Entries link to `http://vhd.heritage.vic.gov.au/shipwrecks/heritage/<id>`.
   The string "Bass Strait" occurs in more than 100 location values. The
   fetched text gives name and location only.
3. **AUCHD (Australasian Underwater Cultural Heritage Database).**
   `https://www.dcceew.gov.au/parks-heritage/heritage/underwater-heritage/auchd`
   was returned by web search on 2026-12-12, not by a direct fetch. The search
   result says the AUCHD contains historical and environmental information
   about shipwrecks, sunken aircraft and other underwater heritage across
   Oceania and Southeast Asia, and is a register of protected underwater
   cultural heritage. It also showed "Last updated: 25 November 2026" and a
   maintenance notice for 11-13 December 2026. A direct fetch in this
   session returned HTTP 403, so the database was not opened; the source
   register records HTTP 200 for an earlier fetcher run the same day, so
   AUCHD web access is treated as unverified/blocked pending the export
   itself.
4. **NSW maritime heritage database.**
   `https://www.environment.nsw.gov.au/topics/heritage/maritime-permits-notifications-database/maritime-heritage-database`
   was fetched. It says the database covers shipwrecks, submerged aircraft,
   and other maritime and underwater cultural heritage sites and relics in
   New South Wales, was updated 19 June 2024, and embeds
   `https://apps.environment.nsw.gov.au/dpcmaritimeheritageapp/websitesearch.aspx`.
5. **Trove.** `https://trove.nla.gov.au/` returned HTTP 418 to this session's
   fetcher, so it is not verified as an entry point here. The Trove API key is
   a human-supplied prerequisite for live API use; web reading may be used
   meanwhile.

## Heritage check

None of the fetched register pages tied the scoped sector itself to Aboriginal
or Torres Strait Islander heritage sites or human remains. A web search
snippet for the AUCHD map search lists an "Indigenous heritage sites" category
and a "Memorials and graves" category (snippet only; the page was not
fetched). Sites in those categories are outside the candidate set. If one
enters scope, stop beyond public bibliographic scoping and consult the
Traditional Owners or custodians and the relevant authority.

## What must be retrieved next, in order

1. Register exports with access and licence notes (Heritage Victoria, AUCHD,
   and NSW if the sector moves): year, type, tonnage, area, position fields.
   Keep raw downloads under `cache/` or `raw/`, never the tracked tree.
2. A coverage count by year and type inside the sector, to fix or move the
   1850-1914 window and the 50+ ton bound.
3. One bounded loss/site pair: a loss report that names a headland with a
   bearing and distance, and one surveyed unidentified site in the sector.
4. The loss report itself from Trove or the register, with a verbatim quote
   and locator, plus an independent second version if one exists.
5. A dated declination source, a stated bearing convention, a distance unit,
   and an uncertainty sector.
6. Only then: source rows, candidate rows, `case-config.json`, a run, a
   Sceptic pass, and verification.

## What was not searched

- Trove newspaper content.
- No register entry was opened and no entry fields were read.
- No surveyed-site list was obtained.
- No coordinates were recorded.
