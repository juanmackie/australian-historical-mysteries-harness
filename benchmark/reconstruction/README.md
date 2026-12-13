# Reconstruction benchmark

A fixed, synthetic measurement of bearing reconstruction
(`src.vetamore.analyse_reports`). It exists because the technique's accuracy was
asserted in prose and never measured, and because the estimator it reports as
primary was chosen, not compared.

**SYNTHETIC.** Every scenario is generated geometry, not observed history.

## What it measures

```sh
python benchmark/reconstruction/score.py
python benchmark/reconstruction/score.py --json
```

One metric line:

```text
METRIC reconstruction_median_km=<value>
```

Lower is better. The metric is the median great-circle distance from the
generated truth to the estimate the module reports as its **primary** one,
across 60 scenarios and 166 reported observations.

Each scenario places two to four references at a stated bearing and distance
from a true position, then *reports* them as a historical account does:

- bearing rounded to a compass point (32-point 11.25°, or 16-point 22.5°);
- distance rounded to whole miles, nautical or statute;
- bearing written true, or written magnetic with a stated declination.

The report also prints the median error of each estimate mode separately
(midpoint, ray intersection, reciprocal) and the convention-recovery count, so
a change of estimator or of combination-selection can be judged on the same
corpus.

## What it found

- **The midpoint is the best estimator on this corpus** (median 3.57 km), ahead
  of the reciprocal solve (7.60 km) and the ray intersection (7.75 km). Two
  reports with rounded bearings make the tuned solves chase rounding noise;
  the midpoint averages it. The module still reports the midpoint as primary,
  and this number is why.
- **Convention and unit are recoverable in 33 of 60 scenarios** (55%) if the
  best endpoint gap is trusted blindly. The runner-up combination is inside
  1.5× the winning gap in 29 of 60 scenarios, where rounding genuinely cannot
  separate true from magnetic or nautical from statute.
- **Among the 31 decisive scenarios, 22 recover the convention** (71%). The
  module therefore reports `convention_ambiguous` and `gap_margin_ratio`: a
  coin-flip must not read as a finding.

## Limits, stated

- Compass-point rounding is kinder than a real historian's evidence. This
  measures the machinery, not the sea.
- The corpus has no current, no leeway, no transcription error and no wrong
  report; those belong to a case, not to this calibration.
- Recovery is judged against the *generating* convention and unit, so a
  scenario where two conventions genuinely agree is scored as a miss only when
  the module picks the other one — which is why the ambiguity flag matters.

## Rules for using it

Do not edit the corpus or the scorer to lower the metric. `methodology/gate.py`
fails above 4.5 km, so an estimator change cannot quietly make reconstruction
worse.
