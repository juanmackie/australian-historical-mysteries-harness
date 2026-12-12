# Assumptions log · Case 001 (template)

> **NOT YET INVESTIGATED.**

Record every modelling assumption with its value, reason, and sensitivity. Do
not fill this in with guesses. Real values come from sources.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-001 | Earth model | spherical great circle | harness default | to be assessed |
| A-002 | Reported bearing convention | TBD | must be established from the report wording | to be assessed |
| A-003 | Distance unit | TBD | nautical or statute miles must be justified | to be assessed |
| A-004 | Declination at loss date | TBD, sourced | never guess a magnetic value | to be assessed |
| A-005 | Register position datum | TBD | chart datum and rounding can shift a position | to be assessed |
| A-006 | Scoring weights | harness defaults | policy, not truth | must be tested for rank stability |
| A-007 | Drift leeway | TBD | object-dependent | to be assessed if drift is used |

## Rules

- A source id is required for every real value.
- If a value is unknown, write `TBD`, not a plausible number.
- If a parameter is tuned to fit a candidate, record it and show the result
  without the tuning.
