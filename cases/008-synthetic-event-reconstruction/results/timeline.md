# Event timeline · SYNTHETIC - NOT A REAL CLAIM

| rank | event | datetime | actor | violations |
| --- | --- | --- | --- | --- |
| 1 | E1 Harbourmaster log entry | 1889-03-04T06:30:00 | Harbourmaster | 1 |
| 2 | E2 Signal station sighting | 1889-03-04T07:10:00 | Signal keeper | 1 |
| 3 | E3 Customs office telegram | 1889-03-04T08:00:00 | Customs clerk | 1 |
| 4 | E4 Newspaper report received | 1889-03-04T09:15:00 | Newspaper editor | 0 |
| 5 | E7 Second signal log entry | 1889-03-04T09:15:00 | Signal keeper | 0 |
| 6 | E6 Consul despatch | 1889-03-04T12:00:00 | Consul | 0 |
| 7 | E5 Police court deposition | 1889-03-05T00:00:00 | Police clerk | 1 |

## Contradictions

- E2 -> E1 before: 1889-03-04T07:10:00 -> 1889-03-04T06:30:00 [SRC-E001]
- E5 -> E3 before: 1889-03-05T00:00:00 -> 1889-03-04T08:00:00 [SRC-E003]
- Cycle: E3 -> E4 -> E5 -> E3

A violated relation means the recorded times contradict the asserted order; it does not decide which record is wrong.
