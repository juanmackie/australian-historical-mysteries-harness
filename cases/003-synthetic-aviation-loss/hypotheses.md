# Hypotheses · Case 003 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** All candidates and sources are fictional.

Every hypothesis states what evidence would weaken or kill it.

## H-A001 · The near on-route candidate is the lost aircraft

- **hypothesis_id:** H-A001
- **statement:** The fictional debris at `CAND-A001` is wreckage from the
  invented aircraft, which stayed close to its planned route.
- **supporting_sources:** [S:SRC-A001] (the invented route), [S:SRC-A003]
  (the invented candidates).
- **physical_requirements:** The position is inside the fuel endurance range
  and close to the planned route corridor.
- **test_that_could_falsify_it:** An engine or airframe identifier at the
  site tying it to another aircraft, or a corrected last-known position that
  puts the site beyond the endurance range.
- **status:** synthetic-leading

## H-A002 · The aircraft was carried off route and the mid candidate is the wreckage

- **hypothesis_id:** H-A002
- **statement:** Wind carried the aircraft away from its planned route, so
  the wreckage lies at the off-route `CAND-A002` position.
- **supporting_sources:** [S:SRC-A003] (the invented candidates).
- **contradicting_sources:** The v1 model does not simulate wind or drift;
  the off-route distance is penalised by the corridor term only.
- **physical_requirements:** A wind field strong enough to move the aircraft
  about 55 km sideways within the flight time.
- **test_that_could_falsify_it:** A dated weather record for the invented
  flight that shows no wind capable of a 55 km lateral offset, or an
  identified prop or engine part at the site.
- **status:** synthetic-alternative

## H-A003 · The far candidate is the wreckage

- **hypothesis_id:** H-A003
- **statement:** The wreckage lies at `CAND-A003`, far beyond the planned route.
- **supporting_sources:** [S:SRC-A003] (the invented candidates).
- **contradicting_sources:** The position is 460.0 km from the last known
  position, beyond the invented 420.0 km maximum range.
- **physical_requirements:** Extra fuel, a refuelling stop, or a wrong
  endurance figure.
- **test_that_could_falsify_it:** A documented fuel load that exceeds the
  invented endurance, or an identifier at the site.
- **status:** synthetic-rejected
