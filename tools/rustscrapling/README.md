# Vendored RustScrapling binary

This directory makes the harness self-contained: the pinned
[RustScrapling](https://github.com/iiinno/RustScrapling) v0.2.0 release
binaries (BSD-3-Clause; see `LICENSE`, `NOTICE`, `THIRD_PARTY_LICENSES.md`
and `SBOM.cdx.json` here) are extracted from the upstream release assets
and committed to this repository for all four upstream platforms:

| Platform key    | Binary                              |
| --------------- | ----------------------------------- |
| `linux-x86_64`  | `bin/linux-x86_64/rustscrapling`    |
| `linux-aarch64` | `bin/linux-aarch64/rustscrapling`   |
| `darwin-aarch64`| `bin/darwin-aarch64/rustscrapling`  |
| `windows-x86_64`| `bin/windows-x86_64/rustscrapling.exe` |

`manifest.json` records, per platform, the upstream asset name and its
SHA-256 (from the release `SHA256SUMS`) plus the extracted binary's
SHA-256 and size. `python -m src.connectors.rustscrapling doctor`
reports the vendored copy and whether its hash matches the manifest.

Resolution order in `src/connectors/rustscrapling.py`: explicit
`--binary`, then `RUSTSCRAPLING_BIN`, then this vendored binary for the
current platform, then `rustscrapling`/`rscr` on `PATH`. On an
unsupported platform the vendored tier is skipped and the PATH tier (or
a clear `not_found` error) applies. Linux vendored builds are glibc
(`unknown-linux-gnu`): on musl systems (e.g. Alpine) the vendored tier
is skipped automatically. A vendored file that is missing or not
executable is likewise skipped in favour of `PATH`.

No browser is vendored: `auto` falls back to HTTP, and the
JavaScript/WAF browser tier needs an operator-installed Obscura or
Chrome (upstream typed error otherwise).

## Updating

```
python tools/rustscrapling/update.py vX.Y.Z
```

The updater (stdlib only) downloads the four release assets for the
tag, verifies each against the release `SHA256SUMS`, extracts the
binaries and licence files with archive-member checks, sanity-checks
binary magic bytes, and rewrites `manifest.json`. Review the diff —
especially `manifest.json` and any licence changes — before committing.
