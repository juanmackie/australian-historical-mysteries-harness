"""Import BOM observations or reanalysis CSVs for drift work.

The MVP does not call live weather APIs. Download an export yourself, keep the
raw file under ``raw/`` or ``cache/`` (gitignored), and convert it here into the
environment schema used by :mod:`src.drift`::

    time,wind_speed_ms,wind_from_deg,current_speed_ms,current_toward_deg

BOM wind direction is the direction the wind comes FROM. Reanalysis u/v
components are converted with that same convention.
"""

from __future__ import annotations

import csv
from datetime import datetime
from math import atan2, degrees, hypot
from pathlib import Path
from typing import Mapping, Sequence

BOM_DATA = "https://www.bom.gov.au/climate/data/"
TWENTIETH_CENTURY_REANALYSIS = "https://psl.noaa.gov/data/gridded/data.20thC_ReanV3.html"
ERA5 = "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels"

OUTPUT_FIELDS = (
    "time",
    "wind_speed_ms",
    "wind_from_deg",
    "current_speed_ms",
    "current_toward_deg",
)

_SPEED_TO_MS = {
    "m/s": 1.0,
    "ms": 1.0,
    "km/h": 1.0 / 3.6,
    "kmh": 1.0 / 3.6,
    "kph": 1.0 / 3.6,
    "knots": 0.514444,
    "kt": 0.514444,
}

_TIME_ALIASES = ("time", "date/time", "datetime", "date_time", "timestamp", "utc")
_WIND_SPEED_ALIASES = ("wind_speed_ms", "wind speed (km/h)", "wind speed", "wind_speed", "wspd")
_WIND_DIR_ALIASES = ("wind_from_deg", "wind direction (deg true)", "wind direction", "wind_dir", "wind dir (deg)", "wdir")


def _read_rows(path: str | Path) -> tuple[list[str], list[dict[str, str]]]:
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        header = list(reader.fieldnames or [])
        rows = [{key.strip(): (value or "").strip() for key, value in row.items()} for row in reader]
    return header, rows


def _pick(row: Mapping[str, str], aliases: Sequence[str]) -> str:
    lowered = {key.lower(): value for key, value in row.items()}
    for alias in aliases:
        value = lowered.get(alias.lower())
        if value:
            return value
    return ""


def _to_ms(value: str, unit: str) -> float | None:
    if not value:
        return None
    factor = _SPEED_TO_MS.get(unit.lower().strip())
    if factor is None:
        raise ValueError(f"unsupported speed unit {unit!r}; use one of {sorted(_SPEED_TO_MS)}")
    return float(value) * factor


def _write(path: str | Path, rows: Sequence[Mapping[str, object]]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def normalise_bom_observations(
    input_path: str | Path,
    output_path: str | Path,
    speed_unit: str = "km/h",
) -> list[dict[str, object]]:
    """Convert a BOM-style observation export.

    The time column must be ISO 8601. Wind direction is already the direction
    the wind comes FROM. No current is imported because BOM surface
    observations do not provide one.
    """
    _, rows = _read_rows(input_path)
    output: list[dict[str, object]] = []
    for index, row in enumerate(rows, start=2):
        time_text = _pick(row, _TIME_ALIASES)
        if not time_text:
            raise ValueError(f"row {index}: no time column")
        speed = _to_ms(_pick(row, _WIND_SPEED_ALIASES), speed_unit)
        direction = _pick(row, _WIND_DIR_ALIASES)
        output.append(
            {
                "time": datetime.fromisoformat(time_text).isoformat(),
                "wind_speed_ms": "" if speed is None else round(speed, 4),
                "wind_from_deg": direction,
                "current_speed_ms": "",
                "current_toward_deg": "",
            }
        )
    _write(output_path, output)
    return output


def normalise_reanalysis_components(
    input_path: str | Path,
    output_path: str | Path,
    u_column: str = "u10",
    v_column: str = "v10",
    current_u_column: str | None = None,
    current_v_column: str | None = None,
    speed_unit: str = "m/s",
) -> list[dict[str, object]]:
    """Convert eastward/northward u,v components to speed and direction.

    Wind direction is converted to the direction the wind comes FROM:
    ``wind_from = atan2(u, v) + 180``. Current direction is the direction the
    water moves TOWARD: ``atan2(u, v)``.
    """
    _, rows = _read_rows(input_path)
    factor = _SPEED_TO_MS.get(speed_unit.lower().strip())
    if factor is None:
        raise ValueError(f"unsupported speed unit {speed_unit!r}")
    output: list[dict[str, object]] = []
    for index, row in enumerate(rows, start=2):
        time_text = _pick(row, _TIME_ALIASES)
        if not time_text:
            raise ValueError(f"row {index}: no time column")
        u_text = row.get(u_column, "")
        v_text = row.get(v_column, "")
        wind_speed = wind_from = ""
        if u_text and v_text:
            u = float(u_text) * factor
            v = float(v_text) * factor
            wind_speed = round(hypot(u, v), 4)
            wind_from = round((degrees(atan2(u, v)) + 180.0) % 360.0, 2)
        current_speed = current_toward = ""
        if current_u_column and current_v_column:
            cu_text = row.get(current_u_column, "")
            cv_text = row.get(current_v_column, "")
            if cu_text and cv_text:
                cu = float(cu_text) * factor
                cv = float(cv_text) * factor
                current_speed = round(hypot(cu, cv), 4)
                current_toward = round(degrees(atan2(cu, cv)) % 360.0, 2)
        output.append(
            {
                "time": datetime.fromisoformat(time_text).isoformat(),
                "wind_speed_ms": wind_speed,
                "wind_from_deg": wind_from,
                "current_speed_ms": current_speed,
                "current_toward_deg": current_toward,
            }
        )
    _write(output_path, output)
    return output


def fetch_bom_stub(*args: object, **kwargs: object) -> None:
    """Live BOM retrieval is out of scope for the MVP."""
    raise NotImplementedError(
        "Live BOM retrieval is not implemented. Download an observation export "
        f"from {BOM_DATA} and import it with normalise_bom_observations()."
    )
