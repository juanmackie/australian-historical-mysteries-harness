"""Import shipwreck-register CSVs into the candidates.csv schema.

Sources this is designed for: the Australasian Underwater Cultural Heritage
Database (AUCHD, the national register), Australian National Maritime Museum
collection records, and state heritage registers (NSW, Victoria, Western
Australia, Queensland, South Australia, Tasmania). The importer is a manual
tool: download the register yourself, keep the raw file under ``raw/`` or
``cache/`` (gitignored), and record its provenance in sources.csv.

Precise coordinates from a register are sensitive. They are written only to
an explicitly named private output (gitignored) and must be referred to the
relevant heritage authority before any public release. The public output
carries rounded coordinates only.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Mapping, Sequence

from src.geo_output import redact_latlon, write_csv

CANDIDATE_FIELDS = (
    "candidate_id",
    "case_id",
    "candidate_name_if_any",
    "type_or_rig",
    "date_event",
    "tonnage_or_size",
    "cargo_or_materials",
    "reference_point",
    "reported_bearing_degrees",
    "reported_distance_km",
    "position_lat",
    "position_lon",
    "position_precision",
    "public_lat",
    "public_lon",
    "discovered_or_surveyed_by",
    "source_ids",
    "notes",
)

_ALIASES: dict[str, tuple[str, ...]] = {
    "candidate_id": ("candidate_id", "id", "wreck_id", "site_id"),
    "candidate_name_if_any": ("candidate_name_if_any", "name", "vessel_name", "ship_name"),
    "type_or_rig": ("type_or_rig", "type", "rig", "vessel_type"),
    "date_event": ("date_event", "date", "date_lost", "loss_date", "year"),
    "tonnage_or_size": ("tonnage_or_size", "tonnage", "size", "length"),
    "cargo_or_materials": ("cargo_or_materials", "cargo", "materials"),
    "position_lat": ("position_lat", "lat", "latitude"),
    "position_lon": ("position_lon", "lon", "long", "longitude", "lng"),
    "discovered_or_surveyed_by": (
        "discovered_or_surveyed_by",
        "surveyed_by",
        "discovered_by",
        "finder",
    ),
    "source_ids": ("source_ids", "source_id", "register_id", "record_id"),
    "notes": ("notes", "remarks", "description", "comment"),
}

_DMS_RE = re.compile(
    r"""
    ^\s*
    (?P<deg>[+-]?\d+(?:\.\d+)?)
    (?:\s*[°d:\s]\s*(?P<min>\d+(?:\.\d+)?))?
    (?:\s*['′m:\s]\s*(?P<sec>\d+(?:\.\d+)?))?
    \s*["″]?\s*
    (?P<hemi>[NSEW])?
    \s*$
    """,
    re.VERBOSE | re.IGNORECASE,
)


def parse_coordinate(value: object, axis: str = "lat") -> float:
    """Parse decimal degrees or degrees/minutes/seconds with a hemisphere.

    Accepts ``-33.8688``, ``33 51 30 S``, ``151°12'00"E`` and similar forms.
    Never guesses a missing sign: a southern or western value must be negative
    or carry a hemisphere.
    """
    if axis not in {"lat", "lon"}:
        raise ValueError("axis must be 'lat' or 'lon'")
    text = str(value or "").strip()
    if not text:
        raise ValueError("empty coordinate")
    match = _DMS_RE.match(text)
    if not match:
        raise ValueError(f"cannot parse coordinate {text!r}")
    degrees = float(match.group("deg"))
    minutes = float(match.group("min") or 0)
    seconds = float(match.group("sec") or 0)
    if not (0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError(f"minutes/seconds out of range in {text!r}")
    hemisphere = (match.group("hemi") or "").upper()
    magnitude = abs(degrees) + minutes / 60.0 + seconds / 3600.0
    if hemisphere:
        if hemisphere in {"S", "W"}:
            result = -magnitude
        else:
            result = magnitude
        if degrees < 0 and hemisphere in {"N", "E"}:
            raise ValueError(f"conflicting sign and hemisphere in {text!r}")
    else:
        result = degrees + (minutes / 60.0 + seconds / 3600.0) * (1 if degrees >= 0 else -1)
    limit = 90.0 if axis == "lat" else 180.0
    if not -limit <= result <= limit:
        raise ValueError(f"{axis} out of range: {result}")
    return result


def _pick(row: Mapping[str, str], field: str) -> str:
    for alias in _ALIASES.get(field, (field,)):
        value = row.get(alias)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def normalise_register_csv(
    input_path: str | Path,
    case_id: str,
    public_output: str | Path,
    private_output: str | Path | None = None,
    source_prefix: str = "REG",
    decimals: int = 1,
    default_source_ids: Sequence[str] = (),
) -> list[dict[str, str]]:
    """Normalise a register CSV into public and private candidate tables.

    ``public_output`` always receives rounded coordinates and empty precise
    fields. ``private_output``, when given, receives the precise register
    coordinates and must stay gitignored.
    """
    if private_output is not None and Path(public_output).resolve() == Path(private_output).resolve():
        raise ValueError("public and private outputs must be different files")
    source = Path(input_path)
    with source.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        raw_rows = list(reader)
    if not raw_rows:
        raise ValueError(f"{source}: no register rows")

    public_rows: list[dict[str, str]] = []
    private_rows: list[dict[str, str]] = []
    for index, raw in enumerate(raw_rows, start=1):
        lat_text = _pick(raw, "position_lat")
        lon_text = _pick(raw, "position_lon")
        if not lat_text or not lon_text:
            raise ValueError(f"{source}: row {index} has no latitude/longitude")
        lat = parse_coordinate(lat_text, "lat")
        lon = parse_coordinate(lon_text, "lon")
        public_lat, public_lon = redact_latlon(lat, lon, decimals)
        candidate_id = _pick(raw, "candidate_id") or f"{source_prefix}-{index:04d}"
        source_ids = _pick(raw, "source_ids") or ";".join(default_source_ids)
        row = {
            "candidate_id": candidate_id,
            "case_id": case_id,
            "candidate_name_if_any": _pick(raw, "candidate_name_if_any"),
            "type_or_rig": _pick(raw, "type_or_rig"),
            "date_event": _pick(raw, "date_event"),
            "tonnage_or_size": _pick(raw, "tonnage_or_size"),
            "cargo_or_materials": _pick(raw, "cargo_or_materials"),
            "reference_point": "",
            "reported_bearing_degrees": "",
            "reported_distance_km": "",
            "position_lat": "",
            "position_lon": "",
            "position_precision": (
                f"register coordinate; public rounded to {decimals} decimal places; "
                "precise value in private file"
                if private_output is not None
                else f"register coordinate; public rounded to {decimals} decimal places"
            ),
            "public_lat": f"{public_lat:.{decimals}f}",
            "public_lon": f"{public_lon:.{decimals}f}",
            "discovered_or_surveyed_by": _pick(raw, "discovered_or_surveyed_by"),
            "source_ids": source_ids,
            "notes": _pick(raw, "notes"),
        }
        public_rows.append(row)
        private = dict(row)
        private["position_lat"] = f"{lat:.6f}"
        private["position_lon"] = f"{lon:.6f}"
        private_rows.append(private)

    write_csv(public_output, public_rows, CANDIDATE_FIELDS)
    if private_output is not None:
        write_csv(private_output, private_rows, CANDIDATE_FIELDS)
    return public_rows
