# Reproducing Case 000

Case 000 is synthetic. Every vessel, place and coordinate is invented. The
purpose is to prove that the pipeline runs from committed inputs.

The harness uses the Python standard library only. No network access is
needed.

## 1. Enter the repository

```sh
cd australian-historical-mysteries-harness   # or the directory you cloned into
```

## 2. Create a virtual environment

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

`requirements.txt` has no third-party packages. The install step only confirms
that.

If `venv` reports that `ensurepip` is unavailable, install the `python3-venv`
package or use `virtualenv .venv`. You can also skip the virtual environment
because there are no dependencies.

Python 3.10 or later is required. The reference run used Python 3.13.

## 3. Run the tests

```sh
python -m unittest discover -s tests -v
```

Expected result: every test passes (`OK`). The suite covers navigation,
scoring, drift, source validation, coordinate redaction, and the connectors.

## 4. Run the synthetic case

```sh
python -m src.run 000-synthetic-test-case
```

The runner:

1. validates `sources.csv` against the citations and local SHA-256 hashes;
2. reconstructs the position from the invented bearing, distance and
   declination;
3. scores the five invented candidates and writes a ranked table;
4. integrates the invented wind/current series and runs the sensitivity cases;
5. writes public-safe CSV, JSON, GeoJSON and an SVG map.

Use `--output-dir /tmp/case000` to write elsewhere.

## 5. Verify

```sh
python methodology/verify.py
python methodology/vedamore_control.py
python methodology/mahogany_locus_control.py
```

Expected final verifier line: `PASS: <n> checks passed, 0 failed`. Both controls
exit 0 and print their result; each note quotes that output, and a test fails if
a note drifts from its command.

The verifier re-runs every runnable case into a temporary directory, compares
every published output, resolves every `[S:id]` citation, checks each evidence
hash, and scans public outputs for precise coordinate fields. The controls are
method checks: they reconstruct a real report and report what the result can and
cannot show.

## Expected Case 000 values

These come from the invented inputs. They are not historical findings.

| item | value |
| --- | --- |
| True bearing | 253.5° (245° compass + 8.5° east declination) |
| Reconstructed centre (public) | -33.08, 150.66 |
| Uncertainty radius | about 4.13 km |
| Rank 1 | `SYN-CAND-01`, total 83.58 |
| Rank 2 | `SYN-CAND-03`, total 71.19 |
| Eliminated | `SYN-CAND-04` (register date 1913 postdates the 1911 loss) |
| Drift endpoint (public) | -33.05, 150.97 |
| Sensitivity endpoint spread | about 10.49 km |

## Inspecting the outputs

- `cases/000-synthetic-test-case/results/ranked.csv`: the table with every
  score component and contradiction.
- `results/reconstruction.json`: the corrected bearing, public centre, radius
  and declination provenance.
- `results/public_candidates.geojson` and `uncertainty_area.geojson`: public
  map layers.
- `results/drift_track.csv`, `drift_sensitivity.csv`,
  `drift_positions.geojson`: the drift interface.
- `figures/case000_map.svg`: the map. Open it in a browser.

## If an evidence file changes

Recompute its hash and update `sources.csv`:

```sh
sha256sum cases/000-synthetic-test-case/evidence/report-1911-06-15.txt
```

Then run the verifier again. A hash mismatch is a failure, not a warning.

## Troubleshooting

- **Import error:** run commands from the repository root.
- **`ModuleNotFoundError: src`:** the case runner adds the root to `sys.path`;
  if you import modules yourself, add the root as well.
- **SVG looks crowded:** the map is a schematic, not a chart. Read the labels
  together with `ranked.csv`.
