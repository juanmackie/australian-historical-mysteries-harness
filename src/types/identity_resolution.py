"""Identity-resolution type plugin (config ``type`` = ``identity-resolution``).

Cross-register name/identity sweep (200x plan sections 3.1-C, 4 and
6-P4): harvest two or more offline register exports, pair rows from
different registers that look like the same vessel, and rank the pairs
by how many fields disagree. A pair is a candidate match that needs
source checking, never an identification.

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
- ``public_precision``: ``model_decimals`` and ``candidate_decimals``.
  ``model_decimals`` rounds the published name similarity and is the
  limit passed to ``assert_public_safe``. ``candidate_decimals`` is
  validated for cross-type schema consistency only: this type publishes
  no candidate coordinates, so it has nothing to round.
- ``registers``: non-empty list of ``{"path": <CSV relative to the case
  directory>, "source": <label stored on every record>,
  "id_prefix": <optional prefix for generated row ids>}``. Each CSV is
  read with ``src.harvest.load_harvest_csv`` (offline only; no network).
- ``sweep`` (optional object): ``name_threshold``, ``max_year_diff``
  and ``max_tonnage_ratio``, passed to
  ``src.identity_sweep.find_identity_pairs``. Omitted keys use that
  module's uncalibrated v1 defaults. Unknown keys are rejected rather
  than silently ignored.

Outputs:

- ``results/identity_ranked.csv`` columns ``rank, pair_id, source_a,
  entry_a, source_b, entry_b, name_similarity, contradictions,
  agreements, vessel_name_a, vessel_name_b``. Pairs are ranked by
  (contradiction count descending, name similarity descending, then
  the pair keys), so the pairs that most need source checking come
  first. ``pair_id`` is ``"<source_a>:<entry_a>~<source_b>:<entry_b>"``;
  contradictions and agreements are joined with ``"; "``.
- ``results/identity_report.json``: per-register harvest counts, sweep
  totals and the ranked pairs with contradictions/agreements as lists.
  Checked with ``assert_public_safe``.
- ``results/identity_ranked.md``: ranked table with the caveat that a
  pair is not an identification.

No figure is written. This type has no coordinates or geometry, so an
SVG map would add nothing; ``methodology/verify.py`` compares figures
only for the types in its ``FIGURE_BY_TYPE`` set, which deliberately
excludes ``identity-resolution``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.geo_output import assert_public_safe, write_csv, write_json
from src.harvest import HarvestResult, load_harvest_csv
from src.identity_sweep import IdentityPair, find_identity_pairs, sweep_summary
from src.source_table import validate_case
from src.types.common import _optional_config_string, synthetic_label

RANKED_FIELDS = (
    "rank",
    "pair_id",
    "source_a",
    "entry_a",
    "source_b",
    "entry_b",
    "name_similarity",
    "contradictions",
    "agreements",
    "vessel_name_a",
    "vessel_name_b",
)

SWEEP_KEYS = ("name_threshold", "max_year_diff", "max_tonnage_ratio")

METHOD = (
    "cross-register identity sweep (src.identity_sweep.find_identity_pairs): "
    "normalized-name token similarity, era rule-out, and year/tonnage/type "
    "agreement and contradiction"
)


def _register_specs(config: dict, case_dir: Path) -> list[dict[str, str]]:
    raw = config["registers"]
    if not isinstance(raw, list) or not raw:
        raise ValueError("case-config 'registers' must be a non-empty list")
    specs: list[dict[str, str]] = []
    seen_sources: set[str] = set()
    seen_prefixes: set[str] = set()
    for index, item in enumerate(raw):
        where = f"case-config registers[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where} must be an object")
        path = item.get("path")
        source = item.get("source")
        id_prefix = item.get("id_prefix", "")
        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"{where}.path must be a non-empty string")
        if not isinstance(source, str) or not source.strip():
            raise ValueError(f"{where}.source must be a non-empty string")
        if not isinstance(id_prefix, str):
            raise ValueError(f"{where}.id_prefix must be a string")
        if source.strip() in seen_sources:
            raise ValueError(
                f"{where}.source duplicates an earlier register source "
                f"{source.strip()!r}: same-source rows never pair, so a "
                "duplicate entry would silently produce no pairs"
            )
        seen_sources.add(source.strip())
        if id_prefix:
            if id_prefix in seen_prefixes:
                raise ValueError(
                    f"{where}.id_prefix {id_prefix!r} is shared with an earlier "
                    "register: generated row-N ids would collide"
                )
            seen_prefixes.add(id_prefix)
        resolved = (case_dir / path.strip()).resolve()
        if case_dir.resolve() not in resolved.parents:
            raise ValueError(f"{where}.path must stay inside the case directory")
        specs.append(
            {"path": path.strip(), "source": source.strip(), "id_prefix": id_prefix}
        )
    return specs


def _sweep_options(config: dict) -> dict[str, float | int]:
    raw = config.get("sweep", {})
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("case-config 'sweep' must be an object")
    unknown = sorted(set(raw) - set(SWEEP_KEYS))
    if unknown:
        raise ValueError(
            "case-config 'sweep' has unknown key(s): " + ", ".join(unknown)
        )
    options: dict[str, float | int] = {}
    for key, value in raw.items():
        if isinstance(value, bool):
            raise ValueError(f"case-config sweep {key!r} must be a number")
        if key == "max_year_diff":
            if not isinstance(value, int):
                raise ValueError(f"case-config sweep {key!r} must be an integer")
            options[key] = value
        else:
            options[key] = float(value)
    return options


def _pair_id(pair: IdentityPair) -> str:
    return f"{pair.source_a}:{pair.entry_a}~{pair.source_b}:{pair.entry_b}"


def _ranked_pairs(pairs: list[IdentityPair]) -> list[IdentityPair]:
    return sorted(
        pairs,
        key=lambda pair: (
            -len(pair.contradictions),
            -pair.name_similarity,
            pair.source_a,
            pair.entry_a,
            pair.source_b,
            pair.entry_b,
        ),
    )


def _name_map(records: list[dict[str, Any]]) -> dict[tuple[str, str], str]:
    """(source, entry_id) -> vessel name; the first record wins a duplicate."""
    names: dict[tuple[str, str], str] = {}
    for record in records:
        key = (record["source"], record["entry_id"])
        names.setdefault(key, str(record.get("vessel_name") or ""))
    return names


def _write_ranked_markdown(
    path: Path,
    ranked: list[IdentityPair],
    label: str,
    decimals: int,
) -> None:
    title = f"# Identity pairs · {label}" if label else "# Identity pairs"
    fmt = f"{{:.{decimals}f}}"
    lines = [
        title,
        "",
        "| rank | pair | similarity | contradictions |",
        "| --- | --- | --- | --- |",
    ]
    for rank, pair in enumerate(ranked, start=1):
        pair_cell = _pair_id(pair).replace("|", "\\|")
        contradictions = (
            "; ".join(pair.contradictions).replace("|", "\\|") or "none"
        )
        lines.append(
            f"| {rank} | {pair_cell} | "
            f"{fmt.format(pair.name_similarity)} | {contradictions} |"
        )
    lines.append("")
    lines.append(
        "Pairs are candidate same-vessel matches across registers; "
        "contradictions are fields that disagree and need source checking. "
        "A pair is not an identification. Ranked by contradiction count "
        "(descending), then name similarity."
    )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _run_identity_resolution(case_dir: Path, output_dir: Path) -> int:
    output = output_dir
    results_dir = output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    config = json.loads((case_dir / "case-config.json").read_text(encoding="utf-8"))
    decimals = int(config["public_precision"]["model_decimals"])
    # Validated for schema consistency with the other type plugins; this
    # type has no candidate coordinates, so there is nothing to round.
    int(config["public_precision"]["candidate_decimals"])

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

    specs = _register_specs(config, case_dir)
    sweep = _sweep_options(config)

    records: list[dict[str, Any]] = []
    register_entries: list[dict[str, Any]] = []
    for spec in specs:
        result: HarvestResult = load_harvest_csv(
            case_dir / spec["path"], spec["source"], id_prefix=spec["id_prefix"]
        )
        records.extend(result.records)
        register_entries.append(
            {
                "source": spec["source"],
                "path": spec["path"],
                "records": len(result.records),
                "skipped": len(result.skipped),
                "generated_ids": result.generated_ids,
                "unmatched_headers": list(result.unmatched_headers),
            }
        )
        print(
            f"Register {spec['source']} ({spec['path']}): "
            f"{len(result.records)} records, {len(result.skipped)} skipped, "
            f"{result.generated_ids} generated ids, "
            f"{len(result.unmatched_headers)} unmatched headers"
        )

    pairs = find_identity_pairs(records, **sweep)
    summary = sweep_summary(pairs)
    ranked = _ranked_pairs(pairs)
    names = _name_map(records)

    ranked_rows = [
        {
            "rank": rank,
            "pair_id": _pair_id(pair),
            "source_a": pair.source_a,
            "entry_a": pair.entry_a,
            "source_b": pair.source_b,
            "entry_b": pair.entry_b,
            "name_similarity": round(pair.name_similarity, decimals),
            "contradictions": "; ".join(pair.contradictions),
            "agreements": "; ".join(pair.agreements),
            "vessel_name_a": names.get((pair.source_a, pair.entry_a), ""),
            "vessel_name_b": names.get((pair.source_b, pair.entry_b), ""),
        }
        for rank, pair in enumerate(ranked, start=1)
    ]
    write_csv(results_dir / "identity_ranked.csv", ranked_rows, RANKED_FIELDS)

    _write_ranked_markdown(results_dir / "identity_ranked.md", ranked, label, decimals)

    report = {
        "case_id": case_id,
        "synthetic": synthetic,
        "label": label,
        "method": METHOD,
        "registers": register_entries,
        "totals": {
            "records": len(records),
            "pairs": summary["pairs"],
            "with_contradictions": summary["with_contradictions"],
            "by_contradiction_kind": summary["by_contradiction_kind"],
        },
        "pairs": [
            {
                "rank": rank,
                "pair_id": _pair_id(pair),
                "source_a": pair.source_a,
                "entry_a": pair.entry_a,
                "source_b": pair.source_b,
                "entry_b": pair.entry_b,
                "vessel_name_a": names.get((pair.source_a, pair.entry_a), ""),
                "vessel_name_b": names.get((pair.source_b, pair.entry_b), ""),
                "name_similarity": round(pair.name_similarity, decimals),
                "contradictions": list(pair.contradictions),
                "agreements": list(pair.agreements),
            }
            for rank, pair in enumerate(ranked, start=1)
        ],
    }
    assert_public_safe(report, max_decimals=decimals)
    write_json(results_dir / "identity_report.json", report)

    kinds = ", ".join(
        f"{kind}={count}"
        for kind, count in summary["by_contradiction_kind"].items()
    )
    print(
        f"Pairs: {summary['pairs']} "
        f"({summary['with_contradictions']} with contradictions)"
    )
    print(f"Contradiction kinds: {kinds or 'none'}")
    print(f"Outputs written under {output}")
    return 0
