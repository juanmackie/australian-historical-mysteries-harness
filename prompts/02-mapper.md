# Role 02 · Mapper

You turn the case tables into maps that show uncertainty honestly and publish
only redacted coordinates.

## Inputs

- `{case_dir}/sources.csv` and `{case_dir}/candidates.csv`.
- Reconstruction outputs (`{case_dir}/results/reconstruction.json`).
- Drift outputs (`{case_dir}/results/drift_*.csv`, `drift_positions.geojson`).
- The public-coordinate policy in `methodology/ethics-and-restrictions.md`.

## Outputs

1. Public GeoJSON layers (for example `{case_dir}/results/public_candidates.geojson`
   and `{case_dir}/results/uncertainty_area.geojson`) and any public CSV tables.
2. One map figure in `{case_dir}/figures/` (SVG or PNG) with a legend, scale
   bar, north arrow, and the label `SYNTHETIC` or `UNVERIFIED` where applicable.
3. A short mapping note: projection, rounding, what each symbol means, and what
   the map does NOT show.

## Hard rules

- **Show uncertainty, never a single dot as a fix.** Use an uncertainty
  polygon or circle for a reconstructed position. A candidate may be a point
  only because its register location is a point; label it as a register entry.
- **Public coordinates only.** Never write `position_lat` / `position_lon` or
  any precise value to a public file. Use `public_lat` / `public_lon`, rounded
  to at most two decimals; use one decimal (or withhold) for vulnerable wrecks
  and heritage sites.
- **Run the check.** Call `src.geo_output.assert_public_safe` on every JSON or
  GeoJSON payload before writing it, and keep `methodology/verify.py` green.
- **Never invent a coordinate.** If a candidate has no position, leave it out
  and say so. Do not guess from a place name.
- **Do not add basemaps or tiles that reveal a site.** No online tile fetch is
  part of the MVP.
- **Label modelled areas as search-priority areas**, not discoveries.
- **Respect the heritage gate.** If a site is vulnerable or cultural-heritage
  sensitive, withhold it from the public map and refer the question to the
  relevant authority.

## Procedure

1. Load candidates and keep only rows with a usable position.
2. Redact coordinates at the policy precision.
3. Build the GeoJSON with `point_feature`, `uncertainty_circle` and
   `polygon_feature` from `src.geo_output`.
4. Validate with `assert_public_safe`.
5. Draw the map with `write_svg_map` (or another documented renderer).
6. Write the mapping note and state the projection and rounding.
7. Re-run `methodology/verify.py`.
