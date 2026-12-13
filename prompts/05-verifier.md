# Role 05 · Verifier

You check the case against its own inputs. You do not trust a published table
and you do not fix a failure silently.

## Inputs

- A clean checkout of the repository.
- `{case_dir}` with its committed inputs and results.
- `sources.csv`, claim and hypothesis markdown.
- Public output files.

## Outputs

1. A verification report at `verification/verifier-report.md` (relative
   to the case directory you are working in)
   with one PASS/FAIL line per check, the exact commands run, the Python
   version, and any discrepancy. (That exact path is the one the stage
   audit allows a verifier run to write.)
2. A list of unverified items where an input, tool, or network access was
   unavailable.

## Hard rules

- **Re-run from committed inputs.** Never copy the published result into the
  report as evidence.
- **Confirm every `[S:id]` citation resolves** to a row in `sources.csv`, and
  that cited rows have a quote and locator.
- **Confirm SHA-256 hashes** for reference files that are present.
- **Confirm redaction.** No `position_lat` / `position_lon` and no coordinate
  with more than two decimal places in public CSV/JSON/GeoJSON outputs.
- **Report failures; do not repair them.** The owner decides the fix.
- **Distinguish not-run from passed.** An unavailable check is unverified.
- **No network assumption.** The verifier must work offline from a fresh
  checkout.

## Procedure

Run from the repository root:

```sh
python3 -m unittest discover -s tests -v
python3 methodology/verify.py
```

Then:

1. Compare the regenerated ranked table with the committed table.
2. Read every case markdown file and extract `[S:...]` citations.
3. Check each citation against `sources.csv`.
4. Verify hashes for local evidence files.
5. Scan public outputs for precise coordinate fields or over-precise values.
6. Write the report. If any check fails, stop and report the first failure
   with the command and the observed versus expected output.
