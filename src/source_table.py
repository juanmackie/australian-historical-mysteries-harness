"""Validation for ``sources.csv`` and the claim-to-source links.

A source row is only useful if a reader can return to the record it describes.
This module enforces the fields that make that possible, checks that every
``[S:source_id]`` citation in a case's markdown resolves to a row, and verifies
SHA-256 digests for local evidence files.

Citation convention::

    The barque was reported off Cape Fictitious [S:SRC-0001].

A source cited this way is "key evidence" and must have a verbatim quote and a
locator.
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

SOURCE_FIELDS = (
    "source_id",
    "case_id",
    "date",
    "place",
    "observer_or_publication",
    "verbatim_quote",
    "locator",
    "archive_or_library",
    "url_or_reference",
    "accessed_date",
    "file_hash_sha256",
    "reliability_notes",
    "rights_or_access_notes",
)

REQUIRED_FIELDS = (
    "source_id",
    "case_id",
    "date",
    "place",
    "observer_or_publication",
    "locator",
    "url_or_reference",
    "accessed_date",
)

CITATION_RE = re.compile(r"\[S:([A-Za-z0-9][A-Za-z0-9._-]*)\]")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def parse_historical_date(value: object) -> date | None:
    """Parse YYYY, YYYY-MM or YYYY-MM-DD. Returns None if unparseable."""
    text = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_iso_date(value: object) -> date | None:
    """Parse a strict YYYY-MM-DD date (used for modern access dates)."""
    text = str(value or "").strip()
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def extract_citations(text: str) -> set[str]:
    """Return every source id cited as ``[S:id]`` in ``text``."""
    return set(CITATION_RE.findall(text or ""))


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def summary(self) -> str:
        status = "PASS" if self.ok else "FAIL"
        return (
            f"{status}: {self.checks} checks, "
            f"{len(self.errors)} errors, {len(self.warnings)} warnings"
        )


def load_sources(path: str | Path, report: ValidationReport | None = None) -> list[dict[str, str]]:
    """Load sources.csv and check its header. Returns rows as dictionaries."""
    result = report or ValidationReport()
    source_path = Path(path)
    with source_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = tuple(reader.fieldnames or ())
        missing = [name for name in SOURCE_FIELDS if name not in header]
        extra = [name for name in header if name not in SOURCE_FIELDS]
        for name in missing:
            result.error(f"sources.csv: missing column {name!r}")
        for name in extra:
            result.warn(f"sources.csv: extra column {name!r}")
        rows = [{key: (value or "").strip() for key, value in row.items()} for row in reader]
    result.checks += 1
    return rows


def validate_sources(
    path: str | Path,
    case_dir: str | Path | None = None,
    cited_ids: Iterable[str] | None = None,
    expected_case_id: str | None = None,
    verify_hashes: bool = True,
    report: ValidationReport | None = None,
) -> ValidationReport:
    """Validate a sources.csv file and its citations.

    ``cited_ids`` are the source ids referenced by the case prose. Each must
    exist and must carry a verbatim quote and locator. When ``case_dir`` is
    given, a ``url_or_reference`` that names an existing local file has its
    SHA-256 checked against ``file_hash_sha256``.
    """
    result = report or ValidationReport()
    rows = load_sources(path, result)
    citations = set(cited_ids or ())
    seen: set[str] = set()
    ids = {row.get("source_id", "") for row in rows}
    base = Path(case_dir) if case_dir else Path(path).resolve().parent

    for line_number, row in enumerate(rows, start=2):
        label = row.get("source_id") or f"line {line_number}"
        for name in REQUIRED_FIELDS:
            result.checks += 1
            if not row.get(name):
                result.error(f"{label}: required field {name!r} is empty")

        source_id = row.get("source_id", "")
        if source_id:
            if source_id in seen:
                result.error(f"{label}: duplicate source_id")
            seen.add(source_id)

        if row.get("date"):
            result.checks += 1
            if parse_historical_date(row["date"]) is None:
                result.error(f"{label}: date {row['date']!r} is not YYYY, YYYY-MM or YYYY-MM-DD")

        if row.get("accessed_date"):
            result.checks += 1
            if parse_iso_date(row["accessed_date"]) is None:
                result.error(f"{label}: accessed_date must be YYYY-MM-DD")

        if expected_case_id and row.get("case_id") and row["case_id"] != expected_case_id:
            result.error(
                f"{label}: case_id {row['case_id']!r} does not match {expected_case_id!r}"
            )

        if source_id in citations:
            result.checks += 2
            if not row.get("verbatim_quote"):
                result.error(f"{label}: key evidence cited in prose has no verbatim quote")
            if not row.get("locator"):
                result.error(f"{label}: key evidence cited in prose has no locator")

        if not row.get("reliability_notes"):
            result.warn(f"{label}: no reliability notes")
        if not row.get("rights_or_access_notes"):
            result.warn(f"{label}: no rights or access notes")

        digest = row.get("file_hash_sha256", "")
        if digest:
            result.checks += 1
            if not SHA256_RE.match(digest):
                result.error(f"{label}: file_hash_sha256 is not a lowercase 64-character hex digest")
            elif verify_hashes:
                reference = row.get("url_or_reference", "")
                local = base / reference
                if reference and local.is_file():
                    actual = sha256_file(local)
                    if actual != digest:
                        result.error(
                            f"{label}: SHA-256 mismatch for {reference} "
                            f"(expected {digest[:12]}..., got {actual[:12]}...)"
                        )
                else:
                    result.warn(f"{label}: hash present but {reference!r} is not a local file")

    for citation in sorted(citations):
        result.checks += 1
        if citation not in ids:
            result.error(f"citation [S:{citation}] has no row in sources.csv")

    return result


def validate_case(case_dir: str | Path, verify_hashes: bool = True) -> ValidationReport:
    """Validate a case's sources against the citations in its prose files."""
    case_path = Path(case_dir)
    sources_path = case_path / "sources.csv"
    result = ValidationReport()
    if not sources_path.is_file():
        result.error(f"{sources_path}: missing")
        return result
    citations: set[str] = set()
    for name in ("claim.md", "hypotheses.md", "research-trail.md"):
        path = case_path / name
        if path.is_file():
            citations |= extract_citations(path.read_text(encoding="utf-8"))
    return validate_sources(
        sources_path,
        case_dir=case_path,
        cited_ids=citations,
        expected_case_id=case_path.name,
        verify_hashes=verify_hashes,
        report=result,
    )
