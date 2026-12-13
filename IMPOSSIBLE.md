# IMPOSSIBLE.md

Empirical log of ambitious tasks the agent tried and failed to pass under real
verification. Re-run entries as checks, prompts and sources improve.

Two kinds of entries live here. **Walls** are tries that could not be completed
and carry a diagnosis. **Solved** entries are tries that needed an automated
check built first; they stay here as the record of how the check was proven,
with the revert proof that a test fails when the defect is restored.

Diagnosis values follow the `be-superintelligent` skill (`underspecified`,
`missing-check`, `model-ceiling`), plus:

- `missing-input` — the goal and the check are both clear and working; the
  only blocker is data, a source, or a credential not in the repository.
- `silent-failure` — the check existed but a damaged input let it pass by
  shrinking what it checked. Not a flavour of the three: the mechanism is
  different (a missing rung, not a missing ceiling), and naming it wrong
  would send the next run looking for a model that does not exist.

---

## [2026-12-13] No corrupt input may silently change a published number

- **Status:** `SOLVED`
- **Diagnosis:** `silent-failure`
- **Model / Harness:** repo at `cc0f38a`; class-fixed in five modules
- **Goal:** every one of the five probed silent sites fails loudly, with the
  file and the case named, while identical healthy inputs produce identical
  output.
- **Sites (enumerated by AST sweep of all 42 Python files, probe-confirmed):**
  1. `methodology/verify.py` `case_type` — a corrupt `case-config.json`
     turned the re-run into a SKIP: **PASS with 78 checks instead of 88**.
  2. `src/maturity.py` `_data_rows` — an undecodable `sources.csv` became an
     empty table: case level **4→1** with a reason about row count, not the
     file.
  3. `src/metrics.py` `_load_config` / `_source_row_count` — a corrupt config
     removed a type and dropped a level (4→2) with nothing naming the case.
  4. `src/benchmark.py` `_case_model_input` — a corrupt `model-input.json`
     was reported as merely unmeasured while the readiness report still
     called the case **freeze-ready**.
  5. `src/triage.py` `rank_cases` — a case that raised in triage disappeared
     from the queue instead of ranking last with a reason.
- **Failing check (before):**
  `.venv/bin/python /tmp/probe.py` (temporary copies; the real tree untouched).
- **Next time, try:** `tests/test_no_silent_failures.py`. Revert-proof run for
  two sites: restoring the swallow makes that site's test fail; restoring the
  fix makes it pass.
- **Solved on:** 2026-12-13. Corrupt config → verify FAILs naming the file;
  unreadable table → maturity names it and drops the level; metrics lists it
  in `case_problems`; benchmark readiness refuses; triage keeps the case as an
  excluded entry. 717 tests, 360 verifier checks, gate PASS.

---

## [2026-12-13] Freeze the six blocked retrodiction labels from pre-cutoff sources

- **Status:** `OPEN`
- **Diagnosis:** `missing-input`
- **Model / Harness:** DeepSeek V4.1 Flash in pi; repo at `cc0f38a`
- **Goal:** Every benchmark case frozen (or explicitly dropped) so the
  retrodiction set measures something, not nothing.
- **Prompt used:**
  > Date every evidence row against its cutoff, prove which labels can be
  > supported before their discovery, and produce the review packet a human
  > needs to sign.
- **Context:** `benchmark/manifest.json`, `benchmark/cases/*/sources.csv`,
  `src/benchmark.py`, `benchmark/freeze-review.md`.
- **Failing check:** `python -m src.benchmark` reports
  `freeze_ready_pending_signoff: 1`, `not_freezable: 6`. Per case, the label
  locality rests on a row that post-dates the cutoff:
  - Southern Cloud and Nemesis: every source row is provisional, so nothing
    can be scored; the Kiandra and Wollongong localities appear in no
    pre-cutoff row.
  - AE1: no row states the Duke of York Islands (the pre-cutoff rows give the
    patrol area, east of Cape Gazelle).
  - Centaur: label row SRC-CT07 and observation row SRC-CT02 are both modern
    pages.
  - Sydney II and Kormoran: the only rows naming the loss area are modern WA
    Museum pages.
- **Next time, try:** with `TROVE_API_KEY` set, fetch the 1904 (*SMH*, 13 July),
  1931 and 1941-43 newspaper reports named inside the existing rows, plus NAA
  service records and Wayback snapshots of the AWM and WA Museum pages, then
  point `label.source_ids` at those rows. Each case needs one such row; the
  leak check will re-judge it with no further work.

---

## [2026-12-13] Read a Trove newspaper article without the API key

- **Status:** `OPEN`
- **Diagnosis:** `missing-input`
- **Model / Harness:** vendored RustScrapling 0.2.0 lane (`doctor` reports
  binary and hash OK)
- **Goal:** Obtain primary Australian newspaper text for the blocked cases.
- **Prompt used:**
  > Fetch a Trove newspaper article through the default web lane and check
  > that the text is the article, not a landing page.
- **Failing check:**
  `python3 -m src.connectors.rustscrapling page https://trove.nla.gov.au/newspaper/article/10422987`
  returned `status 200`, `chars 284`,
  `sha256 46c565115e96557a4f1d9012539598f1864783950d50b54cdae39eb202d473b3`,
  and the text is the Copies Direct/order/login boilerplate with no article
  body. `https://api.trove.nla.gov.au/v3/result?...` failed with no readable
  diagnostic.
- **Next time, try:** `TROVE_API_KEY` in `.env`, then
  `src/connectors/trove_client.py` (`TroveError: TROVE_API_KEY not set` is the
  current refusal) or the API through `web_fetch`. Do not scrape around the
  block: the lane is public-only by design and the article body is not served
  without a session.

---

## [2026-12-13] Score retrodiction against an independent wreck position

- **Status:** `OPEN`
- **Diagnosis:** `underspecified`
- **Model / Harness:** repo at `cc0f38a`
- **Goal:** Report how close a reconstruction gets to where a wreck actually
  lies, not merely whether two sources agree.
- **Prompt used:**
  > Measure each case against its label and report coverage.
- **Context:** `benchmark/cases/*/model-input.json`, `src/benchmark.py`.
- **Failing check:** the only leak-clean measurement (Iron Crown) has
  `label.basis: consistency`: its label point is projected from the register
  locality in `SRC-IC02`, while the observation is `SRC-IC01`. The number
  therefore tests cross-source agreement, not accuracy. `--measure` reports
  `validated.consistency_only: 1` of `validated.measured: 1`.
- **Next time, try:** a gitignored held-out position file
  (`MH_PRIVATE_DIR/`) with a documented decimal tolerance and provenance,
  read only by the scorer, so public outputs keep rounded coordinates while
  the benchmark can measure true miss distance. The reader exists
  (`load_private_labels`); the file does not.
