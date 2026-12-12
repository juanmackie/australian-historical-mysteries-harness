"""Event-reconstruction type plugin (config ``type`` = ``event-reconstruction``).

Timeline consistency checking for conflicting accounts of a dated
incident (200x plan sections 3.1-C, 4 and 6-P4). Each event carries one
recorded datetime and each relation asserts an order between two events.
The plugin checks every assertion against the recorded times and reports
the contradictions and any cycle in the asserted order. It never decides
which record is wrong.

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
- ``events_csv`` and ``relations_csv``: paths relative to the case
  directory. Each must stay inside the case directory or ``ValueError``
  is raised.

``events.csv`` columns: ``event_id``, ``label``, ``datetime``, ``actor``,
``source_ids``, ``notes``. ``event_id`` must be non-empty and unique
(a duplicate raises ``ValueError``); ``datetime`` must parse as ISO 8601
and at least one event row is required.

``relations.csv`` columns: ``from_event``, ``to_event``, ``kind``,
``source_ids``, ``note``. ``kind`` is ``before``, ``after`` or
``same_time``; any other value raises ``ValueError``. Both event ids must
exist in ``events.csv`` or ``ValueError`` is raised. An empty relation
list is allowed: a timeline with no asserted order.

Datetime handling: every value is parsed with
``datetime.fromisoformat``. A date-only value (``YYYY-MM-DD``) becomes
midnight. A value with a UTC offset is converted to UTC and made naive
(``astimezone(timezone.utc).replace(tzinfo=None)``) so all comparisons
use one clock. The outputs publish the normalized form
(``datetime.isoformat()``), not the original text.

Relation semantics (``from`` and ``to`` are the recorded datetimes):

- ``before``: asserted ``from < to``; satisfied only if strictly earlier.
- ``after``: asserted ``from > to``; satisfied only if strictly later.
- ``same_time``: asserted ``from == to``; satisfied only on equality.

A relation that is not satisfied is a *violation*: the recorded times
contradict the asserted order. A relation involving an event counts once
for each endpoint (once total when both endpoints are the same event).

Cycle detection: ``before`` edges are directed from ``from_event`` to
``to_event`` and ``after`` edges from ``to_event`` to ``from_event``;
``same_time`` is not a strict edge. :func:`find_cycles` works on that
graph:

1. Iterative Kosaraju computes the strongly connected components (SCCs)
   with sorted start nodes and sorted adjacency, so the result is
   deterministic. A node is a cycle member exactly when its SCC has more
   than one node or it has a self-loop. (Kahn's algorithm alone is not
   used for membership because its leftovers also include nodes that are
   merely downstream of a cycle.)
2. For each non-trivial SCC, in order of the sorted member list, a
   deterministic depth-first search from the smallest member returns one
   example cycle path, in discovery order, with the start node not
   repeated.

Outputs:

- ``results/events_ranked.csv`` columns ``rank, event_id, label,
  datetime, actor, violation_count, cycle_member, source_ids``. Events
  are sorted by ``(datetime, event_id)``, so the rank is the
  chronological position. ``violation_count`` counts the unsatisfied
  relations that involve the event; ``cycle_member`` is ``true``/``false``.
- ``results/timeline.md``: the chronological table, then a
  ``## Contradictions`` section with every violated relation (from -> to
  kind, datetimes, sources) and every example cycle path, then the fixed
  footnote that a violation does not decide which record is wrong.
- ``results/timeline_report.json``: case metadata, method, every event
  (ranked, with the relations checked for it), every relation with its
  satisfaction and normalized datetimes, the example cycles and totals.
  Checked with ``assert_public_safe``.

No figure is written: this type has no coordinates or geometry, so an
SVG map would add nothing. ``methodology/verify.py`` compares figures
only for the types in its ``FIGURE_BY_TYPE`` set, which deliberately
excludes ``event-reconstruction``.

Honesty limits (v1): a datetime is treated as exact, so a transcription
or timezone error can create or hide a contradiction; relations are
checked independently even when they come from the same source; and
neither a violation nor a cycle says which record is wrong. A person
must check the cited records.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

from src.geo_output import assert_public_safe, write_csv, write_json
from src.source_table import load_sources, validate_case
from src.types.common import _optional_config_string, synthetic_label

EVENT_FIELDS = ("event_id", "label", "datetime", "actor", "source_ids", "notes")
RELATION_FIELDS = ("from_event", "to_event", "kind", "source_ids", "note")

BEFORE = "before"
AFTER = "after"
SAME_TIME = "same_time"
RELATION_KINDS = (BEFORE, AFTER, SAME_TIME)

RANKED_FIELDS = (
    "rank",
    "event_id",
    "label",
    "datetime",
    "actor",
    "violation_count",
    "cycle_member",
    "source_ids",
)

METHOD = (
    "timeline consistency check: each relation asserts a strict or equal "
    "order between two recorded event datetimes; unsatisfied relations and "
    "cycles in the strict precedence graph are reported"
)


@dataclass(frozen=True)
class Event:
    event_id: str
    label: str
    when: datetime
    actor: str
    source_ids: str
    notes: str


@dataclass(frozen=True)
class Relation:
    from_event: str
    to_event: str
    kind: str
    source_ids: str
    note: str
    line: int

    def satisfied(self, moments: dict[str, datetime]) -> bool:
        first = moments[self.from_event]
        second = moments[self.to_event]
        if self.kind == BEFORE:
            return first < second
        if self.kind == AFTER:
            return first > second
        return first == second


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
                key.strip(): (
                    (value or "").strip() if isinstance(value, str) else value
                )
                for key, value in (raw or {}).items()
                if key and key.strip()
            }
            if not any(isinstance(value, str) and value for value in row.values()):
                continue
            rows.append((line_number, row))
    return rows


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


def _parse_datetime(value: object, where: str) -> datetime:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{where}: datetime is empty")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{where}: {text!r} is not an ISO 8601 datetime") from None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _read_events(path: Path) -> list[Event]:
    events: list[Event] = []
    seen: set[str] = set()
    for line_number, row in _read_rows(path, EVENT_FIELDS):
        event_id = row.get("event_id") or ""
        if not event_id:
            raise ValueError(f"{path}:{line_number}: event_id is empty")
        if event_id in seen:
            raise ValueError(f"{path}:{line_number}: duplicate event_id {event_id!r}")
        seen.add(event_id)
        events.append(
            Event(
                event_id=event_id,
                label=row.get("label") or "",
                when=_parse_datetime(
                    row.get("datetime"), f"{path}:{line_number} datetime"
                ),
                actor=row.get("actor") or "",
                source_ids=row.get("source_ids") or "",
                notes=row.get("notes") or "",
            )
        )
    if not events:
        raise ValueError(f"{path}: no events")
    return events


def _read_relations(path: Path, event_ids: set[str]) -> list[Relation]:
    relations: list[Relation] = []
    for line_number, row in _read_rows(path, RELATION_FIELDS):
        from_event = row.get("from_event") or ""
        to_event = row.get("to_event") or ""
        if not from_event or not to_event:
            raise ValueError(
                f"{path}:{line_number}: from_event and to_event are required"
            )
        for event_id in (from_event, to_event):
            if event_id not in event_ids:
                raise ValueError(
                    f"{path}:{line_number}: unknown event_id {event_id!r} "
                    "(no row in events.csv)"
                )
        kind = row.get("kind") or ""
        if kind not in RELATION_KINDS:
            raise ValueError(
                f"{path}:{line_number}: unknown relation kind {kind!r} "
                f"(expected one of: {', '.join(RELATION_KINDS)})"
            )
        relations.append(
            Relation(
                from_event=from_event,
                to_event=to_event,
                kind=kind,
                source_ids=row.get("source_ids") or "",
                note=row.get("note") or "",
                line=line_number,
            )
        )
    return relations


def _strongly_connected_components(
    adjacency: dict[str, list[str]],
) -> list[list[str]]:
    """Iterative Kosaraju on a sorted adjacency map; deterministic SCCs."""
    order: list[str] = []
    visited: set[str] = set()
    for start in sorted(adjacency):
        if start in visited:
            continue
        visited.add(start)
        stack: list[tuple[str, Iterator[str]]] = [
            (start, iter(adjacency[start]))
        ]
        while stack:
            node, targets = stack[-1]
            for target in targets:
                if target not in visited:
                    visited.add(target)
                    stack.append((target, iter(adjacency[target])))
                    break
            else:
                stack.pop()
                order.append(node)

    reverse: dict[str, list[str]] = {node: [] for node in adjacency}
    for source in adjacency:
        for target in adjacency[source]:
            reverse[target].append(source)
    for targets in reverse.values():
        targets.sort()

    components: list[list[str]] = []
    assigned: set[str] = set()
    for start in reversed(order):
        if start in assigned:
            continue
        assigned.add(start)
        component: list[str] = []
        stack = [start]
        while stack:
            node = stack.pop()
            component.append(node)
            for target in reverse[node]:
                if target not in assigned:
                    assigned.add(target)
                    stack.append(target)
        components.append(sorted(component))
    return components


def _cycle_through(
    start: str, members: set[str], adjacency: dict[str, list[str]]
) -> tuple[str, ...] | None:
    """First simple cycle from ``start`` back to ``start`` inside an SCC."""
    path = [start]
    on_path = {start}
    stack: list[tuple[str, Iterator[str]]] = [
        (start, iter([t for t in adjacency[start] if t in members]))
    ]
    while stack:
        node, targets = stack[-1]
        for target in targets:
            if target == start:
                return tuple(path)
            if target in on_path:
                continue
            on_path.add(target)
            path.append(target)
            stack.append(
                (target, iter([t for t in adjacency[target] if t in members]))
            )
            break
        else:
            stack.pop()
            path.pop()
            on_path.discard(node)
    return None


def find_cycles(
    nodes: Iterable[str], edges: Iterable[tuple[str, str]]
) -> tuple[list[tuple[str, ...]], list[str]]:
    """Return ``(example cycles, sorted cycle membership)``.

    ``edges`` are directed strict-precedence edges (earlier -> later).
    Membership is exact: a node is listed only when it lies on a cycle.
    One example cycle path is returned per non-trivial strongly connected
    component, starting at that component's smallest node and listing
    nodes in discovery order without repeating the start. The algorithm
    is documented in the module docstring.
    """
    adjacency: dict[str, list[str]] = {node: [] for node in sorted(nodes)}
    for source, target in edges:
        if target not in adjacency[source]:
            adjacency[source].append(target)
    for targets in adjacency.values():
        targets.sort()

    cycles: list[tuple[str, ...]] = []
    membership: set[str] = set()
    nontrivial: list[list[str]] = []
    for component in _strongly_connected_components(adjacency):
        if len(component) == 1 and component[0] not in adjacency[component[0]]:
            continue
        nontrivial.append(component)
    for component in sorted(nontrivial):
        members = set(component)
        membership |= members
        cycle = _cycle_through(component[0], members, adjacency)
        if cycle is not None:
            cycles.append(cycle)
    return cycles, sorted(membership)


def _involvements(
    event_id: str, relations: list[Relation]
) -> Iterator[tuple[int, str]]:
    for index, relation in enumerate(relations):
        if relation.from_event == event_id and relation.to_event == event_id:
            yield index, "self"
        elif relation.from_event == event_id:
            yield index, "from"
        elif relation.to_event == event_id:
            yield index, "to"


def _cell(value: str) -> str:
    return value.replace("|", "\\|")


def _write_timeline_markdown(
    path: Path,
    ranked: list[Event],
    moments: dict[str, datetime],
    relations: list[Relation],
    satisfied: list[bool],
    cycles: list[tuple[str, ...]],
    violation_counts: dict[str, int],
    label: str,
) -> None:
    title = f"# Event timeline · {label}" if label else "# Event timeline"
    lines = [
        title,
        "",
        "| rank | event | datetime | actor | violations |",
        "| --- | --- | --- | --- | --- |",
    ]
    for rank, event in enumerate(ranked, start=1):
        event_cell = _cell(f"{event.event_id} {event.label}".strip())
        lines.append(
            f"| {rank} | {event_cell} | {event.when.isoformat()} | "
            f"{_cell(event.actor)} | {violation_counts[event.event_id]} |"
        )

    lines.extend(["", "## Contradictions", ""])
    violated = [
        index for index, ok in enumerate(satisfied) if not ok
    ]
    if not violated and not cycles:
        lines.append("- none")
    for index in violated:
        relation = relations[index]
        sources = f" [{relation.source_ids}]" if relation.source_ids else ""
        lines.append(
            f"- {relation.from_event} -> {relation.to_event} "
            f"{relation.kind}: {moments[relation.from_event].isoformat()} -> "
            f"{moments[relation.to_event].isoformat()}{sources}"
        )
    for cycle in cycles:
        lines.append(f"- Cycle: {' -> '.join(cycle)} -> {cycle[0]}")
    lines.extend(
        [
            "",
            "A violated relation means the recorded times contradict the "
            "asserted order; it does not decide which record is wrong.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def _validate_source_references(
    events: list[Event], relations: list[Relation], case_dir: Path
) -> None:
    """Reject source_ids tokens absent from sources.csv.

    ``validate_case`` checks prose citations, not these CSV cells;
    without this cross-check a timeline would publish unresolvable
    citations verbatim (same rule as the dating plugin).
    """
    known = {
        row.get("source_id", "") for row in load_sources(case_dir / "sources.csv")
    }
    known.discard("")

    def tokens(cell: str) -> list[str]:
        return [token for token in re.split(r"[;,\s]+", cell or "") if token]

    for event in events:
        for token in tokens(event.source_ids):
            if token not in known:
                raise ValueError(
                    f"event {event.event_id!r} cites unknown source_id "
                    f"{token!r} (not in sources.csv)"
                )
    for relation in relations:
        for token in tokens(relation.source_ids):
            if token not in known:
                raise ValueError(
                    f"relation {relation.from_event!r} -> "
                    f"{relation.to_event!r} ({relation.kind}) cites unknown "
                    f"source_id {token!r} (not in sources.csv)"
                )


def _run_event_reconstruction(case_dir: Path, output_dir: Path) -> int:
    output = output_dir
    results_dir = output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    config = json.loads((case_dir / "case-config.json").read_text(encoding="utf-8"))
    model_decimals, _candidate_decimals = _public_precision(config)
    events_path = _resolve_inside(
        case_dir, config["events_csv"], "case-config 'events_csv'"
    )
    relations_path = _resolve_inside(
        case_dir, config["relations_csv"], "case-config 'relations_csv'"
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

    events = _read_events(events_path)
    moments = {event.event_id: event.when for event in events}
    relations = _read_relations(relations_path, set(moments))
    _validate_source_references(events, relations, case_dir)
    satisfied = [relation.satisfied(moments) for relation in relations]

    violation_counts = {event_id: 0 for event_id in moments}
    for index, relation in enumerate(relations):
        if satisfied[index]:
            continue
        violation_counts[relation.from_event] += 1
        if relation.to_event != relation.from_event:
            violation_counts[relation.to_event] += 1

    edges: list[tuple[str, str]] = []
    for relation in relations:
        if relation.kind == BEFORE:
            edges.append((relation.from_event, relation.to_event))
        elif relation.kind == AFTER:
            edges.append((relation.to_event, relation.from_event))
    cycles, cycle_members = find_cycles(moments, edges)
    member_set = set(cycle_members)

    ranked = sorted(events, key=lambda event: (event.when, event.event_id))

    ranked_rows = [
        {
            "rank": rank,
            "event_id": event.event_id,
            "label": event.label,
            "datetime": event.when.isoformat(),
            "actor": event.actor,
            "violation_count": violation_counts[event.event_id],
            "cycle_member": str(event.event_id in member_set).lower(),
            "source_ids": event.source_ids,
        }
        for rank, event in enumerate(ranked, start=1)
    ]
    write_csv(results_dir / "events_ranked.csv", ranked_rows, RANKED_FIELDS)

    _write_timeline_markdown(
        results_dir / "timeline.md",
        ranked,
        moments,
        relations,
        satisfied,
        cycles,
        violation_counts,
        label,
    )

    violated = sum(1 for ok in satisfied if not ok)
    report = {
        "case_id": case_id,
        "synthetic": synthetic,
        "label": label,
        "method": METHOD,
        "events": [
            {
                "rank": rank,
                "event_id": event.event_id,
                "label": event.label,
                "datetime": event.when.isoformat(),
                "actor": event.actor,
                "source_ids": event.source_ids,
                "notes": event.notes,
                "violation_count": violation_counts[event.event_id],
                "cycle_member": event.event_id in member_set,
                "relations_checked": [
                    {
                        "index": index,
                        "role": role,
                        "from_event": relations[index].from_event,
                        "to_event": relations[index].to_event,
                        "kind": relations[index].kind,
                        "satisfied": satisfied[index],
                    }
                    for index, role in _involvements(event.event_id, relations)
                ],
            }
            for rank, event in enumerate(ranked, start=1)
        ],
        "relations": [
            {
                "index": index,
                "from_event": relation.from_event,
                "to_event": relation.to_event,
                "kind": relation.kind,
                "satisfied": satisfied[index],
                "from_datetime": moments[relation.from_event].isoformat(),
                "to_datetime": moments[relation.to_event].isoformat(),
                "source_ids": relation.source_ids,
                "note": relation.note,
            }
            for index, relation in enumerate(relations)
        ],
        "cycles": [list(cycle) for cycle in cycles],
        "totals": {
            "events": len(events),
            "relations": len(relations),
            "violated": violated,
            # One example cycle per strongly connected component, not a
            # count of distinct cycles.
            "cycles": len(cycles),
            "cycle_groups": len(cycles),
        },
    }
    # Schema consistency only: this report has no coordinate-like keys,
    # so the public-safety walk proves nothing about the datetimes.
    assert_public_safe(report, max_decimals=model_decimals)
    write_json(results_dir / "timeline_report.json", report)

    print(
        f"Events: {len(events)}, relations: {len(relations)}, "
        f"violations: {violated}, cycles: {len(cycles)}"
    )
    print(f"Outputs written under {output}")
    return 0
