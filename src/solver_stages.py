"""Advisory solver stages for the proactive loop (200x plan section 6-P5).

The plan turns the role-agent prompts into stage contracts. This module is
the v1, deterministic part of that seam: small stage functions that return
``(result, detail)`` where ``result`` is one of ``{"pass", "warn", "fail",
"skipped"}``. They add no agent behaviour and make no LLM calls; the
``solver`` hook in :mod:`src.proactive` is where future agent stages plug
in.

Advisory semantics
------------------
The proactive success gate is unchanged: ``target_reached`` still needs
the ``validate`` and ``quotes`` stages to pass and the maturity level to
reach the target. A ``warn``, ``fail`` or ``skipped`` advisory stage never
blocks success. Its result is ledgered evidence for a human or a future
Sceptic agent to read. ``src.proactive`` records an exception raised by an
advisory stage as ``"error"`` instead of crashing the solver; these
functions themselves return ``"fail"`` with a readable detail for the IO
errors they expect, so a direct caller sees the reason.

Stages
------
- :func:`reprint_stage` (``reprints``): near-duplicate ``verbatim_quote``
  rows in ``sources.csv``, using :func:`src.reprint_detector.find_reprint_groups`.
- :func:`sceptic_stage` (``sceptic``): claim-language lint findings in the
  case markdown, using :func:`src.claim_lint.scan_case`. This is the v1
  advisory adversarial check, not an agent.
- :func:`identity_stage` (``identity``): cross-register candidate pairs
  from the registers configured in ``case-config.json``, using
  :mod:`src.harvest` and :func:`src.identity_sweep.find_identity_pairs`.

``ADVISORY_STAGES`` maps those names to the functions.
``DEFAULT_ADVISORY_STAGES`` is what the default proactive solver runs:
``("reprints", "sceptic")``. ``identity`` is available but needs register
inputs configured, so it is not in the default set.

Missing versus unreadable inputs
-------------------------------
- Missing ``sources.csv``: ``skipped`` ("no sources.csv"). A case without
  sources yet is not an error, and ``validate`` already fails in that case.
- ``sources.csv`` that exists but cannot be read or parsed: ``fail`` with
  the error text. The file is there and broken, which differs from absent.
- No ``case-config.json`` or no ``registers`` key: ``skipped``. A case that
  does not configure registers has nothing to sweep.
- A configured register file that is missing or unreadable: ``fail``. The
  config promises an input that is not there, so the sweep would silently
  under-report.

Stdlib only, no network.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from src.claim_lint import scan_file
from src.harvest import load_harvest_csv
from src.identity_sweep import find_identity_pairs, sweep_summary
from src.reprint_detector import DEFAULT_THRESHOLD, find_reprint_groups
from src.source_table import ValidationReport, load_sources

STAGE_RESULTS = ("pass", "warn", "fail", "skipped")

# Detail strings go into logs; keep them bounded.
MAX_DETAIL = 200


def _truncate(text: str, limit: int = MAX_DETAIL) -> str:
    """``text`` capped at ``limit`` characters with an ellipsis marker."""
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def reprint_stage(
    case_dir: str | Path, threshold: float = DEFAULT_THRESHOLD
) -> tuple[str, str]:
    """Advisory reprint/independence check over ``sources.csv``.

    Loads the rows with :func:`src.source_table.load_sources` and groups
    near-duplicate ``verbatim_quote`` values with
    :func:`src.reprint_detector.find_reprint_groups` at ``threshold``
    (Jaccard similarity of word 5-shingles, default 0.8).

    Returns ``("warn", "<n> reprint group(s): a/b; c")`` when at least one
    group exists, else ``("pass", "no reprint groups")``. A missing
    ``sources.csv`` is ``("skipped", "no sources.csv")``; one that exists
    but cannot be read or parsed is ``("fail", ...)``. Header validity is
    the ``validate`` stage's job, not this one's.
    """
    path = Path(case_dir) / "sources.csv"
    if not path.is_file():
        return ("skipped", "no sources.csv")
    report = ValidationReport()
    try:
        rows = load_sources(path, report)
    except (OSError, csv.Error, UnicodeDecodeError) as error:
        return ("fail", _truncate(f"cannot read sources.csv: {error}"))
    if report.errors:
        return ("fail", _truncate(f"sources.csv invalid: {report.errors[0]}"))
    groups = find_reprint_groups(rows, threshold=threshold)
    if not groups:
        return ("pass", "no reprint groups")
    detail = "; ".join("/".join(group) for group in groups)
    return ("warn", _truncate(f"{len(groups)} reprint group(s): {detail}"))


def sceptic_stage(case_dir: str | Path) -> tuple[str, str]:
    """Advisory adversarial check v1: claim-language lint on the case prose.

    Scans ``*.md`` files directly under ``case_dir`` one file at a time
    with :func:`src.claim_lint.scan_file`, so findings in readable files
    survive an unreadable sibling. Findings give
    ``("warn", "<n> claim-language finding(s): path:line [label]; ...")``;
    no findings give ``("pass", "no claim-language findings")``. An
    unreadable file with findings elsewhere is ``warn`` (named in the
    detail); with no findings it is ``("fail", ...)``.

    This is a deterministic lint, not the Sceptic agent: it checks for
    completed-discovery claims, not the whole adversarial review.
    """
    findings = []
    unreadable: list[str] = []
    for md_path in sorted(Path(case_dir).glob("*.md")):
        try:
            findings.extend(scan_file(md_path))
        except (OSError, UnicodeDecodeError):
            unreadable.append(md_path.name)
    if findings:
        detail = "; ".join(
            f"{finding.source_name}:{finding.line_number} [{finding.label}]"
            for finding in findings
        )
        if unreadable:
            detail += f"; unreadable: {', '.join(unreadable)}"
        return (
            "warn",
            _truncate(f"{len(findings)} claim-language finding(s): {detail}"),
        )
    if unreadable:
        return (
            "fail",
            _truncate(f"cannot scan case markdown: {', '.join(unreadable)}"),
        )
    return ("pass", "no claim-language findings")


def _register_specs(
    case_dir: Path, register_inputs: Sequence[Mapping[str, Any]] | None
) -> tuple[list[Mapping[str, Any]] | None, tuple[str, str] | None]:
    """Resolve register specs from the argument or ``case-config.json``.

    Returns ``(specs, None)`` on success or ``(None, (result, detail))``
    when the stage should stop early.
    """
    if register_inputs is not None:
        specs: Any = list(register_inputs)
        if not specs:
            return (None, ("skipped", "no registers configured"))
        return (specs, None)
    config_path = case_dir / "case-config.json"
    if not config_path.is_file():
        return (None, ("skipped", "no case-config.json"))
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return (None, ("fail", _truncate(f"cannot read case-config.json: {error}")))
    if not isinstance(config, dict):
        return (None, ("fail", "case-config.json is not an object"))
    specs = config.get("registers")
    if not specs:
        return (None, ("skipped", "no registers configured"))
    if not isinstance(specs, list):
        return (None, ("fail", "case-config 'registers' must be a list"))
    return (specs, None)


def identity_stage(
    case_dir: str | Path,
    register_inputs: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[str, str]:
    """Advisory cross-register identity sweep.

    ``register_inputs`` overrides the case config: a sequence of mappings
    ``{"path": <CSV relative to case_dir>, "source": <label>,
    "id_prefix": <optional>}``. When it is None, the specs come from
    ``case-config.json`` key ``registers`` (same shape). Each CSV is
    harvested with :func:`src.harvest.load_harvest_csv` (offline), and all
    records are paired with :func:`src.identity_sweep.find_identity_pairs`
    at that module's uncalibrated v1 defaults (the identity-resolution
    runner applies a case's own ``sweep`` options; this advisory stage does
    not).

    Returns ``("warn", "<pairs> candidate pair(s), <n> with
    contradictions")`` when pairs exist, else ``("pass", "no identity
    pairs across <n> record(s)")``. No config or no registers is
    ``("skipped", ...)``. A malformed spec or a configured register file
    that is missing/unreadable is ``("fail", ...)``: the config promises an
    input that is not there.
    """
    case_path = Path(case_dir)
    specs, stop = _register_specs(case_path, register_inputs)
    if stop is not None:
        return stop
    assert specs is not None  # _register_specs returns one or the other
    records: list[dict[str, Any]] = []
    for index, item in enumerate(specs):
        if not isinstance(item, Mapping):
            return ("fail", f"registers[{index}] is not an object")
        path = item.get("path")
        source = item.get("source")
        id_prefix = item.get("id_prefix", "")
        if not isinstance(path, str) or not path.strip():
            return ("fail", f"registers[{index}].path must be a non-empty string")
        if not isinstance(source, str) or not source.strip():
            return ("fail", f"registers[{index}].source must be a non-empty string")
        if not isinstance(id_prefix, str):
            return ("fail", f"registers[{index}].id_prefix must be a string")
        resolved = (case_path / path.strip()).resolve()
        if not resolved.is_relative_to(case_path.resolve()):
            return (
                "fail",
                f"registers[{index}].path escapes case directory: {path.strip()}",
            )
        try:
            harvested = load_harvest_csv(
                resolved, source.strip(), id_prefix=id_prefix
            )
        except (OSError, csv.Error, UnicodeDecodeError) as error:
            return (
                "fail",
                _truncate(
                    f"register {source.strip()} ({path.strip()}) unreadable: {error}"
                ),
            )
        records.extend(harvested.records)
    pairs = find_identity_pairs(records)
    summary = sweep_summary(pairs)
    if summary["pairs"] == 0:
        return ("pass", f"no identity pairs across {len(records)} record(s)")
    return (
        "warn",
        f"{summary['pairs']} candidate pair(s), "
        f"{summary['with_contradictions']} with contradictions",
    )


ADVISORY_STAGES = {
    "reprints": reprint_stage,
    "sceptic": sceptic_stage,
    "identity": identity_stage,
}

DEFAULT_ADVISORY_STAGES = ("reprints", "sceptic")
