# Case 007 · Synthetic overland expedition

> **SYNTHETIC - NOT A REAL CLAIM.**
> Every expedition, place, person, institution, source and coordinate in this
> case is invented to test the harness. Nothing here is a real expedition, a
> real archive record, or a real historical event.

## Question

Can the harness score invented relic positions for a lost overland party on a
known planned route, using a route corridor, a daily-reach bound and an
along-track term, and rank them in a way another person can reproduce?

## The invented inputs

The fictional party was last seen at the fictional position 25.00 S 135.00 E
on 1 June 1935, on a four-waypoint route to a fictional depot [S:SRC-O001].
The imaginary party could cover 25 km in a day, the fictional search was cut
off on 15 June 1935, and the planned corridor half-width was 25 km
[S:SRC-O002]. Three fictional relics were recorded [S:SRC-O003].

## What this case tests

1. Route-corridor geometry on a multi-segment polyline: perpendicular
   distance, along-track fraction and end overshoot.
2. Daily-reach elimination: a relic farther from the last-known position
   than the party could have walked by its find date ranks after every
   feasible find.
3. The generic `overland-expedition` type plugin discharging through
   `python -m src.run` with default title, weights and figure keys.
4. Find-coordinate clamping to `min(candidate_decimals, model_decimals)`.

## What this case does not establish

- It says nothing about any real expedition or loss.
- The ranking is a property of the invented placement and this
  straight-line model, not evidence about any real event.
- Terrain, water, food, weather, injury and detours are not modelled in v1.
