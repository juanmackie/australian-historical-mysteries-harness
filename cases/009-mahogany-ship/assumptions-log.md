# Assumptions log · Case 009 (The Mahogany Ship)

> Every value below is a scope decision, a `TBD`, or a value with a source id.
> No real value is recorded without a source.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-001 | Study window | 1522-2000 | 1522 is the earliest wreck origin in the literature; 2000 is the year the last reported timber was excavated | high: a window bound is not a measurement, and it sets the lower bound of every unconstrained interval |
| A-002 | Earliest settlement date | whalers, about 1828 | the records place European occupation from about 1828 [S:SRC-MS01] | medium: the "pre-settlement" reading of the accounts depends on it |
| A-003 | Earliest dated dune sighting | 1843 | earliest dated dune observation in the compiled table [S:SRC-MS10] | high: if the 1836 account is accepted, the bound tightens by seven years and kills the 1840-1841 candidates by date alone |
| A-004 | Donnelly's arrival | 1843 | one researcher's dating, corroborated for 1842 by Donnelly's own 1881 statement [S:SRC-JF01], [S:SRC-JF02] | high: the only contradiction in the run depends on it |
| A-005 | Amphora terminus post quem | 1800 | a 19th-century North African type, thermoluminescence dated to the mid-19th century [S:SRC-MS05] | medium: the type is still made, so only the TL result supports the floor |
| A-006 | White oak origin | not encoded | a Falls of Halladale (1908) cargo is called a "likely source", not a proof [S:SRC-MS06] | high: encoding it would narrow the slab to [1908, 2000] and exclude a caravel reading |
| A-007 | Timber provenance | uncertain for every alleged piece | stated by the paper that reports the identifications [S:SRC-MS04] | high: the material elimination is weaker than its summary |
| A-008 | Identity list | the eight in `candidates.csv` | every identity named in the literature found in this session's sources | medium: an unlisted identity is not excluded by this case |
| A-009 | Coordinate precision | no coordinates are published | no site is known; nothing in this case produces a position | required: none exists to publish |
| A-010 | Site access | none | the repository ethics rule; a protected wreck is not to be approached or mapped | required |
| A-011 | Indigenous heritage | out of scope, gate recorded | the case is documentary and does not enter cultural heritage or Indigenous data | required: any entry into that material stops the case for consultation |
| A-012 | Tertiary sources | labelled as such | the 1847 column and the Tyers entry reach this case through one encyclopaedia paragraph | high: see the sceptic report, S-04 |
| A-013 | Ranking | width order only | the runner's documented meaning: narrowest interval leaves least search | required: rank is not a verdict |
| A-014 | Reference point for the 1847 distance | Warrnambool, OSM administrative centre -38.38262, 142.48142 | the only Warrnambool position available without a historical map | high: the 1847 settlement sat at the Merri mouth, so a different reference moves the sector about 1 km |
| A-015 | Direction of "the Belfast side" | bearing Warrnambool to Port Fairy (Belfast), 269.06 degrees, plus or minus 10 | the record names a place, not a compass bearing | high: the uncertainty is what keeps the sector on the coast rather than out to sea |
| A-016 | Mile unit in 1847 | statute (3.22 km); the nautical reading is computed and reported too | an 1847 Victorian newspaper used statute miles for distances on land | low: the two readings differ by 0.5 km, inside the distance uncertainty |
| A-017 | Declination for 1847 and 1890 | none applied | no compass bearing appears in the record (the 1890 and 1910 accounts are transits), and IGRF starts in 1900 | required: no field value is invented, and GUFM1 would be needed for a pre-1900 bearing |
| A-018 | Sector publication | centre to 2 decimal places, radius published, no site | the radius is 1.4 km, so finer digits would overstate the result | required: see `methodology/mahogany-locus-control.md` |

## Rules

- A source id is required for every real value.
- If a value is unknown, write `TBD`, not a plausible number.
- If a parameter is tuned to fit a candidate, record it and show the result without
  the tuning. A-006 is that case: the Halladale bound was left out.
- No coordinates are recorded because none exists; do not infer one from a
  description.
