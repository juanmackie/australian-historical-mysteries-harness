"""Catalogue AusSeabed / Geoscience Australia survey metadata.

This connector reads a metadata CSV that the researcher exports from the
AusSeabed data portal or a Geoscience Australia catalogue record. It does not
download bathymetry and it does not invent survey details. Raw downloads stay
outside the tracked tree.

Attribution: AusSeabed is an Australian national collaboration coordinated by
Geoscience Australia. Check each survey's licence before reuse.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

AUSSEABED_PORTAL = "https://www.ausseabed.gov.au/"
GEOSCIENCE_AUSTRALIA = "https://www.ga.gov.au/"

SURVEY_FIELDS = (
    "survey_id",
    "name",
    "region",
    "year",
    "vessel",
    "data_types",
    "resolution_m",
    "licence",
    "url",
    "notes",
)

_ALIASES: dict[str, tuple[str, ...]] = {
    "survey_id": ("survey_id", "id", "survey", "identifier"),
    "name": ("name", "survey_name", "title"),
    "region": ("region", "area", "location", "state"),
    "year": ("year", "survey_year", "date"),
    "vessel": ("vessel", "platform", "ship"),
    "data_types": ("data_types", "datatype", "data_type", "products"),
    "resolution_m": ("resolution_m", "resolution", "grid_size"),
    "licence": ("licence", "license", "rights"),
    "url": ("url", "link", "record"),
    "notes": ("notes", "remarks", "comment"),
}


def _pick(row: Mapping[str, str], aliases: tuple[str, ...]) -> str:
    lowered = {key.strip().lower(): (value or "").strip() for key, value in row.items()}
    for alias in aliases:
        value = lowered.get(alias.lower())
        if value:
            return value
    return ""


def _optional_float(value: str) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


@dataclass(frozen=True)
class SurveyMetadata:
    survey_id: str
    name: str = ""
    region: str = ""
    year: str = ""
    vessel: str = ""
    data_types: tuple[str, ...] = ()
    resolution_m: float | None = None
    licence: str = ""
    url: str = ""
    notes: str = ""

    def to_row(self) -> dict[str, object]:
        return {
            "survey_id": self.survey_id,
            "name": self.name,
            "region": self.region,
            "year": self.year,
            "vessel": self.vessel,
            "data_types": ";".join(self.data_types),
            "resolution_m": "" if self.resolution_m is None else self.resolution_m,
            "licence": self.licence,
            "url": self.url,
            "notes": self.notes,
        }


def parse_survey_metadata_csv(path: str | Path) -> list[SurveyMetadata]:
    """Parse a metadata export. Unknown columns are ignored, never invented."""
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        surveys = []
        for index, row in enumerate(reader, start=2):
            survey_id = _pick(row, _ALIASES["survey_id"])
            if not survey_id:
                raise ValueError(f"row {index}: no survey id")
            data_types = tuple(
                part.strip()
                for part in _pick(row, _ALIASES["data_types"]).replace("|", ";").split(";")
                if part.strip()
            )
            surveys.append(
                SurveyMetadata(
                    survey_id=survey_id,
                    name=_pick(row, _ALIASES["name"]),
                    region=_pick(row, _ALIASES["region"]),
                    year=_pick(row, _ALIASES["year"]),
                    vessel=_pick(row, _ALIASES["vessel"]),
                    data_types=data_types,
                    resolution_m=_optional_float(_pick(row, _ALIASES["resolution_m"])),
                    licence=_pick(row, _ALIASES["licence"]),
                    url=_pick(row, _ALIASES["url"]),
                    notes=_pick(row, _ALIASES["notes"]),
                )
            )
    return surveys


def summarise_surveys(surveys: Iterable[SurveyMetadata]) -> dict[str, object]:
    """Count surveys by region and list the data types present."""
    materialised = list(surveys)
    regions: dict[str, int] = {}
    types: set[str] = set()
    for survey in materialised:
        regions[survey.region or "unknown"] = regions.get(survey.region or "unknown", 0) + 1
        types.update(survey.data_types)
    return {
        "count": len(materialised),
        "regions": dict(sorted(regions.items())),
        "data_types": sorted(types),
    }


def download_survey_stub(survey_id: str, destination: str | Path | None = None) -> None:
    """Placeholder for survey download.

    Download from the AusSeabed portal after checking the survey licence, save
    the file under ``raw/`` (gitignored), and record its SHA-256 in sources.csv.
    """
    raise NotImplementedError(
        f"Survey download is not implemented for {survey_id!r}. Use {AUSSEABED_PORTAL} "
        "to download the survey manually, keep it under raw/, and record the licence "
        "and checksum."
    )
