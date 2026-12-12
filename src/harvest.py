"""Harvest offline register CSV exports into identity-sweep records.

This is the WS-B harvester lane of the 200x plan (P2 harvesters, P6
cross-register contradiction sweep). It turns a manually downloaded
register export (AUCHD, Data SA shipwrecks, a state heritage register)
into the row shape read by :mod:`src.identity_sweep`, so the same vessel
with different dates or tonnages across registers becomes a candidate
contradiction pair.

Offline only. This module performs no network or live fetch: the operator
downloads the export, records the register's provenance, licence and terms
in ``sources.csv`` (see ``references/source-register.csv`` for the register
list and licence notes), and passes the local file to this module. Keeping
raw exports out of the repository is the operator's responsibility, as for
:mod:`src.connectors.shipwreck_register_import` (which remains the
importer for the candidates.csv schema; this module does not duplicate
its coordinate or candidate logic).

Header matching
---------------
Header names are matched case-insensitively and punctuation/space-
insensitively: a header is lowercased and every run of non-alphanumeric
characters becomes ``_`` (so ``"Vessel Name"``, ``"vessel-name"`` and
``"VESSEL_NAME"`` all normalize to ``vessel_name``). For each output field
the aliases below are tried in order, and the first header with a
non-empty value wins. If two headers normalize to the same alias, the
first non-empty value in file order is kept.

====================  =====================================================
Output field          Accepted header aliases (in preference order)
====================  =====================================================
``vessel_name``       vessel_name, wreck_name, name, site_name, ship_name
``entry_id``          entry_id, site_id, record_id, id, vhr_number,
                      register_id
``vessel_type``       vessel_type, type_or_rig, rig, type, site_type
``year``              year, year_lost, date_lost, date_event, loss_date,
                      date
``tonnage``           tonnage, tons, gross_tonnage, tonnage_or_size, size,
                      displacement
====================  =====================================================

These aliases are v1 guesses from published register field names; they
have not been validated against real exports (which are not available
offline). Extend the table when a real export shows a new header.

Row rules
---------
- ``source`` is the caller's ``source_label``, unchanged for every record.
- ``entry_id`` falls back to ``row-<index>`` (1-based data row index,
  counting skipped rows) when the row has no entry id or the CSV has no
  entry-id header at all. ``HarvestResult.generated_ids`` counts these, so
  a caller can warn: generated ids are stable only for one file ordering.
- A row with no resolvable vessel name is skipped with reason
  ``"no vessel name"``. Skipped entries are dicts with ``row`` (1-based
  data row index), ``reason``, and ``entry_id`` when the row had one.
- ``vessel_type`` defaults to ``""``; a missing or unparseable year or
  tonnage becomes ``None`` (the sweep then makes no claim for it).

Parsing rules and limitations
-----------------------------
- :func:`parse_year`: an int/float is used when it is integral and in
  1000-2999. Text yields the first standalone 4-digit number in 1000-2999
  ("4 June 1942", "1942-06-04" and "c.1911" give 1942, 1942 and 1911;
  "unknown" gives None). Two-digit years and out-of-range numbers are
  ignored, so "42" gives None rather than 1942.
- :func:`parse_tonnage`: an int/float is used when finite and positive.
  Text yields the first number found, with thousands commas removed
  ("3,353 tons" gives 3353.0, "950 tons" gives 950.0). Zero, negative or
  absent numbers give None. LIMITATION: a range such as "900-950" takes
  the first number only (900.0), not the midpoint or maximum.

CLI
---
``python -m src.harvest <csv> --source LABEL [--out PATH]``

The JSON summary ``{"source", "records", "skipped", "generated_ids"}``
(record count, skipped count and generated-id count) is always printed to
stdout. The records JSON array is written only when ``--out`` is given;
without it, stdout stays a single summary object. An unreadable input (or
unwritable output) prints an error to stderr and exits 2.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Output field -> accepted header aliases, in preference order. Aliases are
# written in normalized form (see _normalize_header).
ALIASES: dict[str, tuple[str, ...]] = {
    "vessel_name": ("vessel_name", "wreck_name", "name", "site_name", "ship_name"),
    "entry_id": (
        "entry_id",
        "site_id",
        "record_id",
        "id",
        "vhr_number",
        "register_id",
    ),
    "vessel_type": ("vessel_type", "type_or_rig", "rig", "type", "site_type"),
    "year": ("year", "year_lost", "date_lost", "date_event", "loss_date", "date"),
    "tonnage": (
        "tonnage",
        "tons",
        "gross_tonnage",
        "tonnage_or_size",
        "size",
        "displacement",
    ),
}

YEAR_MIN = 1000
YEAR_MAX = 2999

_HEADER_SEPARATOR = re.compile(r"[^a-z0-9]+")
_YEAR_RE = re.compile(r"(?<!\d)(\d{4})(?!\d)")
_NUMBER_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


@dataclass
class HarvestResult:
    """Normalised records plus what was skipped or invented.

    ``records`` are dicts in the identity-sweep row shape ``{source,
    entry_id, vessel_name, vessel_type, year, tonnage}``. ``skipped`` are
    dicts ``{row, reason[, entry_id]}``. ``generated_ids`` counts records
    whose entry id was invented from the row index.
    """

    records: list[dict[str, Any]]
    skipped: list[dict[str, Any]]
    generated_ids: int


def _normalize_header(value: object) -> str:
    """Lowercase and collapse non-alphanumeric runs to ``_``.

    ``"Vessel Name"``, ``"vessel-name"`` and ``"VESSEL_NAME"`` all become
    ``"vessel_name"``. Empty or punctuation-only headers become ``""``.
    """
    text = str(value or "").strip().lower()
    return _HEADER_SEPARATOR.sub("_", text).strip("_")


def _normalize_row(row: Mapping[str, Any]) -> dict[str, str]:
    """Map one raw row to normalized header -> stripped string value.

    The first non-empty value for a normalized header wins, so duplicate
    spellings (``"Name"`` and ``"name"``) do not silently overwrite data.
    """
    normalized: dict[str, str] = {}
    for key, value in row.items():
        if key is None:
            continue
        header = _normalize_header(key)
        if not header:
            continue
        text = "" if value is None else str(value).strip()
        if text and not normalized.get(header):
            normalized[header] = text
    return normalized


def _pick(row: Mapping[str, str], field: str) -> str:
    """First non-empty alias value for ``field``, else ``""``."""
    for alias in ALIASES[field]:
        value = row.get(alias)
        if value:
            return value
    return ""


def parse_year(value: object) -> int | None:
    """Plausible year (1000-2999) from a number or free text, else None.

    Int/float input must be finite, integral and in range. Text yields the
    first standalone 4-digit number in range, so "4 June 1942",
    "1942-06-04" and "c.1911" all parse, while "unknown", "42" and "9999"
    give None. Booleans are not years.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number) or not number.is_integer():
            return None
        year = int(number)
        return year if YEAR_MIN <= year <= YEAR_MAX else None
    for match in _YEAR_RE.finditer(str(value)):
        year = int(match.group(1))
        if YEAR_MIN <= year <= YEAR_MAX:
            return year
    return None


def parse_tonnage(value: object) -> float | None:
    """Positive finite tonnage from a number or free text, else None.

    Text yields the first number found with thousands commas removed
    ("3,353 tons" -> 3353.0, "950 tons" -> 950.0). Zero, negative and
    absent numbers give None. LIMITATION: "900-950" parses as 900.0 (the
    first number), not a midpoint.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) and number > 0 else None
    match = _NUMBER_RE.search(str(value))
    if not match:
        return None
    try:
        number = float(match.group(0).replace(",", ""))
    except ValueError:  # pragma: no cover - the regex only matches numbers
        return None
    return number if math.isfinite(number) and number > 0 else None


def harvest_rows(
    rows: Iterable[Mapping[str, Any]], source_label: str
) -> HarvestResult:
    """Normalise register rows into identity-sweep records.

    ``rows`` may be ``csv.DictReader`` rows or any mapping iterable; header
    matching, entry-id fallback and skip rules are documented in the
    module docstring. ``source_label`` is copied into every record as
    ``source`` (stripped; it is not validated here).
    """
    source = str(source_label).strip()
    records: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    generated_ids = 0
    for index, raw in enumerate(rows, start=1):
        row = _normalize_row(raw)
        name = _pick(row, "vessel_name")
        if not name:
            entry_id = _pick(row, "entry_id")
            item: dict[str, Any] = {"row": index, "reason": "no vessel name"}
            if entry_id:
                item["entry_id"] = entry_id
            skipped.append(item)
            continue
        entry_id = _pick(row, "entry_id")
        if not entry_id:
            entry_id = f"row-{index}"
            generated_ids += 1
        records.append(
            {
                "source": source,
                "entry_id": entry_id,
                "vessel_name": name,
                "vessel_type": _pick(row, "vessel_type"),
                "year": parse_year(_pick(row, "year")),
                "tonnage": parse_tonnage(_pick(row, "tonnage")),
            }
        )
    return HarvestResult(records=records, skipped=skipped, generated_ids=generated_ids)


def load_harvest_csv(path: str | Path, source_label: str) -> HarvestResult:
    """Harvest a UTF-8 (BOM-tolerant) CSV export at ``path``.

    Raises ``OSError`` when the file cannot be read; the CLI turns that
    into exit status 2.
    """
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        return harvest_rows(csv.DictReader(handle), source_label)


def _summary(result: HarvestResult, source_label: str) -> dict[str, Any]:
    return {
        "source": str(source_label).strip(),
        "records": len(result.records),
        "skipped": len(result.skipped),
        "generated_ids": result.generated_ids,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.harvest",
        description=(
            "Harvest an offline register CSV export into identity-sweep records. "
            "No network access is performed."
        ),
    )
    parser.add_argument("csv", type=Path, help="local register CSV export")
    parser.add_argument(
        "--source",
        required=True,
        help="source label stored on every record (for example AUCHD or DATA-SA)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="write the records JSON array here; without it only the summary prints",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns 0 on success and 2 on unreadable IO."""
    args = _build_parser().parse_args(argv)
    try:
        result = load_harvest_csv(args.csv, args.source)
    except (OSError, csv.Error, UnicodeDecodeError) as error:
        print(f"error: cannot read {args.csv}: {error}", file=sys.stderr)
        return 2
    if args.out is not None:
        try:
            args.out.write_text(
                json.dumps(result.records, indent=2) + "\n", encoding="utf-8"
            )
        except OSError as error:
            print(f"error: cannot write {args.out}: {error}", file=sys.stderr)
            return 2
    print(json.dumps(_summary(result, args.source)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
