# Case 002 · Synthetic drift reconstruction

> **SYNTHETIC - NOT A REAL CLAIM.**
> Every vessel, place, person, institution, source and coordinate in this case
> is invented to test the harness. Nothing here is a real vessel, a real
> archive record, or a real historical event.

## Question

Can the harness drift a generic object from a synthetic last-known position
over a synthetic hourly wind and current series, predict its position at each
of three dated synthetic debris reports, and rank those reports by miss
distance in a way another person can reproduce?

## The invented inputs

The fictional vessel *Palara* is last reported south of the fictional Cape
Invented at 00:00 UTC on 1 March 2024 [S:SRC-D001]. Three fictional observers
report debris at later times and positions in `inputs/sightings.csv`
[S:SRC-D002]. A fictional weather note stands behind the synthetic hourly
wind and current values in `inputs/environment.csv` [S:SRC-D003].

## What this case tests

1. Drift simulation from a configured start position and time to the last
   environment sample.
2. Per-sighting simulation to each sighting time and ranking by miss
   distance, with ties broken by sighting id.
3. The generic `drift-reconstruction` type plugin discharging through
   `python -m src.run` with default title and figure keys.
4. Coordinate rounding in public CSV, JSON and SVG outputs.

## What this case does not establish

- It says nothing about any real vessel or debris field.
- A small miss distance is a property of the invented sighting placement
  and this simple drift setup, not evidence about any real event.
- It does not validate the drift model against observations.
