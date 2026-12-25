# Maturity ladder

Code computes maturity from case files. An agent does not declare maturity.
`src/maturity.py` is the v1 machine rules. `src/metrics.py` counts cases
from the same files. No network access is required.

## Ladder

| Level | Name | Entry rule (v1) | Authority |
|---|---|---|---|
| L0 | Queued | The case directory exists under `cases/`. | Code |
| L1 | Scoped | `claim.md` has non-empty text. `hypotheses.md` has a falsifier. The consultation gate is clear. | Code |
| L2 | Sourced | `sources.csv` has 3 or more data rows. It has 2 or more distinct `observer_or_publication` values. Each row has a non-empty `verbatim_quote` and `locator`. Each quote passes `src.quote_verifier`: the excerpt file is inside the case dir, its SHA-256 matches `file_hash_sha256`, and the normalised quote is a substring of it. | Code |
| L3 | Modelled | The ranked output for the configured type has 1 or more data rows (`src.types.RANKED_OUTPUT_BY_TYPE`: `results/ranked.csv` for wreck-matching, aviation-loss and overland-expedition; `results/sightings_ranked.csv` for drift-reconstruction; `results/identity_ranked.csv` for identity-resolution; `results/dating_ranked.csv` for dating-provenance; `results/events_ranked.csv` for event-reconstruction; unknown or missing type falls back to `results/ranked.csv` or `results/sightings_ranked.csv`). `case-config.json` exists and parses. | Code |
| L4 | Contested | `verification/sceptic-report.md` exists and is non-empty. | Code |
| L5 | Review-ready | A human audit passes. The publication pack is clean. A heritage referral is drafted. It is not sent. | Human only |
| L6 | Resolved | An independent physical or archival identifier exists. | Human only |

Code never grants L5 or L6 in v1. The auto cap is L4. `unmet` at L4 is empty:
no machine rule remains in v1.

## Rules

- A level counts only if each lower level passes. `unmet` lists each missing
  rule for the next level only.
- A falsifier is a non-negated case-insensitive `falsif` in `hypotheses.md`.
  `unfalsifiable` or a `no`/`not`/`never`/`none` before it in the same sentence
  does not count. This includes `falsifier` and the template field
  `test_that_could_falsify_it`.
- Consultation detection mirrors `src/wizard.py`: the text
  `**CONSULTATION REQUIRED.**` or a standalone marker line in `claim.md`.
  A prose mention is not a gate. A gated case stops at L0. Do not work
  past scoping.
- The L2 distinct-observer count is a v1 proxy only. It does not detect
  syndicated reprints. That check is later P2 work.

## Metrics and synthetic cases

`python -m src.metrics` prints one JSON object. It computes each value
from the filesystem.

A case is synthetic for `real_cases_at_l2_plus` if `case-config.json` has
`synthetic` set to true, or the config `label` has `SYNTHETIC`, or
`claim.md` has `SYNTHETIC`. Synthetic cases do not count as real.

`mystery_types` uses `case-config.json` `type` if present. Otherwise it
uses `wreck-matching`, the type of the existing cases.
