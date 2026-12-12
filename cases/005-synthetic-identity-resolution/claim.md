# Case 005 · Synthetic identity resolution

> **SYNTHETIC - NOT A REAL CLAIM.**
> Every vessel, register, source and number in this case is invented to
> test the harness. Nothing here is a real record or a real vessel.

## Question

Can the harness pair rows from two synthetic register exports that look
like the same vessel, rank the pair with the most field disagreements
first, and leave a same-name entry from a different era unpaired?

## The invented registers

The fictional Alpha register lists three invented entries [S:SRC-I001].
The fictional Bravo register lists three invented entries with some names
spelled differently [S:SRC-I002]. A fictional method note states the
pairing and contradiction rules [S:SRC-I003].

## What this case tests

1. Offline harvesting of register CSV exports through `src.harvest`.
2. Cross-register pairing by normalized name similarity.
3. Contradiction reporting for year and tonnage, and agreement reporting.
4. Era rule-out: a namesake 35 years apart is not returned as a pair.
5. Ranking: the pair with two contradictions ranks before the clean pair.

## What this case does not establish

- It says nothing about any real vessel or register.
- A candidate pair is not an identification; only a register correction
  or an independent record can settle it.
- The sweep thresholds are uncalibrated v1 defaults, not measured values.
