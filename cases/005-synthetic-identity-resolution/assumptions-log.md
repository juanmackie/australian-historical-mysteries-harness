# Assumptions log · Case 005 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** All registers, vessels and values are invented.

Each assumption records its value, why it is needed, and whether the result
is sensitive to it.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-I01 | Name normalization | lowercase, de-punctuate, strip vessel prefixes, token-set Jaccard | Shared, deterministic rule in `src/identity_sweep.py` | Prefix stripping is heuristic; a real name starting with "ss" or "hms" would lose that token |
| A-I02 | Sweep thresholds | name 0.8, year difference 2, tonnage ratio 1.2 | Uncalibrated v1 defaults, stated explicitly in `case-config.json` | Every pairing in this fixture depends on them; a real case needs calibration |
| A-I03 | Era rule-out | 25 years | Fixed rule in `src/identity_sweep.py` | The Lady Fictitious pair (35 years) is excluded by it |
| A-I04 | Register values | invented names, types, years and tonnages | The case tests mechanics, not history | The pair order is a property of the invented values |
| A-I05 | Register files | hand-written CSV exports in `inputs/` | No network access and no real export is available offline | Real exports may use different headers; unmatched headers are reported |
| A-I06 | Generated ids | Alpha rows have no id column, so `A-row-N` ids are generated from the row index | Exercises the `id_prefix` safeguard against collisions | Ids are stable only for one file ordering |
| A-I07 | Public precision | 2 decimal places | The case is synthetic and publishes no coordinates | Enforced by `assert_public_safe` in the report writer |
| A-I08 | No figure | This type has no coordinates | A map would add nothing; `FIGURE_BY_TYPE` in the verifier excludes it | None |

## Open assumptions to test in a real case

- Whether real register headers match the harvest aliases.
- Whether the thresholds separate true duplicates from namesakes.
- Whether a contradiction is a register error or two different vessels.
