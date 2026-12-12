# Case 008 · Synthetic event reconstruction

> **SYNTHETIC - NOT A REAL CLAIM.**
> Every event, actor, source and time in this case is invented to test
> the harness. Nothing here is a real record or a real incident.

## Question

Can the harness reconstruct one chronological timeline from conflicting
synthetic accounts of a dated incident, list every asserted order that
the recorded times contradict, and report a cycle in the asserted order
without deciding which record is wrong?

## The invented records

A fictional harbourmaster's log [S:SRC-E001], a fictional customs
telegram [S:SRC-E002] and a fictional consul despatch [S:SRC-E003]
describe six invented events on 1889-03-04 and 1889-03-05.

## What this case tests

1. ISO datetime parsing, including a date-only entry (midnight) and a
   UTC+11 offset converted to UTC.
2. Per-relation satisfaction checks for `before`, `after` and
   `same_time`.
3. Violation counts per event and chronological ranking.
4. Cycle detection in the strict precedence graph (a 3-event cycle).
5. Deterministic outputs: ranked CSV, timeline markdown and JSON report.

## What this case does not establish

- It says nothing about any real incident, actor or record.
- A cycle shows that the asserted orders cannot all hold; it does not
  say which relation or record is wrong.
- A violated relation is a time contradiction, not a correction.
