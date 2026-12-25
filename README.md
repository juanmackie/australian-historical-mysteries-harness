<img src="assets/icon.svg" width="64" height="64" alt="">

# Mystery Harness

A reproducible research platform for solving mysteries with archival evidence,
geospatial analysis, and physical reconstruction. It is not limited to one
country or one kind of mystery.

Australia is the first regional source set and the worked example in this
repository. The core modules are place-agnostic: add a regional source register
and a case, and the same pipeline applies.

> **A model output is a search-priority hypothesis, not a confirmed discovery.**
> A reconstructed position, a candidate score, or a drift track does not
> identify a wreck. An identification needs an independent physical or archival
> identifier.
>
> **Case 000 is SYNTHETIC.** Its vessel, place, sources and coordinates are
> invented to test the pipeline. No real wreck has been identified, located or
> solved in this repository.

## What this project is

- A reusable harness for a five-stage investigation: extract dated evidence,
  map it with uncertainty, reconstruct physical conditions, rank candidate
  explanations, and publish a reproducible evidence trail.
- A set of small, documented Python modules with no third-party runtime
  dependencies. The one external tool, the RustScrapling binary, is
  vendored pinned in `tools/rustscrapling/` for all four upstream
  platforms (see below); nothing is downloaded at run time.
- A worked synthetic case (Case 000) that proves the pipeline end-to-end.
- A verified template (Case 001) for the first real pilot, with a casebook
  assessment of three directions.

## What this project is not

- It is not an identification of any real vessel or site.
- It is not a salvage, dive, or site-access tool. It contains no instructions
  to disturb a site.
- It does not make live Trove or weather calls by default. The connectors
  are manual-import tools or explicit stubs that never invent results;
  `trove_client.py` is a Trove API v3 client that only runs with your own
  `TROVE_API_KEY`. The RustScrapling lane runs the vendored pinned binary
  (or an explicit `--binary` / `RUSTSCRAPLING_BIN` override); on an
  unsupported platform without one it fails clearly, and
  `--backend stdlib` is unchanged.
- It is not a validated drift model. The drift module is a transparent
  interface with sensitivity runs.
- It is not legal advice on heritage law.

## Quickstart

Requires Python 3.10 or later. The reference run used Python 3.13.

```sh
cd australian-historical-mysteries-harness
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt      # no third-party packages

python -m unittest discover -s tests -v        # all tests pass
python -m src.run 000-synthetic-test-case
python methodology/verify.py                  # PASS: ... 0 failed
./start.sh                                   # one-click GUI (same as python -m src.gui)
```

If `venv` reports that `ensurepip` is unavailable (some Debian/Ubuntu
installations need the `python3-venv` package), use `virtualenv .venv`, or skip
the virtual environment: there are no dependencies. The quickstart was run on
Python 3.13 with `virtualenv` for this reason.

## Local GUI

```sh
./start.sh                   # http://127.0.0.1:8765
./start.sh --port 9000 --no-browser
```

`start.sh` is the one-click launcher. It uses `.venv/bin/python` when present,
otherwise `$PYTHON` or `python3`. You can also run `python -m src.gui`
directly.

The GUI is a small local web app built from the Python standard library
(`http.server`) with no CDN and no build step. It lets you:

- choose a case;
- run the case, validate sources, run the tests, or run the verifier;
- read the ranked table with its score breakdowns;
- view the public-safe SVG map;
- read the action log.

It binds to `127.0.0.1` only. It does not serve private files, `sources.csv`, or
precise coordinates. Actions are a fixed whitelist, not arbitrary commands.
Tkinter is not required, so the GUI also works over SSH.

The map is written to `cases/000-synthetic-test-case/figures/case000_map.svg`.
Open it in a browser.

## Repository map

```text
/
  README.md
  CASEBOOK.md                 case status and pilot direction assessment
  IMPOSSIBLE.md               failed and solved ambitious checks, with diagnosis
  LICENSE                     MIT
  start.sh                    one-click GUI launcher
  .env.example                Trove key and optional override placeholders
  .gitignore                  secrets, caches, raw downloads, private coordinates
  requirements.txt            no third-party runtime dependencies
  .github/workflows/verify.yml  CI: tests, verifier, benchmark gates
  assets/                     application icon
  methodology/
    reproduction.md           step-by-step Case 000 reproduction
    source-credits.md         upstream and regional source credits
    ethics-and-restrictions.md heritage, Indigenous data, coordinate rules
    factory.md                deterministic queue, proactive loop and pi driver
    maturity.md               L0-L6 maturity rules
    verify.py                 re-run every case, compare outputs, check sources/redaction
    gate.py                   freeze, leak and benchmark ruler gates
    vedamore_control.py       + .md control: convention test against a recorded position
    mahogany_locus_control.py + .md Case 009 locus: the 1847 distance as a sector
    mahogany_sector_map.py    writes the Case 009 public sector SVG
  references/
    upstream-audit.md         Vetamore, historical-findings-r1, X profile
    source-register.md        verified research entry points (Australia is the first set)
    source-register.csv       the same register in machine-readable form
  prompts/
    01-archivist.md           evidence -> sources.csv
    02-mapper.md              uncertainty maps and redacted exports
    03-physicist.md           navigation, drift, assumptions, sensitivity
    04-sceptic.md             attack the leading hypothesis
    05-verifier.md            re-run, check citations, hashes and redaction
    06-intake-wizard.md       start and work through a case
    07-planner.md             planner-led persistent solve loop
  benchmark/
    cases/                    seven retrodiction cases (evidence + README notes)
    manifest.json             cutoffs, labels, human checks and signoff state
    freeze-review.md          generated freeze review packet
    linkage/, quotes/, reconstruction/  synthetic ruler corpora and scorers
    retrodiction-seeds.md     seed notes behind the benchmark cases
  src/
    navigation.py             bearings, declination, destination, ranking, ranges
    vetamore.py               multi-observation reconstruction: convention/unit combos, 3 estimates, catalogue ranks
    scoring.py                transparent multi-factor scoring
    drift.py                  time-stepped drift and sensitivity interface
    source_table.py           sources.csv validation and citation checks
    quote_verifier.py         excerpt hash and verbatim-quote provenance check
    claim_lint.py             claim-language lint for case prose
    reprint_detector.py       near-duplicate quote detection
    identity_sweep.py         cross-register candidate identity matching
    harvest.py                offline register CSV -> identity-sweep records
    geo_output.py             CSV/GeoJSON export, redaction, SVG map
    maturity.py               L0-L4 maturity rules from case files
    metrics.py                filesystem baseline metrics (JSON)
    triage.py                 priority ranking for the case queue
    orchestrator.py           deterministic factory queue
    proactive.py              budgeted solve loop
    agent_driver.py           planner-led pi role stages (solve loop)
    solver_stages.py          advisory solver stages (reprints, sceptic, identity, agent)
    benchmark.py              retrodiction readiness, measurement and review
    wizard.py                 case intake and next-step wizard
    case_report.py            one self-contained HTML page per case: sources,
                              verbatim excerpts, hashes, results, sceptic report
    gui.py                    lightweight local web GUI (stdlib only)
    gui_template.html         the GUI's single HTML/CSS/JS page
    run.py                    generic case runner (python -m src.run <case>)
    connectors/
      trove_stub.py           Trove search plan; API-ready stub
      trove_client.py         Trove API v3 client (mock-tested; live use needs TROVE_API_KEY)
      web_fetch.py            web fetcher (default: vendored RustScrapling lane; stdlib transport seam)
      rustscrapling.py        vendored RustScrapling binary lane (default): JS/blocked pages + research leads
      shipwreck_register_import.py  register CSV -> candidates.csv (private coords)
      weather_import.py       BOM / reanalysis CSV -> drift environment
      ausseabed_import.py     AusSeabed survey metadata catalogue
    types/                    case type plugin registry and runners
  tools/
    rustscrapling/            vendored pinned RustScrapling v0.2.0 binaries (all platforms) + SHA-256 manifest
  cases/
    000-synthetic-test-case/  SYNTHETIC end-to-end wreck-matching case
      claim.md  hypotheses.md  assumptions-log.md  research-trail.md
      sources.csv  candidates.csv  case-config.json
      evidence/  inputs/  results/  figures/  verification/
    001-pilot-template/       real pilot scoping; no evidence yet
      claim.md  hypotheses.md  assumptions-log.md  research-trail.md
      sources.csv  candidates.csv  results/  figures/  verification/
    002-synthetic-drift-reconstruction/  SYNTHETIC drift-reconstruction proof
    003-synthetic-aviation-loss/         SYNTHETIC aviation-loss proof
    004-bass-strait-wreck-matching/      real pilot scoping (L1)
    005-synthetic-identity-resolution/    SYNTHETIC identity-resolution proof
    006-synthetic-dating-provenance/     SYNTHETIC dating-provenance proof
    007-synthetic-overland-expedition/   SYNTHETIC overland-expedition proof
    008-synthetic-event-reconstruction/  SYNTHETIC event-reconstruction proof
    009-mahogany-ship/                   real Mahogany Ship dating case (L4)
  tests/                      unittest modules mirroring src/ (navigation,
                              vetamore, proactive/agent loop, connectors,
                              type plugins, gui, wizard, metrics, ...)
```

## How it works

1. **Evidence.** `sources.csv` holds one row per record. Prose cites a record as
   `[S:SRC-0001]`. `source_table.py` refuses a citation with no row, a missing
   locator, a bad date, or a mismatched hash.
2. **Mapping.** `geo_output.py` rounds public coordinates, rejects precise
   fields, exports GeoJSON, and draws an SVG map with a km grid.
3. **Physics.** `navigation.py` corrects a compass bearing with a dated,
   sourced declination and computes a position with an uncertainty polygon.
   With two or more bearing+distance reports (`inputs/observations.json`),
   `vetamore.py` runs the Vetamore technique: it tests true/magnetic ×
   nautical/statute combinations by endpoint-gap closure, computes
   midpoint, ray-intersection and reciprocal estimates, and ranks every
   candidate by distance to each (`results/vetamore_comparison.csv`).
   `drift.py` integrates imported wind/current series and runs sensitivity
   cases.
4. **Ranking.** `scoring.py` gives every candidate a component breakdown, a
   penalty for each contradiction, and an elimination flag.
5. **Publication and refutation.** `hypotheses.md` states a falsifier for each
   explanation. `prompts/04-sceptic.md` defines the adversarial pass.
   `methodology/verify.py` recomputes the published numbers.

## How to start a new case

The intake wizard creates a numbered case from a short reference:

```sh
python -m src.wizard "VHR S766"        # asks a few questions
python -m src.wizard "VHR S766" --yes  # no questions (agent mode)
python -m src.wizard --next 010-vhr-s766
```

It records the register URL and the open questions, writes header-only source
and candidate tables, and never invents a source or a coordinate. If it reports
`CONSULTATION REQUIRED`, stop.

### Persistent solve loop

Give the agent a case (wizard above, then put your detail into
`claim.md`) and run the loop:

```sh
python -m src.agent_driver solve cases/<case> --budget-seconds 1800
```

Each iteration the planner role reads the disk state (claim, hypotheses,
research trail, ledger, maturity level/unmet criteria) and writes
`agent/plan.json` choosing the next role stages; those stages run as
bounded pi subprocesses with full tools (including bash, so they can
use the vendored RustScrapling/Trove/runner CLIs to gather evidence),
then the deterministic stages re-validate sources, quotes and results.
The loop stops on the maturity target, on an agent-declared solution
accepted by a verifier stage (`agent/verdict.md`), on stall, on budget,
or on the kill switch. On a non-success stop it writes
`agent/best-effort.md` — the closest-progress report (leading
material, open questions, stop facts). Persistence is disk-first:
case files plus `agent/ledger.jsonl` are the memory, so interrupting
and rerunning the same command resumes the case. This is a standalone
project: pi is a local subprocess, with no host service or session
required at run time.

You can also copy `cases/001-pilot-template` to `cases/010-your-case` by hand:

1. In `claim.md`, write the narrowest testable question. Do not write a
   conclusion.
2. In `hypotheses.md`, write each hypothesis with its falsifier before
   searching.
3. Keep `sources.csv` and `candidates.csv` headers unchanged.
4. Add a `case-config.json` with a `type` (e.g. wreck-matching) only when you have real inputs.
5. Stop if Indigenous cultural heritage enters the scope (see below).

## How to add a source

1. Open the record yourself. Do not work from a summary.
2. Add a row to `sources.csv`:

   ```csv
   source_id,case_id,date,place,observer_or_publication,verbatim_quote,locator,archive_or_library,url_or_reference,accessed_date,file_hash_sha256,reliability_notes,rights_or_access_notes
   ```

3. Quote verbatim. Put the page, image, column, timestamp or archival
   reference in `locator`.
4. Mark an uncertain OCR or handwriting reading as `[uncertain: ...]`.
5. Save a local evidence excerpt under `evidence/` and record its SHA-256.
   Keep raw downloads under `cache/` or `raw/`.
6. Cite it from prose as `[S:SRC-0001]`.
7. Run `python methodology/verify.py`.

The `prompts/01-archivist.md` prompt gives the full procedure.

### RustScrapling lane (default): JS-rendered, blocked pages, research

The default web lane is the vendored
[RustScrapling](https://github.com/iiinno/RustScrapling) binary
(`rustscrapling`/`rscr`, BSD-3-Clause), pinned at v0.2.0 under
`tools/rustscrapling/bin/` for Linux x86_64/aarch64, macOS aarch64 and
Windows x86_64, with a SHA-256 manifest. It handles plain HTML too;
the stdlib lane remains available explicitly (`--backend stdlib`, or
a caller-supplied transport to `get_page`). No install or download
step is needed on a supported platform (no browser is vendored, so
the browser tier needs an operator-installed Obscura/Chrome):

```sh
python -m src.connectors.rustscrapling doctor                    # vendored? hash ok? version?
python -m src.connectors.rustscrapling page <url> --out cases/<case>/evidence/<file>.txt
python -m src.connectors.web_fetch <url>                         # default backend: rustscrapling
python -m src.connectors.web_fetch <url> --backend stdlib        # stdlib urllib lane
python -m src.connectors.rustscrapling research "<query>" --max-urls 8 --out cases/<case>/evidence/research-leads.md
```

The binary is resolved from `--binary`, then `RUSTSCRAPLING_BIN`, then
the vendored copy for the current platform, then `PATH`. Only
`auto`/`get` for one page and `research` for one query are
ever invoked (always `--no-input`); auth, vault, daemon, MCP-serving and
robots-ignoring modes are not exposed. Every run also sets upstream's
`RUSTSCRAPLING_PUBLIC_ONLY=1` guard inside the binary (private or
loopback destinations refused before any request, including redirects
and browser subresources), uses an isolated per-run state directory
with no daemon or saved-auth reuse, and drops parent secrets from the
child environment. URLs additionally pass the stdlib SSRF guard,
output is streamed under size caps and a timeout, and a missing binary
is a clear error, never a silent fallback. Research output is leads
material only: open each promising record yourself, then add the source
row and excerpt hash as above. RustScrapling pages cache under a
separate `rustscrapling/` namespace, so the two backends never stand
in for each other; `--refresh` is only for freshness.

## How to add candidates from a register

1. Download the register export yourself. The national starting point is the
   Australasian Underwater Cultural Heritage Database (AUCHD); state registers
   are listed in `references/source-register.md`. Keep the export
   under `raw/` (gitignored).
2. Inspect its columns. Do not guess a latitude sign or a unit.
3. Run the importer:

   ```python
   from src.connectors.shipwreck_register_import import normalise_register_csv
   normalise_register_csv(
       "raw/register.csv",
       case_id="010-your-case",
       public_output="cases/010-your-case/candidates.csv",
       private_output="private/register-precise.csv",   # gitignored
       source_prefix="ANMM",
       decimals=1,
   )
   ```

4. The public file gets rounded coordinates and empty precise fields. The
   private file gets the register positions. Keep it out of Git.
5. Refer any precise wreck location to the relevant heritage authority before
   public release.

## Ethics, heritage and coordinates

Read `methodology/ethics-and-restrictions.md`. The short rules:

- Wrecks 75 years or older may be protected by the Underwater Cultural
  Heritage Act 2018. Do not disturb, salvage, dive on, or loot a site.
- Precise coordinates stay in gitignored private files. Public outputs use
  rounded coordinates. `assert_public_safe` enforces this.
- Wrecks may be war graves or contain human remains. Do not approach or map
  them in detail.
- If a case involves Aboriginal or Torres Strait Islander cultural heritage,
  language, songlines, sacred sites, human remains, or Indigenous data, mark it
  `CONSULTATION REQUIRED` and stop beyond public bibliographic scoping until
  the Traditional Owners or custodians and the legal requirements are
  addressed.
- No API key or restricted material is committed. `TROVE_API_KEY` comes from
  the environment or a local `.env`.

## Data schemas

`sources.csv`:

```text
source_id,case_id,date,place,observer_or_publication,verbatim_quote,locator,
archive_or_library,url_or_reference,accessed_date,file_hash_sha256,
reliability_notes,rights_or_access_notes
```

`candidates.csv`:

```text
candidate_id,case_id,candidate_name_if_any,type_or_rig,date_event,
tonnage_or_size,cargo_or_materials,reference_point,reported_bearing_degrees,
reported_distance_km,position_lat,position_lon,position_precision,public_lat,
public_lon,discovered_or_surveyed_by,source_ids,notes
```

Hypotheses are in `hypotheses.md` with `hypothesis_id`, `statement`,
`supporting_sources`, `contradicting_sources`, `physical_requirements`,
`test_that_could_falsify_it`, and `status`.

## Tests and verification

```sh
python -m unittest discover -s tests -v
python methodology/verify.py
python methodology/vedamore_control.py
python methodology/mahogany_locus_control.py
python benchmark/linkage/score.py     # METRIC linkage_f1=<value>
python benchmark/quotes/score.py      # METRIC quote_f1=<value>
python benchmark/reconstruction/score.py   # METRIC reconstruction_median_km=<value>
python methodology/gate.py            # freeze, leak, three rulers, planted-leak
python -m src.benchmark --review      # the freeze review packet
```

The verifier re-runs every runnable case into a temporary directory and
compares every published output. It also resolves citations, checks SHA-256
hashes, and scans public outputs for precise coordinate fields. With no
argument it checks every case under `cases/`; `--case <id>` checks one.

The control tests the reconstruction on a real loss that has both a prose
description and a recorded position (SS Vedamore, 1917), and reports whether any
bearing and distance convention reproduces that position. Exit status 0 means no
convention does; see `methodology/vedamore-control.md`. The Case 009 locus control
applies the same method to the one Mahogany Ship account with a distance, and
records why the geomagnetic step cannot run on that record:
`methodology/mahogany-locus-control.md`.

`.github/workflows/verify.yml` runs the tests, the verifier and the gates on
every push and pull request. `methodology/gate.py` also plants a post-cutoff
row into a temporary copy of a real benchmark case and fails if the leak check
does not reject it, so the check is proven reachable rather than configured.

### Retrodiction benchmark status

A benchmark case is only scoreable if its label locality and its evidence were
written before the discovery it claims to predict. `src/benchmark.py` checks
that mechanically: a source row is excluded when its notes carry the
`PROVISIONAL` prefix, when its recorded date falls after the case cutoff, or
when it has no parseable date. The label is checked the same way through
`label.source_ids`.

`benchmark/freeze-review.md` is the generated review packet. Today: **1 case is
ready for a human signature (Iron Crown), 6 are not freezable** because their
label locality rests on modern pages, and 0 are signed. Only Iron Crown's
measurement is leak-clean: it misses its label by 103.54 km, outside the 40.69 km
radius plus 30 km tolerance (70.69 km coverage bound). The old "2 of
3 covered" figure was indicative: two of those three labels came from
post-cutoff pages, and the Southern Cloud label is also its own observation row,
which the scorer now reports as circular.

That Iron Crown number is a **consistency check, not an accuracy score**: its
label point is projected from the register locality in `SRC-IC02`, while the
observation is the independent `SRC-IC01` statement. `--measure` reports
`label.basis` per case and counts `validated.consistency_only`, so the
distinction cannot be lost. `IMPOSSIBLE.md` records what stays blocked and why.

Only a human signs a freeze, by setting `signoff.frozen_by` and
`signoff.frozen_at` in `benchmark/manifest.json`. A script can raise the
`freeze_ready_pending_signoff` count; it can never raise `frozen`.

A coarse label makes the scored number a consistency check. To score accuracy
instead, put held-out precise positions in
`$MH_PRIVATE_DIR/benchmark-labels.json` (gitignored; schema in
`src/benchmark.py:load_private_labels`). `--measure` then reports
`label.basis: independent_position` and counts them under
`validated.independent_labels`. The file is optional, is never committed, and
the precise point never appears in a report.

The linkage benchmark measures cross-register identity resolution against a
synthetic answer key and prints a single metric line. It is a measurement, not
a gate: the number is compared between candidate matchers. See
`benchmark/linkage/README.md` before changing it.

The reconstruction benchmark generates bearing-and-distance scenarios from a
known position, reports them with compass-point rounding, whole miles and a
true-or-magnetic convention, and measures how far the reconstruction lands from
the truth. Today: median 3.57 km, with the midpoint estimator ahead of both
tuned solves, and `convention_ambiguous` set in 29 of 60 scenarios because
rounding genuinely cannot separate the conventions. See
`benchmark/reconstruction/README.md`.

The quote benchmark measures quote provenance the same way: 28 invented
excerpt/quote pairs where typography must be tolerated (OCR line breaks,
curly quotes, dashes, soft hyphens, the long s) and a changed digit, letter,
negation or name must be refused. `benchmark/quotes/README.md` states the
policy and its cost: a quote misread as `wreek` for `wreck` is refused, because
accepting letter-level fuzziness would also accept `1905` for `1904`. 

## Upstream credit

The method follows ideas from `byrohan/Vetamore` and the case structure of
`byrohan/historical-findings-r1`. Neither repository has a licence file, so no
code or prose was copied. See `references/upstream-audit.md` and
`methodology/source-credits.md`.

## Limits and next steps

- Case 000 proves the pipeline, not a historical method.
- Case 001 is a template. The recommended first pilot is direction A in
  `CASEBOOK.md`, scoped as Case 004 (Bass Strait, L1): bounded wreck matching in
  Bass Strait or coastal NSW.
- Case 009 (The Mahogany Ship) is the first real case at L4 Contested. It dates the
  finds and accounts that make up the record, excludes three candidate identities
  on material grounds, treats four later wrecks as flotsam explanations, and names
  no site. A companion control turns its one reported distance into a sector west
  of Levys Point. See `cases/009-mahogany-ship/README.md` and
  `methodology/mahogany-locus-control.md`.
- Real work needs Trove access, register exports, a sourced historical
  declination, and heritage review before anything is published.
- The drift model is a placeholder for a validated coastal model.

## Licence

MIT. See `LICENSE`. Third-party archives and datasets keep their own terms;
see `methodology/source-credits.md`.
