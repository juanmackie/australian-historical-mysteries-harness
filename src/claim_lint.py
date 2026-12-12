"""Claim-language lint: flag agent-completed-discovery claims in prose.

Hard invariant (200x plan section 2): agents must never declare a
wreck/site/vessel/aircraft discovered or a mystery solved. Only people
can set a case to Resolved, on an independent physical or archival
identifier. This module is the P0 guard for that invariant: it scans
agent-written markdown line by line and flags completed-discovery
phrasing so a human (or CI) can reject it before it ships.

Patterns (small, explicit, case-insensitive; see ``PATTERNS``):
    identified-the-object    identified + optional article + object noun
    object-passive-discovery object noun + was/is/has been ... +
                             identified/located/found/discovered
    located-the-object       located + optional article + object noun
    found-the-object         found + optional article + object noun
    discovered-the-object    discovered + optional article + object noun
    we-solved                we (+ have/had) solved
    case-solved              case is/was/has been solved
    solved-the-mystery       solved + the mystery
    mystery-solved           mystery is/was/has been solved

Object nouns are: shipwreck, wreck, site, vessel, aircraft.

Deliberately NOT flagged (narrowness is the point):

* Bare innocent uses with no object noun directly governed by the
  verb, e.g. a letter turning up in an archive, or a record being
  held by a library catalogue. ``found``/``located`` alone never flag.
* Directly negated claims only: suppression when ``not``/``never``/
  an ``n't`` contraction directly precedes the match (at most one
  word between), or a ``no ... has been <verb>`` phrase covers the
  match. An unrelated earlier negation does not suppress, so a
  confident claim with unrelated earlier words still flags. This
  covers README-style disclaimers such as a real wreck never
  having been confirmed by this repository.
* Blockquoted lines (stripped line starts with ``>``): quoted source
  speech is attributed evidence, not an agent claim.

There is deliberately no broader "talking about the lint itself"
exception in this v1: a meta exception would be a trivial bypass on
any line. Pattern descriptions above are worded to avoid literal
trigger phrasing, in the same spirit.

Scope of ``scan_case`` is v1 only: ``*.md`` files directly under the
case directory, non-recursive. It does not scan ``results/`` CSVs or
``evidence/`` excerpts; those are data, not agent claims.

Usage:
    python -m src.claim_lint <path...>

Each path may be a file or a case directory (scanned via
``scan_case``). Prints ``path:line: [label] snippet`` per finding and
exits 1 if any finding exists; otherwise prints a summary and exits 0.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

_MAX_SNIPPET = 200
_DIRECT_NEGATION_RE = re.compile(r"(?:\bnot\b|\bnever\b|\w+n't)(?:\s+[a-z']+)?$")
_NO_HAS_BEEN_RE = re.compile(
    r"\bno\s+(?:\w+\s+){0,3}?(?:has|have|had)\s+been\s+"
    r"(?:identified|located|found|discovered|solved)\b"
)

_OBJECT = r"(?:shipwreck|wreck|site|vessel|aircraft)"
_ARTICLE = r"(?:(?:the|this|that)\s+)?"
_PASSIVE_AUX = (
    r"(?:(?:was|is|were)\s+(?:now\s+)?"
    r"|(?:has|have)\s+(?:now\s+)?been\s+"
    r"|had\s+been\s+)"
)
_SOLVED_AUX = r"(?:is|was|has\s+been)"

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "identified-the-object",
        re.compile(r"\bidentified\s+" + _ARTICLE + _OBJECT + r"\b", re.IGNORECASE),
    ),
    (
        "object-passive-discovery",
        re.compile(
            r"\b" + _OBJECT + r"\s+" + _PASSIVE_AUX + r"(?:identified|located|found|discovered)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "located-the-object",
        re.compile(r"\blocated\s+" + _ARTICLE + _OBJECT + r"\b", re.IGNORECASE),
    ),
    (
        "found-the-object",
        re.compile(r"\bfound\s+" + _ARTICLE + _OBJECT + r"\b", re.IGNORECASE),
    ),
    (
        "discovered-the-object",
        re.compile(r"\bdiscovered\s+" + _ARTICLE + _OBJECT + r"\b", re.IGNORECASE),
    ),
    (
        "we-solved",
        re.compile(r"\bwe\s+(?:have\s+|had\s+)?solved\b", re.IGNORECASE),
    ),
    (
        "case-solved",
        re.compile(r"\bcase\s+" + _SOLVED_AUX + r"\s+(?:now\s+)?solved\b", re.IGNORECASE),
    ),
    (
        "solved-the-mystery",
        re.compile(r"\bsolved\s+the\s+mystery\b", re.IGNORECASE),
    ),
    (
        "mystery-solved",
        re.compile(r"\bmystery\s+" + _SOLVED_AUX + r"\s+(?:now\s+)?solved\b", re.IGNORECASE),
    ),
)


@dataclass
class Finding:
    """One claim-language hit on one line.

    ``source_name`` and ``path`` are aliases (likewise ``pattern`` and
    ``label``); both are kept in sync so callers may use either name.
    """

    source_name: str = ""
    line_number: int = 1
    pattern: str = ""
    snippet: str = ""
    path: str = ""
    label: str = ""

    def __post_init__(self) -> None:
        if self.path and not self.source_name:
            self.source_name = self.path
        elif self.source_name and not self.path:
            self.path = self.source_name
        if self.label and not self.pattern:
            self.pattern = self.label
        elif self.pattern and not self.label:
            self.label = self.pattern

    def __str__(self) -> str:
        return f"{self.source_name}:{self.line_number}: [{self.pattern}] {self.snippet}"


def _is_negated(line_lower: str, match: re.Match[str]) -> bool:
    prefix = line_lower[: match.start()].rstrip()
    if _DIRECT_NEGATION_RE.search(prefix):
        return True
    return bool(_NO_HAS_BEEN_RE.search(line_lower[: match.end()]))


def _snippet(line: str) -> str:
    stripped = line.strip()
    if len(stripped) <= _MAX_SNIPPET:
        return stripped
    return stripped[: _MAX_SNIPPET - 3] + "..."


def scan_text(text: str, source_name: str = "") -> list[Finding]:
    """Scan ``text`` line by line; return one Finding per pattern hit."""
    findings: list[Finding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith(">"):
            continue
        line_lower = line.lower()
        snippet = _snippet(line)
        for label, pattern in PATTERNS:
            match = pattern.search(line)
            if match is None:
                continue
            if _is_negated(line_lower, match):
                continue
            findings.append(
                Finding(
                    source_name=source_name,
                    line_number=line_number,
                    pattern=label,
                    snippet=snippet,
                )
            )
    return findings


def scan_file(path: str | Path) -> list[Finding]:
    """Scan one UTF-8 file. Raises OSError/UnicodeDecodeError; the CLI
    reports those as exit 2 instead of a traceback."""
    path = Path(path)
    return scan_text(path.read_text(encoding="utf-8"), source_name=str(path))


def scan_case(case_dir: str | Path) -> list[Finding]:
    """Scan ``*.md`` files directly under ``case_dir`` (non-recursive)."""
    case_dir = Path(case_dir)
    findings: list[Finding] = []
    for md_path in sorted(case_dir.glob("*.md")):
        findings.extend(scan_file(md_path))
    return findings


def _scan_path(path: Path) -> tuple[list[Finding], int]:
    if path.is_file():
        return scan_file(path), 1
    md_files = sorted(path.glob("*.md"))
    return scan_case(path), len(md_files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="src.claim_lint",
        description="Flag agent-completed-discovery claims in prose files "
        "or in *.md files directly under case directories.",
    )
    parser.add_argument("paths", nargs="+", help="file(s) or case directory/directories")
    args = parser.parse_args(argv)

    findings: list[Finding] = []
    files_scanned = 0
    for raw in args.paths:
        path = Path(raw)
        if not path.exists():
            print(f"claim_lint: no such path: {path}", file=sys.stderr)
            return 2
        try:
            hits, count = _scan_path(path)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"claim_lint: cannot read {path}: {exc}", file=sys.stderr)
            return 2
        findings.extend(hits)
        files_scanned += count

    if findings:
        for finding in findings:
            print(finding)
        return 1
    print(f"OK: no claim-language findings in {files_scanned} file(s) scanned")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
