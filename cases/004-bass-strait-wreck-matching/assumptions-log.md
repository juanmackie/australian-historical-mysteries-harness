# Assumptions log · Case 004 (Bass Strait matching, scoping)

> **SCOPING ONLY.** Values are scope decisions or `TBD`. No real value is
> recorded without a source id. See the rules below the table.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-001 | Sector | Cape Otway to Wilsons Promontory, seaward to 40°S | bounded area; Bass Strait is represented in the fetched Heritage Victoria list | high: the sector is still wide and must be cut to one loss/site pair |
| A-002 | Loss date window | 1850-1914, provisional | pre-First World War; sail-to-steam transition; all losses are 75+ years old | high: coverage unmeasured until a register export is read |
| A-003 | Vessel type and size | merchant sail or steam, 50 gross tons or more, provisional | comparable register fields; excludes small craft and naval vessels | high: may exclude the only documented loss |
| A-004 | Earth model | spherical great circle | harness default | low for short distances |
| A-005 | Reported bearing convention | TBD | must come from the report wording | high |
| A-006 | Distance unit | TBD | nautical or statute miles must be justified from the report | high |
| A-007 | Declination at loss date | TBD, sourced | never guess a magnetic value | high |
| A-008 | Register position datum | TBD | chart datum and rounding can shift a position | high |
| A-009 | Public coordinate precision | 2 decimal places for a search area; 1 decimal place or withheld for a vulnerable wreck | repository redaction rule | required |
| A-010 | War graves and human remains | excluded from scope | do not approach, map in detail, or publish positions | required |
| A-011 | Indigenous heritage | stop rule | if such material enters scope, stop beyond public bibliographic scoping and consult | required |
| A-012 | Site access | no salvage, dive, or disturbance | repository ethics rule | required |
| A-013 | Register field independence | unknown | register fields may be copied between entries | must be tested (H-003) |
| A-014 | Register URL status | a lead, not a source | a source row needs a verbatim quote and locator | required |

## Rules

- A source id is required for every real value.
- If a value is unknown, write `TBD`, not a plausible number.
- If a parameter is tuned to fit a candidate, record it and show the result
  without the tuning.
- Precise coordinates never enter the tracked tree. They belong only in a
  gitignored private file and are referred to the heritage authority before
  any public release.
