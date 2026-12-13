# Locus control: Case 009 (the Mahogany Ship), 1847 report

Applies the reported bearing-and-distance method to the one account in the
Mahogany Ship record that states a distance, and records why the geomagnetic
step of the method does not apply to this case. It publishes no site and
identifies no wreck.

Run it with `python methodology/mahogany_locus_control.py`. Exit status 0 means
the finding below still holds; exit status 1 means the sector moved and this
note must be rewritten.

## What the method needs, and what Case 009 has

| method input | Case 009 |
| --- | --- |
| A bearing from a named point | No account gives a compass bearing. Two give transits between fixed landmarks, and a transit is declination-free. |
| A distance | One: "about two miles on the Belfast side of Warrnambool", 1847 [S:SRC-PG47] in the case. |
| A dated field model | IGRF covers 1900 onwards. The two bearing-like accounts are 1847 and 1890. |

The method therefore reduces, for this case, to the distance and the direction
the account names. That is what the control computes.

## Inputs

| input | value | source |
| --- | --- | --- |
| The report | a wreck "about two miles on the Belfast side of Warrnambool … thrown completely into the [sand] hummocks", 29 October 1847 | case 009, `SRC-PG47` (quoted through Wikipedia) |
| Warrnambool | -38.38262, 142.48142 | OpenStreetMap via Nominatim, 2026-12-13 (administrative centre) |
| Port Fairy (Belfast) | -38.38551, 142.23667 | same |
| Levys Point | -38.39477, 142.45768 | same (a coastal path, not the point itself) |
| Dennington | -38.35517, 142.43364 | same (administrative centre) |
| Illowa | -38.32823, 142.40218 | same |
| Tower Hill | -38.31737, 142.36106 | same (wildlife reserve) |
| Declination | 1900 +7.09°, 1910 +7.02°; 1890 and 1847 refused by the model | IGRF-14 via ppigrf 2.2.0 (MIT), evaluated 2026-12-13 at Warrnambool |
| Uncertainty | ±10° on the direction, ±0.5 statute mile on the distance | this control's stated allowance, not a source value |

## Why the field step cannot run on this case

1. **There is no compass bearing to correct.** The 1890 account lines up the old
   iron church point with the highest point of Tower Hill; the 1910 account
   lines up the wreck with sandhills west of the Merri River. Both are transits
   between fixed landmarks, so the observed line is fixed by the landmarks'
   true positions. A declination would rotate a heading, not move the line.
2. **The model does not reach the dates.** The tool asks IGRF for 1847 and 1890
   and prints the model's refusal rather than a number. IGRF starts at 1900.
   The historical field model that covers 1590-1990 is GUFM1; it is not
   implemented here and no coefficients are bundled.
3. The 1910 value (+7.02°) is recorded for completeness. No account needs it.

## Result

```text
Case 009 locus control - the 1847 Portland Guardian report
reference point    Warrnambool -38.38262, 142.48142 (OSM administrative centre)
direction taken    Port Fairy (Belfast) -38.38551, 142.23667
bearing used       269.06 deg (Warrnambool to Belfast), +-10
reported distance  about 2 miles, unit not stated; +-0.5 statute miles

unit     reconstructed        radius    Levys Point    Dennington        Illowa    Tower Hill
---------------------------------------------------------------------------------------------
statute    -38.38,   142.44   1.37 km       1.73 km       3.25 km       7.13 km      10.31 km
nautical   -38.38,   142.44   1.45 km       2.08 km       3.15 km       6.90 km       9.98 km

Declination at Warrnambool (IGRF):
  1900-01-01  +7.09 deg
  1910-06-01  +7.02 deg
  1890-04-17  not computable: IGRF starts in 1900
  1847-10-29  not computable: IGRF starts in 1900

RESULT: both unit readings place the 1847 report west of Levys Point (1.73 km away by the statute reading) and east of Illowa (7.13 km away), in the Armstrong Bay stretch.
No compass bearing appears in the record, and IGRF cannot reach 1847, so the field reconstruction adds nothing to this locus.
```

## Reading

- **The 1847 account lands in the Armstrong Bay stretch.** Two statute miles
  from Warrnambool toward Belfast puts the reported wreck about 1.7 km west of
  Levys Point and 3.3 km from Dennington. That is the stretch that later work
  favours: Johns' first area, "near Levy's Point", and the summary's "east of
  Gorman's Road and west of Levy's Point".
- **The unit convention barely moves it.** Reading the mile as nautical instead
  of statute shifts the point 0.5 km west, inside the stated half-mile
  uncertainty. This record cannot discriminate the two.
- **It is a stretch of coast, not a site.** The radius is 1.4 km, and the choice
  of which Warrnambool the 1847 column means (the settlement at the Merri mouth
  or the modern administrative centre) moves the point by about a kilometre.
  Nothing here narrows the search further than the dune belt between Warrnambool
  and Gorman's Lane.
- **The three-area reading cannot be tested this way.** Gorman's Lane, Sandfly
  Rise, the old iron church site and the 1910 sandhills are not in the modern
  gazetteer, so the distance from this sector to those areas cannot be computed.

## What would let the method run properly

1. GUFM1, or a contemporary chart's variation note, if a case ever produces a
   compass bearing before 1900.
2. The primary wording of the 1890 and 1910 transit accounts.
3. Historic plans or parish maps for the demolished iron church and the two
   sandhills.

## Public figure

`cases/009-mahogany-ship/figures/mahogany_sector.svg`, regenerated with
`python methodology/mahogany_sector_map.py`. It uses the repository's map writer
(`src/geo_output.py`), rounds every coordinate to two decimals, and publishes the
sector radius rather than a site. The HTML case report inlines it.

## Limits

- Coordinates are OpenStreetMap centroids and paths, not survey marks.
- The direction is the modern Warrnambool-to-Belfast bearing used as a stand-in
  for "the Belfast side". The ±10° covers the wording, not a measurement.
- A rounded centre and radius are published, not a site. No fieldwork is
  licensed and none is proposed.
