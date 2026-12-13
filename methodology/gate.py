#!/usr/bin/env python3
"""Gate the benchmark's integrity claims; exit non-zero on a violation.

Run: python3 methodology/gate.py

Four gates, each one a claim the repository makes:

1. **Freeze.** No case is reported frozen unless a human signed it in the
   manifest, and every case's state is one of the documented states.
2. **Leak.** Every case with a measurement carries a leak block, and the
   report's ``validated`` count equals the leak-clean measured count.
3. **Ruler.** ``benchmark/linkage/score.py`` reports ``linkage_f1`` at or
   above :data:`LINKAGE_FLOOR`. The floor exists so a matcher change
   cannot quietly lower the only measured capability number.
3. **Quote ruler.** ``benchmark/quotes/score.py`` reports ``quote_f1`` at
   or above :data:`QUOTE_FLOOR`, so the quote matcher cannot quietly lose
   precision (a fabricated quote passing) or recall (a real OCR quote
   refused).
4. **Planted leak.** A post-cutoff row is appended to a temporary copy of
   a real benchmark case and the leak check must reject it. This proves
   the check is reachable and working, not merely configured.

CI runs this after the test suite and ``methodology/verify.py``. It is
safe to run locally: it reads repository files, writes only to a
temporary directory, and calls no network.
"""

from __future__ import annotations

import csv
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.benchmark import (  # noqa: E402
    FREEZE_READY,
    FREEZE_SIGNED,
    LEAK_FAIL,
    LEAK_PASS,
    build_measurement_report,
    build_report,
    leak_check,
)

MANIFEST = ROOT / "benchmark" / "manifest.json"
CASES_DIR = ROOT / "benchmark" / "cases"
LINKAGE_SCORE = ROOT / "benchmark" / "linkage" / "score.py"
LINKAGE_FLOOR = 0.96
QUOTE_SCORE = ROOT / "benchmark" / "quotes" / "score.py"
QUOTE_FLOOR = 0.95
RECONSTRUCTION_SCORE = ROOT / "benchmark" / "reconstruction" / "score.py"
RECONSTRUCTION_CEILING_KM = 4.5
VALID_STATES = {
    "proposed_not_frozen",
    FREEZE_READY,
    FREEZE_SIGNED,
    "not_freezable",
}
PLANTED_CASE = "1942-ss-iron-crown"


class GateFailure(Exception):
    """One gate did not hold."""


def gate_freeze(report: dict) -> list[str]:
    """Freeze states are documented, and only a signature makes a case frozen."""
    notes: list[str] = []
    for entry in report["entries"]:
        state = entry["freeze"]["state"]
        if state not in VALID_STATES:
            raise GateFailure(f"{entry['case_id']}: unknown freeze state {state!r}")
        signed = entry["freeze"]["signed"]
        if state == FREEZE_SIGNED and not signed:
            raise GateFailure(
                f"{entry['case_id']}: reported frozen with no human signoff"
            )
        if signed and state != FREEZE_SIGNED:
            raise GateFailure(
                f"{entry['case_id']}: signed but reported {state!r}"
            )
    summary = report["summary"]
    notes.append(
        f"freeze: {summary['freeze_ready_pending_signoff']} ready, "
        f"{summary['not_freezable']} blocked, {summary['frozen']} signed"
    )
    return notes


def gate_leak(report: dict, measurement: dict) -> list[str]:
    """Every measurement carries its leak verdict, and validated is honest."""
    notes: list[str] = []
    for entry in measurement["entries"]:
        if "leak" not in entry:
            raise GateFailure(f"{entry['case_id']}: measurement has no leak block")
    validated_measured = sum(
        1
        for entry in measurement["entries"]
        if entry["measured"] and entry.get("leak_clean") is True
    )
    validated_covered = sum(
        1
        for entry in measurement["entries"]
        if entry["measured"] and entry.get("leak_clean") is True and entry["covered"]
    )
    if measurement["validated"]["measured"] != validated_measured:
        raise GateFailure("validated.measured disagrees with the leak-clean rows")
    if measurement["validated"]["covered"] != validated_covered:
        raise GateFailure("validated.covered disagrees with the leak-clean rows")
    leak_clean = sum(
        1 for entry in report["entries"] if entry["leak"]["verdict"] == LEAK_PASS
    )
    if report["summary"]["leak_clean"] != leak_clean:
        raise GateFailure("summary.leak_clean disagrees with the per-case verdicts")
    if measurement["coverage"]["measured"] < measurement["validated"]["measured"]:
        raise GateFailure("validated exceeds the measured count")
    if (
        measurement["validated"]["consistency_only"]
        > measurement["validated"]["measured"]
    ):
        raise GateFailure("consistency_only exceeds the validated count")
    if (
        measurement["validated"]["independent_labels"]
        > measurement["validated"]["measured"]
    ):
        raise GateFailure("independent_labels exceeds the validated count")
    notes.append(
        f"leak: {leak_clean} clean cases; validated "
        f"{measurement['validated']['measured']} measured, "
        f"{measurement['validated']['covered']} covered "
        f"(indicative: {measurement['coverage']['measured']} measured, "
        f"{measurement['coverage']['covered']} covered)"
    )
    return notes


def gate_ruler() -> list[str]:
    """The linkage ruler must stay at or above its floor."""
    completed = subprocess.run(
        [sys.executable, str(LINKAGE_SCORE)],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if completed.returncode != 0:
        raise GateFailure(f"linkage scorer exited {completed.returncode}")
    match = re.search(r"^METRIC linkage_f1=([0-9.]+)$", completed.stdout, re.MULTILINE)
    if not match:
        raise GateFailure("linkage scorer printed no METRIC linkage_f1 line")
    value = float(match.group(1))
    if value < LINKAGE_FLOOR:
        raise GateFailure(
            f"linkage_f1 {value:.6f} is below the floor {LINKAGE_FLOOR:.2f}"
        )
    return [f"ruler: linkage_f1 {value:.6f} (floor {LINKAGE_FLOOR:.2f})"]


def gate_quote_ruler() -> list[str]:
    """The quote-provenance ruler must stay at or above its floor."""
    completed = subprocess.run(
        [sys.executable, str(QUOTE_SCORE)],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if completed.returncode != 0:
        raise GateFailure(f"quote scorer exited {completed.returncode}")
    match = re.search(r"^METRIC quote_f1=([0-9.]+)$", completed.stdout, re.MULTILINE)
    if not match:
        raise GateFailure("quote scorer printed no METRIC quote_f1 line")
    value = float(match.group(1))
    if value < QUOTE_FLOOR:
        raise GateFailure(
            f"quote_f1 {value:.6f} is below the floor {QUOTE_FLOOR:.2f}"
        )
    return [f"quote ruler: quote_f1 {value:.6f} (floor {QUOTE_FLOOR:.2f})"]


def gate_reconstruction_ceiling() -> list[str]:
    """Reconstruction error must stay under its measured ceiling."""
    completed = subprocess.run(
        [sys.executable, str(RECONSTRUCTION_SCORE)],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if completed.returncode != 0:
        raise GateFailure(f"reconstruction scorer exited {completed.returncode}")
    match = re.search(
        r"^METRIC reconstruction_median_km=([0-9.]+)$",
        completed.stdout,
        re.MULTILINE,
    )
    if not match:
        raise GateFailure("reconstruction scorer printed no metric line")
    value = float(match.group(1))
    if value > RECONSTRUCTION_CEILING_KM:
        raise GateFailure(
            f"reconstruction median {value:.6f} km exceeds the ceiling "
            f"{RECONSTRUCTION_CEILING_KM:.1f} km"
        )
    return [
        f"reconstruction: median {value:.3f} km (ceiling "
        f"{RECONSTRUCTION_CEILING_KM:.1f} km)"
    ]


def gate_planted_leak() -> list[str]:
    """Append a post-cutoff row to a temporary case copy; it must be rejected."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / PLANTED_CASE
        shutil.copytree(CASES_DIR / PLANTED_CASE, copy)
        sources = copy / "sources.csv"
        with sources.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            fields = list(reader.fieldnames or [])
            rows = list(reader)
        planted = {field: "" for field in fields}
        planted.update(
            {
                "source_id": "SRC-PLANTED-LATE",
                "case_id": PLANTED_CASE,
                "date": "2026-12-13",
                "place": "nowhere",
                "observer_or_publication": "planted row",
                "verbatim_quote": "a row written after the cutoff",
                "locator": "p 1",
                "archive_or_library": "none",
                "url_or_reference": "evidence/planted.txt",
                "accessed_date": "2026-12-13",
            }
        )
        with sources.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows + [planted])
        before = leak_check(CASES_DIR / PLANTED_CASE, "2019-04-23")
        after = leak_check(copy, "2019-04-23")
        if before["verdict"] != LEAK_PASS:
            raise GateFailure(
                f"the unmodified {PLANTED_CASE} case does not pass the leak check"
            )
        if after["verdict"] != LEAK_FAIL:
            raise GateFailure("the planted post-cutoff row was not rejected")
        excluded = {item["source_id"] for item in after["excluded_rows"]}
        if "SRC-PLANTED-LATE" not in excluded:
            raise GateFailure("the planted row was not named in the exclusions")
    return ["planted leak: rejected as expected"]


def run() -> int:
    notes: list[str] = []
    try:
        report = build_report(MANIFEST, CASES_DIR)
        measurement = build_measurement_report(MANIFEST, CASES_DIR)
        notes += gate_freeze(report)
        notes += gate_leak(report, measurement)
        notes += gate_ruler()
        notes += gate_quote_ruler()
        notes += gate_reconstruction_ceiling()
        notes += gate_planted_leak()
    except GateFailure as failed:
        print(f"GATE FAIL: {failed}", file=sys.stderr)
        return 1
    for note in notes:
        print(f"PASS: {note}")
    print("GATE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
