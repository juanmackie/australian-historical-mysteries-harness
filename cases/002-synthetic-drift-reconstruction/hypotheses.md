# Hypotheses · Case 002 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** All sightings and sources are fictional.

Every hypothesis states what evidence would weaken or kill it.

## H-D001 · The near report is the same drifting material

- **hypothesis_id:** H-D001
- **statement:** The near debris report (`SIGHT-D002`) is material that
  drifted from the synthetic last-known position under the configured wind
  and current series.
- **supporting_sources:** [S:SRC-D001] (the invented last-known position),
  [S:SRC-D002] (the invented debris reports).
- **physical_requirements:** The modelled position at the sighting time is
  within a few kilometres of the sighted position, and the offset stays
  inside the spread shown by the sensitivity runs.
- **test_that_could_falsify_it:** A sensitivity run that moves the predicted
  position by tens of kilometres, a corrected sighting time outside the
  environment window, or a marker on the material tying it to a different
  origin.
- **status:** synthetic-leading

## H-D002 · The far report is the same drifting material

- **hypothesis_id:** H-D002
- **statement:** The far debris report (`SIGHT-D003`) is material that
  drifted from the same synthetic last-known position under the same
  configured series.
- **supporting_sources:** [S:SRC-D002] (the invented debris reports).
- **contradicting_sources:** The far sighted position sits tens of
  kilometres from the modelled track (see `results/sightings_ranked.csv`),
  far beyond the sensitivity spread.
- **physical_requirements:** A wind, current or leeway setting within the
  stated ranges would have to carry the material to the far position by
  the sighting time.
- **test_that_could_falsify_it:** A rerun with the recorded environment
  values that keeps every sensitivity endpoint tens of kilometres from
  the far sighted position, or a source correction to its stated time or
  position.
- **status:** synthetic-alternative
