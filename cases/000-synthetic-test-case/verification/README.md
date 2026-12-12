# Verification · Case 000

> **SYNTHETIC - NOT A REAL CLAIM.**

- `sceptic-report.md`: the adversarial pass over the synthetic case.
- The executable verifier lives at `../../../methodology/verify.py`. It
  re-runs this case, compares every published output, checks source citations
  and hashes, and scans public outputs for precise coordinate fields.
- Run it from the repository root:

  ```sh
  python methodology/verify.py
  ```
