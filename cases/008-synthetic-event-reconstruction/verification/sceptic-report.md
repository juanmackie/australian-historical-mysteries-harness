# Sceptic report · Case 008 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** This pass attacks the invented case to
> test the event-reconstruction workflow. It is not a historical review.

| id | severity | finding | evidence | test that would resolve it |
| --- | --- | --- | --- | --- |
| SE-01 | note | The E2/E1 contradiction exists because the fixture's two times were authored in the wrong order. This checks the comparison, not a real account disagreement. | `results/events_ranked.csv` | Repeat with independently transcribed times. |
| SE-02 | weakens | The 3-event cycle is a property of the asserted relations, not of the recorded times: only one of its three relations is also a time violation. A cycle therefore proves inconsistency of the assertions, not of any one record. | `results/timeline_report.json` | Check each relation against its cited record. |
| SE-03 | weakens | Exact datetimes hide transcription error. A date-only entry becomes midnight, which can make it look earlier than every timed entry on that day. | `inputs/events.csv` | Use date ranges or a sensitivity run. |
| SE-04 | note | The consul despatch is converted from UTC+11 to UTC. A wrong offset would silently move it in the timeline. | `inputs/events.csv` | Compare the offset against a second copy of the despatch. |
| SE-05 | note | A violated relation does not decide which record is wrong. No output of this case corrects any record. | `claim.md` | Obtain an independent dated copy for each disputed event. |
| SE-06 | note | Relations are checked independently, so two relations from one source can both be wrong in the same direction. | `inputs/relations.csv` | Group relations by source and test source reliability. |

## Alternative explanations

- The relation, not the datetime, is the wrong record.
- Two accounts use different clocks or timezones.
- A time is a typo, so a contradiction is not a real disagreement.

None of these alternatives can be resolved with synthetic data. The case
tests that the harness reports them reproducibly; it does not resolve them.
