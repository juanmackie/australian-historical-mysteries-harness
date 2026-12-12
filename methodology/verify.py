#!/usr/bin/env python3
"""Verify the harness from committed inputs.

Run: python3 methodology/verify.py

Checks:
1. Case 000 re-runs from committed inputs in a temporary directory.
2. Every published output matches the recomputed output.
3. Every [S:id] citation in the case prose resolves to sources.csv.
4. SHA-256 hashes match for local evidence files.
5. Public outputs contain no precise/private coordinate fields.

Exit status is 0 only if every check passes.
"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.geo_output import (  # noqa: E402
    FORBIDDEN_PUBLIC_KEYS,
    PublicCoordinateError,
    assert_public_safe,
    decimal_places,
    looks_like_coordinate_key,
)
from src.source_table import (  # noqa: E402
    extract_citations,
    load_sources,
    sha256_file,
    validate_case,
)

CASE = ROOT / "cases" / "000-synthetic-test-case"
MAX_PUBLIC_DECIMALS = 2
COMPARE = (
    "results/ranked.csv",
    "results/ranked.md",
    "results/reconstruction.json",
    "results/public_candidates.geojson",
    "results/uncertainty_area.geojson",
    "results/drift_track.csv",
    "results/drift_sensitivity.csv",
    "results/drift_positions.geojson",
)


class Checker:
    def __init__(self) -> None:
        self.passed = 0
        self.failed: list[str] = []

    def check(self, condition: bool, label: str, detail: str = "") -> None:
        if condition:
            self.passed += 1
            print(f"PASS: {label}")
        else:
            self.failed.append(label)
            print(f"FAIL: {label}" + (f" - {detail}" if detail else ""))

    def summary(self) -> str:
        status = "PASS" if not self.failed else "FAIL"
        return f"{status}: {self.passed} checks passed, {len(self.failed)} failed"


def scan_csv(path: Path, checker: Checker) -> None:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        rows = list(reader)
    for name in header:
        if name.lower() in FORBIDDEN_PUBLIC_KEYS:
            checker.check(False, f"redaction: forbidden field {name!r} in {path.name}")
            continue
        if not looks_like_coordinate_key(name):
            continue
        for index, row in enumerate(rows, start=2):
            value = (row.get(name) or "").strip()
            if not value:
                continue
            try:
                number = float(value)
            except ValueError:
                checker.check(False, f"redaction: non-numeric coordinate {value!r} in {path.name}")
                continue
            checker.check(
                decimal_places(number) <= MAX_PUBLIC_DECIMALS,
                f"redaction: {path.name}:{index} {name}={value}",
                f"more than {MAX_PUBLIC_DECIMALS} decimal places",
            )


def scan_json(path: Path, checker: Checker) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    try:
        assert_public_safe(payload, max_decimals=MAX_PUBLIC_DECIMALS)
    except PublicCoordinateError as error:
        checker.check(False, f"redaction: {path.name}", str(error))
    else:
        checker.check(True, f"redaction: {path.name}")


def main() -> int:
    checker = Checker()

    # 1. Source validation: citations, required fields, dates, quotes, hashes.
    report = validate_case(CASE)
    checker.check(report.ok, "source validation", "; ".join(report.errors))
    checker.check(
        all("mismatch" not in error.lower() for error in report.errors),
        "SHA-256 hashes for local evidence files",
        "; ".join(report.errors),
    )

    # 2. Explicit citation check, independent of validate_case.
    source_rows = load_sources(CASE / "sources.csv")
    source_ids = {row["source_id"] for row in source_rows}
    for name in ("claim.md", "hypotheses.md", "research-trail.md"):
        path = CASE / name
        if not path.is_file():
            checker.check(False, f"citation source file {name} exists")
            continue
        for citation in sorted(extract_citations(path.read_text(encoding="utf-8"))):
            checker.check(
                citation in source_ids,
                f"citation [S:{citation}] in {name} resolves",
            )

    # 3. Explicit hash check for every local evidence file.
    for row in source_rows:
        digest = row.get("file_hash_sha256", "")
        if not digest:
            continue
        local = CASE / row.get("url_or_reference", "")
        checker.check(
            local.is_file() and sha256_file(local) == digest,
            f"hash {row['source_id']} ({local.name})",
            "file missing or digest mismatch",
        )

    # 4. Re-run the case into a temporary directory and compare outputs.
    with tempfile.TemporaryDirectory() as tmp:
        run = subprocess.run(
            [sys.executable, str(CASE / "run_case.py"), "--output-dir", tmp],
            capture_output=True,
            text=True,
        )
        checker.check(run.returncode == 0, "case 000 runner exits 0", run.stderr.strip()[-500:])
        if run.returncode == 0:
            for relative in COMPARE:
                published = CASE / relative
                recomputed = Path(tmp) / relative
                if not published.is_file():
                    checker.check(False, f"published {relative} exists")
                    continue
                if not recomputed.is_file():
                    checker.check(False, f"recomputed {relative} exists")
                    continue
                same = published.read_text(encoding="utf-8") == recomputed.read_text(encoding="utf-8")
                checker.check(same, f"recomputed {relative} matches published")

    # 5. Figure exists and is well-formed XML.
    figure = CASE / "figures" / "case000_map.svg"
    try:
        ET.parse(figure)
    except (OSError, ET.ParseError) as error:
        checker.check(False, "map figure is well-formed SVG", str(error))
    else:
        checker.check(True, "map figure is well-formed SVG")

    # 6. Public outputs carry no precise/private coordinate fields.
    for directory in (CASE / "results",):
        for path in sorted(directory.glob("*")):
            if path.suffix == ".csv":
                scan_csv(path, checker)
            elif path.suffix in {".json", ".geojson"}:
                scan_json(path, checker)
    print()
    print("=" * 60)
    print(checker.summary())
    print("=" * 60)
    if checker.failed:
        for label in checker.failed:
            print(f"  failed: {label}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
