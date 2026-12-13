#!/usr/bin/env python3
"""Verify the harness from committed inputs.

Run: python3 methodology/verify.py [--all | --case <id> | --case-path <dir>]

With no flag, every case under ``cases/`` is verified (the historical
no-argument behaviour, previously hardcoded to Case 000). ``--case <id>``
verifies one case named under ``cases/``; an unknown id exits 2.

Per case, checks: source validation, citations in the prose files that
are present, per-row SHA-256 hashes, quote provenance, claim-language
lint, a re-run comparison for runnable cases with published results
(per-type file list in ``COMPARE_BY_TYPE``; otherwise a SKIP line, not
a failure), SVG figure well-formedness, and redaction scans of
``results/`` when it exists.

Figure comparison is per type: only the types in ``FIGURE_BY_TYPE``
publish an SVG figure, so only they have ``figure_relpath`` resolved
and byte-compared. A figure-less runnable type (``identity-resolution``,
``dating-provenance``, ``event-reconstruction``)
compares its results files and nothing else; the well-formedness scan
still covers any ``figures/`` directory a case happens to carry.

Exit status is 0 only if every check passes.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.claim_lint import scan_case  # noqa: E402
from src.geo_output import (  # noqa: E402
    FORBIDDEN_PUBLIC_KEYS,
    PublicCoordinateError,
    assert_public_safe,
    decimal_places,
    looks_like_coordinate_key,
)
from src.quote_verifier import verify_case_quotes  # noqa: E402
from src.run import RUNNERS  # noqa: E402
from src.types.common import figure_relpath  # noqa: E402
from src.source_table import (  # noqa: E402
    extract_citations,
    load_sources,
    sha256_file,
    validate_case,
)

CASES_DIR = ROOT / "cases"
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
DRIFT_COMPARE = (
    "results/drift_track.csv",
    "results/drift_sensitivity.csv",
    "results/sightings_ranked.csv",
    "results/sightings_ranked.md",
    "results/drift_report.json",
)
AVIATION_COMPARE = (
    "results/ranked.csv",
    "results/ranked.md",
    "results/reconstruction.json",
)
IDENTITY_COMPARE = (
    "results/identity_ranked.csv",
    "results/identity_ranked.md",
    "results/identity_report.json",
)
DATING_COMPARE = (
    "results/dating_ranked.csv",
    "results/dating_ranked.md",
    "results/dating_report.json",
)
OVERLAND_COMPARE = (
    "results/ranked.csv",
    "results/ranked.md",
    "results/reconstruction.json",
)
EVENT_COMPARE = (
    "results/events_ranked.csv",
    "results/timeline.md",
    "results/timeline_report.json",
)
VETAMORE_COMPARE = (
    "results/ranked.csv",
    "results/ranked.md",
    "results/reconstruction.json",
    "results/vetamore_comparison.csv",
    "results/public_candidates.geojson",
    "results/uncertainty_area.geojson",
)
COMPARE_BY_TYPE = {
    "wreck-matching": COMPARE,
    "drift-reconstruction": DRIFT_COMPARE,
    "aviation-loss": AVIATION_COMPARE,
    "identity-resolution": IDENTITY_COMPARE,
    "dating-provenance": DATING_COMPARE,
    "overland-expedition": OVERLAND_COMPARE,
    "event-reconstruction": EVENT_COMPARE,
}
# Types whose outputs include an SVG figure at ``figure_relpath``.
# ``identity-resolution``, ``dating-provenance`` and
# ``event-reconstruction`` have no coordinates and deliberately no figure.
FIGURE_BY_TYPE = frozenset(
    {
        "wreck-matching",
        "drift-reconstruction",
        "aviation-loss",
        "overland-expedition",
    }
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
                checker.check(
                    False, f"redaction: non-numeric coordinate {value!r} in {path.name}"
                )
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


def case_type(case_dir: Path) -> str:
    """The configured case type, or "" when the case is not runnable.

    A missing config is a real state (a template case). A present but
    unreadable config is not: it used to return "" and the re-run silently
    turned into a SKIP, so a corrupt file produced fewer checks and a
    PASS. It now raises ``ConfigError`` naming the file.
    """
    config_path = case_dir / "case-config.json"
    if not config_path.is_file():
        return ""
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{config_path}: {exc}") from exc
    value = config.get("type") if isinstance(config, dict) else None
    return value.strip() if isinstance(value, str) else ""


class ConfigError(ValueError):
    """A present case-config.json that cannot be read."""


def verify_case(case_dir: Path, checker: Checker) -> None:
    print(f"Case {case_dir.name}")

    # 1. Source validation: citations, required fields, dates, quotes, hashes.
    report = validate_case(case_dir)
    checker.check(report.ok, "source validation", "; ".join(report.errors))
    checker.check(
        all("mismatch" not in error.lower() for error in report.errors),
        "SHA-256 hashes for local evidence files",
        "; ".join(report.errors),
    )

    # 2. Explicit citation check, independent of validate_case.
    sources_path = case_dir / "sources.csv"
    source_rows: list[dict] = []
    if sources_path.is_file():
        try:
            source_rows = load_sources(sources_path)
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            # A table that cannot be read is a failed check, not an empty
            # one: source validation above already reported it, and the
            # citation/hash passes below must not quietly become vacuous.
            checker.check(False, "sources.csv is readable", str(exc))
            source_rows = []
    source_ids = {row["source_id"] for row in source_rows if row.get("source_id")}
    for name in ("claim.md", "hypotheses.md", "research-trail.md"):
        path = case_dir / name
        if not path.is_file():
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
        local = case_dir / row.get("url_or_reference", "")
        checker.check(
            local.is_file() and sha256_file(local) == digest,
            f"hash {row['source_id']} ({local.name})",
            "file missing or digest mismatch",
        )

    # 4. Quote provenance: every verbatim quote is in its hashed excerpt.
    quote_report = verify_case_quotes(case_dir)
    quote_detail = "; ".join(
        f"{failure.source_id or '<no source_id>'}: {'; '.join(failure.errors)}"
        for failure in quote_report.failures
    )
    checker.check(
        quote_report.ok,
        f"quote verification ({quote_report.rows_checked} rows)",
        quote_detail,
    )

    # 5. Claim-language lint: no agent-completed-discovery claims.
    try:
        findings = scan_case(case_dir)
    except (OSError, UnicodeDecodeError) as error:
        checker.check(False, "claim-language lint", str(error))
    else:
        checker.check(
            findings == [],
            "claim-language lint",
            "; ".join(str(finding) for finding in findings),
        )

    # 6. Re-run comparison, only for runnable cases with published results.
    # A declared type that no runner knows is a FAIL, not a SKIP: a SKIP
    # would silently pass a mistyped/broken runnable case.
    try:
        declared_type = case_type(case_dir)
    except ConfigError as exc:
        # A present config that cannot be read means the case cannot be
        # re-run; that is a failed check, not a SKIP. A SKIP here has
        # historically let a corrupt config PASS with fewer checks.
        checker.check(False, "case-config.json is readable", str(exc))
        declared_type = ""
    compare_list = COMPARE_BY_TYPE.get(declared_type, ())
    # Multi-observation Vetamore cases write no drift outputs; compare
    # the comparison table instead of the drift files.
    if (
        declared_type == "wreck-matching"
        and (case_dir / "inputs" / "observations.json").is_file()
    ):
        compare_list = VETAMORE_COMPARE
    fig_rel = None
    fig_error = None
    if declared_type in FIGURE_BY_TYPE:
        try:
            _config = json.loads(
                (case_dir / "case-config.json").read_text(encoding="utf-8")
            )
            fig_rel = figure_relpath(_config, case_dir)
        except (OSError, ValueError) as error:
            fig_error = str(error)
    has_published = any(
        (case_dir / relative).is_file() for relative in compare_list
    ) or (fig_rel is not None and (case_dir / fig_rel).is_file())
    if declared_type and declared_type not in RUNNERS:
        checker.check(
            False,
            f"{case_dir.name} case type is runnable",
            f"unknown type {declared_type!r} (known: {', '.join(sorted(RUNNERS))})",
        )
    elif declared_type in RUNNERS and declared_type not in COMPARE_BY_TYPE:
        checker.check(
            False,
            f"{case_dir.name} compare list registered",
            f"runnable type {declared_type!r} has no COMPARE_BY_TYPE entry",
        )
    elif declared_type in RUNNERS and has_published:
        with tempfile.TemporaryDirectory() as tmp:
            run = subprocess.run(
                [sys.executable, "-m", "src.run", str(case_dir), "--output-dir", tmp],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            checker.check(
                run.returncode == 0,
                f"{case_dir.name} runner exits 0",
                run.stderr.strip()[-500:],
            )
            if run.returncode == 0:
                for relative in compare_list:
                    published = case_dir / relative
                    recomputed = Path(tmp) / relative
                    if not published.is_file():
                        checker.check(False, f"published {relative} exists")
                        continue
                    if not recomputed.is_file():
                        checker.check(False, f"recomputed {relative} exists")
                        continue
                    checker.check(
                        published.read_bytes() == recomputed.read_bytes(),
                        f"recomputed {relative} matches published",
                    )
                if declared_type in FIGURE_BY_TYPE:
                    if fig_error is not None:
                        checker.check(False, "figure path from case-config", fig_error)
                    elif fig_rel is not None:
                        published_fig = case_dir / fig_rel
                        recomputed_fig = Path(tmp) / fig_rel
                        if not published_fig.is_file():
                            checker.check(False, f"published {fig_rel} exists")
                        elif not recomputed_fig.is_file():
                            checker.check(False, f"recomputed {fig_rel} exists")
                        else:
                            checker.check(
                                published_fig.read_bytes()
                                == recomputed_fig.read_bytes(),
                                f"recomputed {fig_rel} matches published",
                            )
    else:
        print(
            f"SKIP: {case_dir.name}: re-run/compare (no runnable type with published results)"
        )

    # 7. Figures are well-formed XML.
    figures_dir = case_dir / "figures"
    if figures_dir.is_dir():
        for figure in sorted(figures_dir.glob("*.svg")):
            try:
                ET.parse(figure)
            except (OSError, ET.ParseError) as error:
                checker.check(
                    False, f"figure {figure.name} is well-formed SVG", str(error)
                )
            else:
                checker.check(True, f"figure {figure.name} is well-formed SVG")

    # 8. Public outputs carry no precise/private coordinate fields.
    results_dir = case_dir / "results"
    if results_dir.is_dir():
        for path in sorted(results_dir.glob("*")):
            if path.suffix == ".csv":
                scan_csv(path, checker)
            elif path.suffix in {".json", ".geojson"}:
                scan_json(path, checker)


def resolve_case(name: str) -> Path | None:
    text = str(name or "").strip()
    if (
        not text
        or text in {".", ".."}
        or text.startswith(".")
        or "/" in text
        or "\\" in text
    ):
        return None
    path = (CASES_DIR / text).resolve()
    if path.parent != CASES_DIR.resolve() or not path.is_dir():
        return None
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--all", action="store_true", help="verify every case under cases/ (default)"
    )
    group.add_argument(
        "--case", metavar="ID", help="verify one case named under cases/"
    )
    group.add_argument(
        "--case-path",
        metavar="PATH",
        help="verify one case directory by path (e.g. a temp copy; used by the factory orchestrator)",
    )
    options = parser.parse_args(argv)

    if not FIGURE_BY_TYPE <= set(COMPARE_BY_TYPE):
        print(
            "error: FIGURE_BY_TYPE is not a subset of COMPARE_BY_TYPE: "
            f"{sorted(FIGURE_BY_TYPE - set(COMPARE_BY_TYPE))}",
            file=sys.stderr,
        )
        return 2
    if options.case_path:
        path = Path(options.case_path)
        if not path.is_dir():
            print(
                f"error: case path is not a directory: {options.case_path!r}",
                file=sys.stderr,
            )
            return 2
        case_dirs = [path.resolve()]
    elif options.case:
        case_dir = resolve_case(options.case)
        if case_dir is None:
            print(f"error: unknown case: {options.case!r}", file=sys.stderr)
            return 2
        case_dirs = [case_dir]
    elif CASES_DIR.is_dir():
        case_dirs = [
            path
            for path in sorted(CASES_DIR.iterdir())
            if path.is_dir() and not path.name.startswith(".")
        ]
    else:
        case_dirs = []
    if not case_dirs:
        print(f"error: no cases found under {CASES_DIR}", file=sys.stderr)
        return 2

    checker = Checker()
    for case_dir in case_dirs:
        verify_case(case_dir, checker)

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
