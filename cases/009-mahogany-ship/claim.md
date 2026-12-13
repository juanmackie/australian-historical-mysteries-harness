# Case 009 · The Mahogany Ship

> **DOCUMENTARY DATING ONLY. No site is known and no wreck has been found.** This
> case puts date bounds on the finds and the accounts that make up the record. It
> does not locate, name or identify any vessel. A surviving identity is a search
> priority, not a discovery. Nothing here authorises fieldwork, subsurface survey,
> diving or any disturbance of a site.

## Narrowest testable question

**Q1 (model).** For each reported find or witness account in the Mahogany Ship
record, what date interval do the cited records allow, and does any interval
require an origin earlier than European settlement of the district, which the
records place with whalers in about 1828 [S:SRC-MS01]?

**Q2 (prose).** Given those intervals and the reported descriptions, which
candidate identities for the reported wreck or wrecks are excluded, and which
remain open?

The two questions are kept apart on purpose. Q1 is arithmetic over cited years and
is computed by `src.run`. Q2 is judgement over descriptions, materials and
geography; it is carried in `hypotheses.md` and attacked in
`verification/sceptic-report.md`.

## Why Q2 is not computed

There is no site and no candidate position to rank. The record offers no
bearing-and-distance fix that a wreck-matching run could use: the accounts give an
environment (in the sea, on the beach, high in the dunes), named localities
(Levys Point, Sandfly Rise, Gorman's Lane, Dennington), one distance worded as
"about two miles on the Belfast side of Warrnambool" [S:SRC-PG47], and line-of-sight
descriptions that name landmarks rather than angles. Inventing a bearing or a
coordinate to make the ranking machinery run would manufacture the very number the
case is testing for. It is not done here.

The `dating-provenance` run is therefore a **filter**, not an answer. Its `rank`
column orders items by the width of the surviving interval, which is its documented
meaning: the narrowest interval leaves the least search to do. A narrow interval is
not stronger evidence, and rank is not a verdict.

The one distance in the record has since been converted into a sector with the
reported bearing-and-distance method, recorded in
`methodology/mahogany-locus-control.md`: two statute miles from Warrnambool
towards Belfast, using the modern coast direction as a stated stand-in with ±10°,
puts the 1847 wreck about 1.7 km west of Levys Point with a 1.4 km radius. That is
a stretch of coast, not a site, and it is not a fix. The geomagnetic step of that
method does not apply: no account gives a compass bearing, and IGRF starts in 1900.

## Scope

- **Area.** The dune belt and beach between Levys Point and Gorman's Road (formerly
  Lane), south of Tower Hill and west of Warrnambool, Victoria [S:SRC-MS01]; plus
  the Portland and Port Fairy wrecks that the literature has implicated, which are
  compared and not searched.
- **Period.** 1522 to 2000: the earliest wreck origin proposed in the literature to
  the year the last reported timber was excavated.
- **Records.** One conference paper read in full and cited by page (`SRC-MS01` to
  `SRC-MS11`); one online research article by a local historian (`SRC-JF01`,
  `SRC-JF02`); and one tertiary article paragraph that quotes a newspaper column and
  a surveyor's journal (`SRC-PG47`, `SRC-TY41`). No primary manuscript, register or
  newspaper scan was read. See `research-trail.md` for what that excludes.

## What would count as progress

- A cited date interval for every reported find and account that can be dated at
  all, with the undatable ones named as undatable rather than given a plausible
  number.
- A provable inconsistency in a witness account, shown from that witness's own
  record and from an independent researcher's dating.
- A candidate identity that survives both the date filter and the material
  descriptions, or a demonstration that none does.
- A statement of what single find would settle the question.

## What this case will not do

- It will not treat an interval as a date, or a rank as an identity.
- It will not treat the 1522 Portuguese, 1595 Spanish or 1421 Chinese claims as
  evidence. They are claims under test [S:SRC-MS08].
- It will not publish a search position that no source gives.
- It will not use the reported timber identifications as proof of a wreck: the
  provenance of every alleged piece is uncertain, as the paper itself states
  [S:SRC-MS04].
- It will not conduct fieldwork, disturb sand, dive, or approach any site.

## Heritage gate

Tower Hill and the Warrnambool coast are Peek Whurrong country. This case is
documentary: it reads published records about a reported European wreck. It does
not enter Aboriginal cultural heritage, language, songlines, sacred sites, human
remains or Indigenous data, and it excludes from scope the claim that Indigenous
oral tradition preserves a memory of the wreck, which appears in one of the
published theories. If such material, or any site work, enters the scope, work
stops beyond public bibliographic scoping and the case is marked for consultation
with the Traditional Owners or custodians and the relevant authority.

A vessel lost before 1949 is protected under the Underwater Cultural Heritage Act
2018. See `methodology/ethics-and-restrictions.md`.
