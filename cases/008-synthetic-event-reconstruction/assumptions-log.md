# Assumptions log · Case 008 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** All events, actors and times are invented.

Each assumption records its value, why it is needed, and whether the
result is sensitive to it.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-E01 | Datetime normalization | `datetime.fromisoformat`; date-only becomes midnight; offsets convert to naive UTC | One clock is needed to compare records from different accounts | The consul despatch sorts at 12:00 UTC, not 23:00 |
| A-E02 | Relation semantics | `before` is strict `<`, `after` strict `>`, `same_time` equality | The plan defines an asserted order, not a fuzzy window | Equality for `before` would hide the E2/E1 contradiction |
| A-E03 | Exact times | Each recorded datetime is treated as exact | The fixture tests mechanics, not transcription error | A one-minute error can create or hide a violation |
| A-E04 | Independent checking | Every relation is checked on its own, even from one source | The harness reports contradictions, it does not adjudicate them | Correlated errors are not detected |
| A-E05 | Cycle membership | Exact SCC membership, one example path per SCC | A cycle is a property of the asserted graph, not of the times | A different path order would change only the example, not the membership |
| A-E06 | Input values | invented events, actors and times | No network access and no real record is available offline | All counts are properties of the invented values |
| A-E07 | Public precision | 2 decimal places | The case is synthetic and publishes no coordinates | Validated for schema consistency only |
| A-E08 | No figure | This type has no coordinates | A map would add nothing; `FIGURE_BY_TYPE` in the verifier excludes it | None |

## Open assumptions to test in a real case

- Whether the account times are on the same clock and timezone.
- Whether a relation cites the source that actually asserts the order.
- Whether a cycle comes from one bad record or from copied records.
