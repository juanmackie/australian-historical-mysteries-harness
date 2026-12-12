# Assumptions log · Case 006 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** All photographs, notes and years are invented.

Each assumption records its value, why it is needed, and whether the result
is sensitive to it.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-D01 | Constraint years are exact | integer years | The notes give single years, not ranges | A fuzzy year would widen or empty every interval it touches |
| A-D02 | Constraints are independent | each row applied on its own | One source can state several rows | A single wrong source can empty an interval; the report shows each row in order |
| A-D03 | Conflict rule | a TPQ after the running end, or a TAQ before the running start, is a contradiction | Makes "conflict" checkable while the interval is still non-empty | A different rule would list more or fewer rows for the infeasible item |
| A-D04 | Default range | 1860 to 1900 | Only PHOTO-D has no claimed years | PHOTO-D's width is set by it |
| A-D05 | Claimed range semantics | inclusive years | The CSV columns are years, not timestamps | An exclusive convention would shift every width by one |
| A-D06 | Item source ids | copied verbatim into the ranked table | The table shows which rows to check | It does not merge constraint sources |
| A-D07 | Public precision | 2 decimal places | This type publishes no coordinates | Nothing to round; the report is still checked by `assert_public_safe` |
| A-D08 | No figure | This type has no coordinates | A map would add nothing; `FIGURE_BY_TYPE` in the verifier excludes it | None |

## Open assumptions to test in a real case

- Whether a terminus post quem from one record and a terminus ante quem
  from another should be treated as independent.
- Whether a fuzzy year range needs a richer constraint model than one
  integer.
- Whether an empty interval is a source error or two different objects.
