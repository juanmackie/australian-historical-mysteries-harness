# Case 000 · Synthetic test case

> **SYNTHETIC - NOT A REAL CLAIM.**
> Every vessel, place, person, institution, source and coordinate in this case
> is invented to test the harness. Nothing here is a real wreck, a real archive
> record, or a real historical event. The coordinates are arbitrary numbers, not
> a location.

## Question

Can the harness reconstruct a position from a dated bearing-and-distance
report, rank a set of fictional register candidates with a transparent score,
model a short drift with sensitivity runs, and verify all of it from committed
inputs?

## The invented report

On 14 June 1911 the fictional barque *Marrabool* was reported from the
fictional Cape Fictitious as bearing west-south-west, eighteen miles distant
[S:SRC-0001]. The report gives a compass bearing and a distance, but no
position. A fictional almanac gives the local magnetic variation as 8 degrees
30 minutes East [S:SRC-0002].

## The invented candidates

Five fictional register entries are supplied in `candidates.csv`. One
(`SYN-CAND-04`, "Delta") has a register date after the loss and must be
eliminated. One (`SYN-CAND-05`, "Echo") is a small craft with no date, no cargo
and no source id, and must score as unknown rather than as a match.

## What this case tests

1. Magnetic-to-true bearing correction with a dated, sourced declination.
2. Destination calculation and an uncertainty polygon from bearing, distance
   and declination ranges.
3. Candidate ranking by distance, then multi-factor scoring with a visible
   breakdown and contradiction rules.
4. Drift integration from an imported wind/current CSV, with one-at-a-time
   sensitivity runs.
5. Coordinate redaction in public CSV, GeoJSON and SVG outputs.
6. Source validation, citation resolution and SHA-256 checks.
7. A verifier that recomputes the published table from a fresh checkout.

## What this case does not establish

- It says nothing about any real vessel or site.
- It does not validate the drift model against observations.
- It does not test archival retrieval, OCR, or real register data quality.
- A high score for `SYN-CAND-01` is a property of the invented data, not a
  discovery.
