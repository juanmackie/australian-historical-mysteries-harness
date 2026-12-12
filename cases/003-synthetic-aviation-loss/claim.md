# Case 003 · Synthetic aviation loss

> **SYNTHETIC - NOT A REAL CLAIM.**
> Every aircraft, place, person, institution, source and coordinate in this
> case is invented to test the harness. Nothing here is a real aircraft, a
> real archive record, or a real historical event.

## Question

Can the harness score invented candidate positions for a lost aircraft on a
known planned route, using a route corridor, a fuel endurance range and an
along-track term, and rank them in a way another person can reproduce?

## The invented inputs

The fictional service was planned from Cape Invented to Port Fictitious on
2 April 1931, with a last known report at the fictional position 34.20 S
150.80 E at 06:15 [S:SRC-A001]. The imaginary aircraft had a cruise speed,
fuel endurance and corridor width [S:SRC-A002]. Three fictional debris
candidates were recorded [S:SRC-A003].

## What this case tests

1. Route-corridor geometry: cross-track distance from the planned route,
   along-track fraction and overshoot.
2. Fuel endurance elimination: a candidate farther from the last known
   position than the maximum range is ranked after every feasible candidate.
3. The generic `aviation-loss` type plugin discharging through
   `python -m src.run` with default title and figure keys.
4. Candidate-coordinate clamping to `min(candidate_decimals,
   model_decimals)` in CSV and JSON output.

## What this case does not establish

- It says nothing about any real aircraft or loss.
- The ranking is a property of the invented placement and this straight-line
  model, not evidence about any real event.
- Wind, drift and dead reckoning are not modelled in v1.
