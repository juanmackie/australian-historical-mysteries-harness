"""Dating/provenance type plugin (config ``type`` = ``dating-provenance``).

Temporal constraint solving for an undated photo, map or document (200x
plan sections 3.1-B/C, 4 and 6-P4). Each item starts with a claimed year
interval and is narrowed by dated constraints read from the evidence:
a *terminus post quem* (TPQ: the item cannot be earlier than this year)
and a *terminus ante quem* (TAQ: the item cannot be later than this
year). The result is an interval intersection, not a date.

Runner signature: ``fn(case_dir, output_dir) -> int`` (see
``src/types``). Sources are validated with ``validate_case`` first
(return 1 on errors, like the other plugins).

Config schema (missing or malformed values raise
``KeyError``/``TypeError``/``ValueError``/``OSError``, which ``src.run``
converts to exit 2):

- ``case_id`` (optional): defaults to the case-directory name.
- ``synthetic`` (bool) and ``label``: see
  ``src.types.common.synthetic_label``.
- ``runner_title`` (optional): stdout title prefix. Default: config
  ``case_id``, else the case-directory name.
- ``public_precision``: ``model_decimals`` and ``candidate_decimals``,
  both non-negative integers. They are validated for cross-type schema
  consistency only: this type publishes no coordinates at all, so there
  is nothing to round. ``model_decimals`` is still the limit passed to
  ``assert_public_safe`` on the JSON report.
- ``items_csv`` and ``constraints_csv``: paths relative to the case
  directory. Each must stay inside the case directory or ``ValueError``
  is raised.
- ``default_range`` (optional object): ``earliest_year`` and/or
  ``latest_year``, each an integer, used for an item bound the claimed
  years leave empty. When both are present ``earliest_year <=
  latest_year`` is required. Unknown keys are rejected.

``items.csv`` columns: ``item_id``, ``label``, ``claimed_earliest_year``,
``claimed_latest_year``, ``source_ids``, ``notes``. The claimed years may
be empty (then ``default_range`` must supply that bound).

``constraints.csv`` columns: ``item_id``, ``kind``, ``year``,
``source_ids``, ``note``. ``kind`` is ``terminus_post_quem`` or
``terminus_ante_quem``; any other value raises ``ValueError``. Rows are
applied to their item in file order.

Logic per item:

1. Claimed interval ``[claimed_earliest or default earliest,
   claimed_latest or default latest]``. An inverted claimed interval is
   malformed and raises ``ValueError`` (exit 2).
2. Apply each constraint in order: TPQ sets ``start = max(start, year)``;
   TAQ sets ``end = min(end, year)``.
3. A constraint *conflicts* when it cannot hold with the running
   interval before it is applied (TPQ year after the running end, or TAQ
   year before the running start). Each conflicting row is listed in
   ``contradictions``; every applied row keeps its post-application
   interval in the JSON report.
4. ``feasible`` is ``start <= end`` after every constraint;
   ``width_years`` is ``end - start + 1`` when feasible, else 0.

Ranking: feasible items first, by ``(width_years ascending, item_id)``,
then infeasible items by ``item_id``. The narrowest feasible interval
ranks first, so it comes with the least search left; an infeasible item
is always last whatever its numbers, because an empty interval carries
no priority information. Infeasible rows keep the raw inverted
``[start, end]`` so the contradiction is visible.

Outputs:

- ``results/dating_ranked.csv`` columns ``rank, item_id, label,
  earliest_year, latest_year, width_years, feasible, contradictions,
  source_ids``. ``feasible`` is ``true``/``false``; contradictions are
  joined with ``"; "`` (empty when none) as
  ``"<kind> <year> [<source_ids>]"``; ``source_ids`` is the item's own
  column verbatim.
- ``results/dating_ranked.md``: the ranked table plus the caveat that an
  interval is an intersection, not a proven date.
- ``results/dating_report.json``: case metadata, method, every item with
  its applied constraints and running interval, and totals. Checked with
  ``assert_public_safe``.

No figure is written: this type has no coordinates or geometry, so an
SVG map would add nothing. ``methodology/verify.py`` compares figures
only for the types in its ``FIGURE_BY_TYPE`` set, which deliberately
excludes ``dating-provenance``.

Honesty limits (v1): constraints are exact years, not fuzzy ranges; they
are applied independently even when they come from the same source (a
single wrong source can empty an interval); and a non-empty interval is
only as good as the claimed range and the transcribed rows. A person must
check the cited records.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path

from src.geo_output import assert_public_safe, write_csv, write_json
from src.source_table import load_sources, validate_case
from src.types.common import _optional_config_string, synthetic_label

ITEM_FIELDS = (
    "item_id",
    "label",
    "claimed_earliest_year",
    "claimed_latest_year",
    "source_ids",
    "notes",
)
CONSTRAINT_FIELDS = ("item_id", "kind", "year", "source_ids", "note")

TERMINUS_POST_QUEM = "terminus_post_quem"
TERMINUS_ANTE_QUEM = "terminus_ante_quem"
CONSTRAINT_KINDS = (TERMINUS_POST_QUEM, TERMINUS_ANTE_QUEM)

RANKED_FIELDS = (
    "rank",
    "item_id",
    "label",
    "earliest_year",
    "latest_year",
    "width_years",
    "feasible",
    "contradictions",
    "source_ids",
)

_YEAR_RE = re.compile(r"^[+-]?\d+$")

METHOD = (
    "temporal constraint intersection: claimed interval narrowed by "
    "terminus post quem / terminus ante quem rows; an empty intersection "
    "is infeasible"
)


@dataclass(frozen=True)
class Item:
    item_id: str
    label: str
    claimed_earliest: int | None
    claimed_latest: int | None
    source_ids: str
    notes: str


@dataclass(frozen=True)
class Constraint:
    item_id: str
    kind: str
    year: int
    source_ids: str
    note: str
    line: int

    def describe(self) -> str:
        sources = f" [{self.source_ids}]" if self.source_ids else ""
        return f"{self.kind} {self.year}{sources}"


@dataclass(frozen=True)
class AppliedConstraint:
    constraint: Constraint
    interval_after: tuple[int, int]
    conflict: bool


@dataclass(frozen=True)
class ItemInterval:
    item: Item
    earliest: int
    latest: int
    feasible: bool
    applied: tuple[AppliedConstraint, ...]

    @property
    def width_years(self) -> int:
        return self.latest - self.earliest + 1 if self.feasible else 0

    @property
    def contradictions(self) -> tuple[Constraint, ...]:
        return tuple(
            applied.constraint for applied in self.applied if applied.conflict
        )


def _year(value: object, where: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{where}: a boolean is not a year")
    if isinstance(value, int):
        return value
    text = str(value if value is not None else "").strip()
    if not _YEAR_RE.match(text):
        raise ValueError(f"{where}: {text!r} is not an integer year")
    return int(text)


def _resolve_inside(case_dir: Path, value: object, where: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty string")
    base = case_dir.resolve()
    resolved = (case_dir / value.strip()).resolve()
    if base not in resolved.parents:
        raise ValueError(f"{where} must stay inside the case directory")
    return resolved


def _public_precision(config: dict) -> tuple[int, int]:
    raw = config["public_precision"]
    if not isinstance(raw, dict):
        raise ValueError("case-config 'public_precision' must be an object")
    unknown = sorted(set(raw) - {"model_decimals", "candidate_decimals"})
    if unknown:
        raise ValueError(
            "case-config 'public_precision' has unknown key(s): "
            + ", ".join(unknown)
        )
    values: dict[str, int] = {}
    for key in ("model_decimals", "candidate_decimals"):
        if key not in raw:
            raise ValueError(f"case-config public_precision.{key} is required")
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(
                f"case-config public_precision.{key} must be an integer"
            )
        if value < 0:
            raise ValueError(
                f"case-config public_precision.{key} must be non-negative"
            )
        values[key] = value
    return values["model_decimals"], values["candidate_decimals"]


def _default_range(config: dict) -> tuple[int | None, int | None]:
    raw = config.get("default_range")
    if raw is None:
        return None, None
    if not isinstance(raw, dict):
        raise ValueError("case-config 'default_range' must be an object")
    unknown = sorted(set(raw) - {"earliest_year", "latest_year"})
    if unknown:
        raise ValueError(
            "case-config 'default_range' has unknown key(s): "
            + ", ".join(unknown)
        )
    earliest = (
        _year(raw["earliest_year"], "case-config default_range.earliest_year")
        if "earliest_year" in raw
        else None
    )
    latest = (
        _year(raw["latest_year"], "case-config default_range.latest_year")
        if "latest_year" in raw
        else None
    )
    if earliest is not None and latest is not None and earliest > latest:
        raise ValueError(
            "case-config default_range earliest_year must be <= latest_year"
        )
    return earliest, latest


def _read_rows(path: Path, required: tuple[str, ...]) -> list[tuple[int, dict]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = [name.strip() for name in (reader.fieldnames or [])]
        missing = [name for name in required if name not in header]
        if missing:
            raise ValueError(
                f"{path}: missing required column(s): {', '.join(missing)}"
            )
        rows: list[tuple[int, dict]] = []
        for line_number, raw in enumerate(reader, start=2):
            row = {
                key: ((value or "").strip() if isinstance(value, str) else value)
                for key, value in (raw or {}).items()
                if key
            }
            if not any(isinstance(value, str) and value for value in row.values()):
                continue
            rows.append((line_number, row))
    return rows


def _read_items(path: Path) -> list[Item]:
    items: list[Item] = []
    seen: set[str] = set()
    for line_number, row in _read_rows(path, ITEM_FIELDS):
        item_id = row.get("item_id") or ""
        if not item_id:
            raise ValueError(f"{path}:{line_number}: item_id is empty")
        if item_id in seen:
            raise ValueError(
                f"{path}:{line_number}: duplicate item_id {item_id!r}"
            )
        seen.add(item_id)
        earliest_text = row.get("claimed_earliest_year") or ""
        latest_text = row.get("claimed_latest_year") or ""
        items.append(
            Item(
                item_id=item_id,
                label=row.get("label") or "",
                claimed_earliest=(
                    _year(earliest_text, f"{path}:{line_number} claimed_earliest_year")
                    if earliest_text
                    else None
                ),
                claimed_latest=(
                    _year(latest_text, f"{path}:{line_number} claimed_latest_year")
                    if latest_text
                    else None
                ),
                source_ids=row.get("source_ids") or "",
                notes=row.get("notes") or "",
            )
        )
    if not items:
        raise ValueError(f"{path}: no items")
    return items


def _read_constraints(path: Path, item_ids: set[str]) -> list[Constraint]:
    constraints: list[Constraint] = []
    for line_number, row in _read_rows(path, CONSTRAINT_FIELDS):
        item_id = row.get("item_id") or ""
        if not item_id:
            raise ValueError(f"{path}:{line_number}: item_id is empty")
        if item_id not in item_ids:
            raise ValueError(
                f"{path}:{line_number}: item_id {item_id!r} has no row in "
                "items.csv"
            )
        kind = row.get("kind") or ""
        if kind not in CONSTRAINT_KINDS:
            raise ValueError(
                f"{path}:{line_number}: unknown constraint kind {kind!r} "
                f"(expected one of: {', '.join(CONSTRAINT_KINDS)})"
            )
        constraints.append(
            Constraint(
                item_id=item_id,
                kind=kind,
                year=_year(row.get("year"), f"{path}:{line_number} year"),
                source_ids=row.get("source_ids") or "",
                note=row.get("note") or "",
                line=line_number,
            )
        )
    return constraints


def _solve_item(
    item: Item,
    constraints: list[Constraint],
    default_earliest: int | None,
    default_latest: int | None,
) -> ItemInterval:
    start = (
        item.claimed_earliest
        if item.claimed_earliest is not None
        else default_earliest
    )
    end = (
        item.claimed_latest if item.claimed_latest is not None else default_latest
    )
    if start is None:
        raise ValueError(
            f"item {item.item_id!r}: no claimed earliest year and no "
            "default_range.earliest_year"
        )
    if end is None:
        raise ValueError(
            f"item {item.item_id!r}: no claimed latest year and no "
            "default_range.latest_year"
        )
    if start > end:
        raise ValueError(
            f"item {item.item_id!r}: malformed claimed range "
            f"[{start}, {end}] (earliest > latest)"
        )
    applied: list[AppliedConstraint] = []
    for constraint in constraints:
        if constraint.kind == TERMINUS_POST_QUEM:
            conflict = constraint.year > end
            start = max(start, constraint.year)
        else:
            conflict = constraint.year < start
            end = min(end, constraint.year)
        applied.append(
            AppliedConstraint(
                constraint=constraint,
                interval_after=(start, end),
                conflict=conflict,
            )
        )
    return ItemInterval(
        item=item,
        earliest=start,
        latest=end,
        feasible=start <= end,
        applied=tuple(applied),
    )


def _rank(intervals: list[ItemInterval]) -> list[ItemInterval]:
    feasible = sorted(
        (interval for interval in intervals if interval.feasible),
        key=lambda interval: (interval.width_years, interval.item.item_id),
    )
    infeasible = sorted(
        (interval for interval in intervals if not interval.feasible),
        key=lambda interval: interval.item.item_id,
    )
    return feasible + infeasible


def _contradictions_text(interval: ItemInterval) -> str:
    return "; ".join(
        constraint.describe() for constraint in interval.contradictions
    )


def _write_ranked_markdown(
    path: Path, ranked: list[ItemInterval], label: str
) -> None:
    title = f"# Dating intervals · {label}" if label else "# Dating intervals"
    lines = [
        title,
        "",
        "| rank | item | interval | width | feasible | contradictions |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for rank, interval in enumerate(ranked, start=1):
        label_cell = interval.item.label.replace("|", "\\|")
        contradictions = (
            _contradictions_text(interval).replace("|", "\\|") or "none"
        )
        lines.append(
            f"| {rank} | {interval.item.item_id} {label_cell} | "
            f"[{interval.earliest}, {interval.latest}] | "
            f"{interval.width_years} | "
            f"{str(interval.feasible).lower()} | {contradictions} |"
        )
    lines.append("")
    lines.append(
        "Intervals are constraint intersections from the cited rows, not "
        "proven dates. An empty interval means the constraints as recorded "
        "cannot all hold."
    )
    lines.append(
        "Ranked by interval width (narrowest first), then item_id; "
        "infeasible items rank last. When constraints conflict, the named "
        "row is the first that empties the running interval in file order; "
        "reordering rows can change which row is named."
    )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _validate_source_references(
    items: list[Item], constraints: list[Constraint], case_dir: Path
) -> None:
    """Reject source_ids tokens in items/constraints absent from sources.csv.

    ``validate_case`` checks the source table and prose citations, not
    these CSV cells; without this cross-check a provenance runner would
    publish unresolvable citations verbatim.
    """
    known = {
        row.get("source_id", "") for row in load_sources(case_dir / "sources.csv")
    }
    known.discard("")

    def tokens(cell: str) -> list[str]:
        return [token for token in re.split(r"[;,\s]+", cell or "") if token]

    for item in items:
        for token in tokens(item.source_ids):
            if token not in known:
                raise ValueError(
                    f"item {item.item_id!r} cites unknown source_id {token!r} "
                    "(not in sources.csv)"
                )
    for constraint in constraints:
        for token in tokens(constraint.source_ids):
            if token not in known:
                raise ValueError(
                    f"constraint for item {constraint.item_id!r} "
                    f"(line {constraint.line}) cites unknown source_id "
                    f"{token!r} (not in sources.csv)"
                )


def _run_dating_provenance(case_dir: Path, output_dir: Path) -> int:
    output = output_dir
    results_dir = output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    config = json.loads((case_dir / "case-config.json").read_text(encoding="utf-8"))
    model_decimals, _candidate_decimals = _public_precision(config)
    default_earliest, default_latest = _default_range(config)
    items_path = _resolve_inside(case_dir, config["items_csv"], "case-config 'items_csv'")
    constraints_path = _resolve_inside(
        case_dir, config["constraints_csv"], "case-config 'constraints_csv'"
    )

    raw_case_id = config.get("case_id")
    case_id = str(raw_case_id) if raw_case_id else case_dir.name
    runner_title = _optional_config_string(config, "runner_title", case_id)
    synthetic, label = synthetic_label(config)
    print(f"{runner_title} · {label}" if label else runner_title)

    source_report = validate_case(case_dir)
    print(f"Source validation: {source_report.summary()}")
    if not source_report.ok:
        for error in source_report.errors:
            print(f"  ERROR {error}")
        return 1
    for warning in source_report.warnings:
        print(f"  WARN  {warning}")

    items = _read_items(items_path)
    item_ids = {item.item_id for item in items}
    constraints = _read_constraints(constraints_path, item_ids)
    _validate_source_references(items, constraints, case_dir)
    by_item: dict[str, list[Constraint]] = {item_id: [] for item_id in item_ids}
    for constraint in constraints:
        by_item[constraint.item_id].append(constraint)

    intervals = [
        _solve_item(item, by_item[item.item_id], default_earliest, default_latest)
        for item in items
    ]
    ranked = _rank(intervals)

    ranked_rows = [
        {
            "rank": rank,
            "item_id": interval.item.item_id,
            "label": interval.item.label,
            "earliest_year": interval.earliest,
            "latest_year": interval.latest,
            "width_years": interval.width_years,
            "feasible": str(interval.feasible).lower(),
            "contradictions": _contradictions_text(interval),
            "source_ids": interval.item.source_ids,
        }
        for rank, interval in enumerate(ranked, start=1)
    ]
    write_csv(results_dir / "dating_ranked.csv", ranked_rows, RANKED_FIELDS)
    _write_ranked_markdown(results_dir / "dating_ranked.md", ranked, label)

    feasible_count = sum(1 for interval in ranked if interval.feasible)
    report = {
        "case_id": case_id,
        "synthetic": synthetic,
        "label": label,
        "method": METHOD,
        "items": [
            {
                "item_id": interval.item.item_id,
                "label": interval.item.label,
                "earliest_year": interval.earliest,
                "latest_year": interval.latest,
                "width_years": interval.width_years,
                "feasible": interval.feasible,
                "applied_constraints": [
                    {
                        "kind": applied.constraint.kind,
                        "year": applied.constraint.year,
                        "source_ids": applied.constraint.source_ids,
                        "note": applied.constraint.note,
                        "interval_after": list(applied.interval_after),
                    }
                    for applied in interval.applied
                ],
            }
            for interval in ranked
        ],
        "totals": {
            "items": len(ranked),
            "feasible": feasible_count,
            "infeasible": len(ranked) - feasible_count,
        },
    }
    # Schema consistency only: this report has no coordinate-like keys,
    # so the public-safety walk proves nothing about the year values.
    assert_public_safe(report, max_decimals=model_decimals)
    write_json(results_dir / "dating_report.json", report)

    print("Dating intervals:")
    for rank, interval in enumerate(ranked, start=1):
        status = "feasible" if interval.feasible else "INFEASIBLE"
        detail = ""
        if interval.contradictions:
            detail = " (" + _contradictions_text(interval) + ")"
        print(
            f"  {rank}. {interval.item.item_id}: "
            f"[{interval.earliest}, {interval.latest}] "
            f"width {interval.width_years} {status}{detail}"
        )
    print(
        f"Items: {len(ranked)} ({feasible_count} feasible, "
        f"{len(ranked) - feasible_count} infeasible)"
    )
    print(f"Outputs written under {output}")
    return 0
