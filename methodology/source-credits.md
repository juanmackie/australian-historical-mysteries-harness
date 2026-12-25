# Source credits

This repository bundles no upstream code and no real archival data. It reuses
methods and names the sources below.

## Upstream method credit

- **Vetamore** by Rohan Philip (<https://github.com/byrohan/Vetamore>). The
  bearing-and-distance reconstruction method, the magnetic-declination
  correction, the multi-mode position comparison, and the candidate-distance
  ranking inspired this harness. The repository has no licence file; no code,
  prose, figures or results were copied. See `references/upstream-audit.md`.
- **historical-findings-r1** by Rohan Philip
  (<https://github.com/byrohan/historical-findings-r1>). The case structure
  (claim, research trail, evidence files, reproduction code, source credits,
  limits) and the independent verifier idea inspired this harness. The
  repository has no licence file; no code, prose or evidence was copied.
- **IGRF-14** (International Geomagnetic Reference Field, IAGA), evaluated with
  **ppigrf** 2.2.0 (MIT) as a research step: dated declination values for 1900,
  1910 and 1917, recorded with their checks in `methodology/vedamore-control.md`
  and `methodology/mahogany-locus-control.md`. No coefficients or library are
  bundled and no runtime dependency is added.
- **OpenStreetMap** contributors (<https://www.openstreetmap.org/copyright>), via
  the Nominatim search service: the place coordinates used by
  `methodology/mahogany-locus-control.md`. Data © OpenStreetMap contributors,
  available under the ODbL 1.0. Queried 2026-12-13; no OSM dataset or tiles are
  bundled, only the few place coordinates recorded in the control scripts.
- **X profile** <https://x.com/byrohanphilip>. Used to identify the author of
  the two repositories, and to record one public claim about the upstream
  method. The profile page was not accessible without authentication; the post
  was read through X's public embed endpoint and is paraphrased, not quoted, in
  `references/upstream-audit.md`.

## Regional data sources: Australia (first set)

These are the sources a real case would use. No data from them is included in
this repository. The verified entry points are catalogued with URLs and access
notes in `references/source-register.md`.

- **Trove**, National Library of Australia: <https://trove.nla.gov.au/>.
  Digitised newspapers and archives. API key required for programmatic access.
- **Australian National Maritime Museum** shipwreck register:
  <https://www.sea.museum/>.
- **State heritage registers:**
  - New South Wales: <https://www.environment.nsw.gov.au/>
  - Victoria: <https://www.heritage.vic.gov.au/>
  - Western Australia: <https://www.wa.gov.au/organisation/department-of-planning-lands-and-heritage>
  - Queensland: <https://www.des.qld.gov.au/>
  - South Australia: <https://www.environment.sa.gov.au/>
  - Tasmania: <https://www.thelist.tas.gov.au/>
- **AusSeabed**, coordinated by Geoscience Australia:
  <https://www.ausseabed.gov.au/>.
- **Bureau of Meteorology**: <https://www.bom.gov.au/>.
- **20th Century Reanalysis**: <https://psl.noaa.gov/data/gridded/data.20thC_ReanV3.html>.
- **ERA5**: <https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels>.
- **International Geomagnetic Reference Field (IGRF)**, NOAA NCEI:
  <https://www.ncei.noaa.gov/products/international-geomagnetic-reference-field>.
- **gufm1 historical geomagnetic model**: Jackson, Jonkers and Walker (2000),
  "Four centuries of geomagnetic secular variation from historical records",
  Philosophical Transactions of the Royal Society A, 358, 957-990. The
  coefficient file is not bundled.
- **Underwater cultural heritage guidance**: <https://www.dcceew.gov.au/> and
  <https://www.legislation.gov.au/>.
- **AIATSIS** research ethics: <https://aiatsis.gov.au/>.
- **CARE Principles for Indigenous Data Governance**:
  <https://www.gida-global.org/care>.

## Third-party material referenced in the upstream audit

- INFOMAR sonar and survey data (Geological Survey Ireland and Marine
  Institute), CC BY 4.0.
- UK Hydrographic Office information, Open Government Licence v3.0.
- Archimedes Palimpsest XML, CC BY 3.0.
- PLOS Stonehenge figure, CC BY 4.0.

None of this material is redistributed here.

## Software

The harness uses the Python standard library. The reference run used Python
3.13. No third-party Python package is required.

- **RustScrapling** (<https://github.com/iiinno/RustScrapling>, BSD-3-Clause)
  v0.2.0 release binaries are vendored (extracted, with `LICENSE`,
  `NOTICE`, `THIRD_PARTY_LICENSES.md` and `SBOM.cdx.json`) under
  `tools/rustscrapling/` for the `src/connectors/rustscrapling.py` lane
  (the default web lane; JS-rendered or blocked pages and bounded
  research queries). No upstream code is copied into the Python tree;
  the lane targets its documented v0.2.0 CLI JSON contract
  (`schema_version: 1`) and verifies the vendored binary against
  `tools/rustscrapling/manifest.json` in `doctor`.
