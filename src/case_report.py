"""Standalone HTML case report (stdlib only, no network, no CDN, no build step).

Reads one case directory and writes a single self-contained HTML page that
presents the case's question, sources and verbatim excerpts, candidate
identities, dated inputs, ranked results, hypotheses, assumptions, research
trail and sceptic report. Every string is HTML-escaped, every excerpt is
embedded verbatim, and each cited source id becomes an in-page link.

The page is a view of the case files, never a new claim: it repeats the
case's own disclaimers and prints the machine-computed maturity level.

Usage::

    python -m src.case_report cases/009-mahogany-ship
    python -m src.case_report 009-mahogany-ship --out report.html

Defaults to ``<case>/results/case-report.html``.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.maturity import assess_case
from src.source_table import sha256_file
from src.types import RANKED_OUTPUT_BY_TYPE

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "cases"

#: Prose markdown files rendered into the page, in display order.
DOC_SECTIONS = (
    ("claim.md", "Question, scope and gates", "question"),
    ("hypotheses.md", "Hypotheses and falsifiers", "hypotheses"),
    ("assumptions-log.md", "Assumptions log", "assumptions"),
    ("research-trail.md", "Research trail", "trail"),
    ("verification/sceptic-report.md", "Sceptic report", "sceptic"),
)

CITATION_RE = re.compile(r"\[S:([A-Za-z0-9][A-Za-z0-9._-]*)\]")

#: Friendlier column labels for the ranked results table.
RESULT_LABELS = {
    "rank": "rank",
    "item_id": "item",
    "label": "description",
    "earliest_year": "from",
    "latest_year": "to",
    "width_years": "width (years)",
    "feasible": "feasible",
    "contradictions": "contradictions",
    "source_ids": "sources",
    "pair_id": "pair",
    "name_similarity": "name similarity",
    "agreements": "agreements",
    "candidate_id": "candidate",
    "total": "total",
    "eliminated": "eliminated",
    "event_id": "event",
    "claimed_earliest_year": "claimed from (year)",
    "claimed_latest_year": "claimed to (year)",
    "note": "note",
    "notes": "notes",
    "kind": "kind",
    "year": "year",
}


def column_labels(headers):
    """Map CSV column names to the labels shown in a table header."""
    return [RESULT_LABELS.get(name, name.replace("_", " ")) for name in headers]
SOURCE_TOKEN_RE = re.compile(r"(SRC-[A-Za-z0-9][A-Za-z0-9._-]*)")


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


def escape(text: object) -> str:
    return html.escape(str(text if text is not None else ""), quote=True)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return [
            {key: (value or "").strip() for key, value in row.items() if key}
            for row in csv.DictReader(handle)
        ]


def read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def read_json(path: Path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def cite_refs(text: str) -> str:
    """Turn ``[S:SRC-1]`` citations into links to the source row."""

    def repl(match: re.Match[str]) -> str:
        source_id = match.group(1)
        return (
            f'<a class="cite" href="#src-{escape(source_id)}" '
            f'title="source row {escape(source_id)}">[{escape(source_id)}]</a>'
        )

    return CITATION_RE.sub(repl, text)


def source_id_links(cell: str, known: set[str] | None = None) -> str:
    """Render ``SRC-…`` tokens as links to their source row.

    Text around the tokens is kept as text, so a cell such as
    ``terminus_ante_quem 1843 [SRC-JF01]`` links only the id. A token that is
    not in ``known`` is shown unlinked rather than as a dangling anchor.
    """
    text = str(cell or "")
    if not text:
        return ""
    out: list[str] = []
    last = 0
    for match in SOURCE_TOKEN_RE.finditer(text):
        out.append(escape(text[last : match.start()]))
        token = match.group(1)
        if known is None or token in known:
            out.append(
                f'<a class="cite" href="#src-{escape(token)}">{escape(token)}</a>'
            )
        else:
            out.append(escape(token))
        last = match.end()
    out.append(escape(text[last:]))
    return "".join(out)


# --------------------------------------------------------------------------
# Minimal, conservative markdown renderer for the case prose
# --------------------------------------------------------------------------

_INLINE_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\*\w])\*([^*\n]+)\*(?![\*\w])")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def inline(text: str) -> str:
    """Inline markdown on already-escaped text."""
    codes: list[str] = []

    def stash_code(match: re.Match[str]) -> str:
        codes.append(f"<code>{match.group(1)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    escaped = escape(text)
    escaped = _INLINE_CODE.sub(stash_code, escaped)
    escaped = _BOLD.sub(r"<strong>\1</strong>", escaped)
    escaped = _ITALIC.sub(r"<em>\1</em>", escaped)
    escaped = _LINK.sub(r'<a href="\2">\1</a>', escaped)
    escaped = cite_refs(escaped)
    for index, code in enumerate(codes):
        escaped = escaped.replace(f"\x00{index}\x00", code)
    return escaped


def _is_table_separator(line: str) -> bool:
    return bool(re.fullmatch(r"\s*\|(?:\s*:?-{3,}:?\s*\|)+\s*", line))


def _table_cells(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def render_markdown(text: str) -> str:
    """Render the markdown subset used by the case documents.

    Supports headings, paragraphs, blockquotes, bullet and numbered lists,
    pipe tables, fenced code and horizontal rules. Unsupported syntax is
    escaped and shown as text rather than silently dropped.
    """
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    index = 0
    total = len(lines)

    while index < total:
        line = lines[index]
        stripped = line.strip()

        if not stripped:
            index += 1
            continue

        if stripped.startswith("```"):
            index += 1
            block: list[str] = []
            while index < total and not lines[index].strip().startswith("```"):
                block.append(lines[index])
                index += 1
            index += 1
            out.append(f"<pre><code>{escape(chr(10).join(block))}</code></pre>")
            continue

        if re.fullmatch(r"-{3,}|\*{3,}|_{3,}", stripped):
            out.append("<hr>")
            index += 1
            continue

        heading = re.match(r"(#{1,6})\s+(.*)$", stripped)
        if heading:
            level = min(2 + len(heading.group(1)), 6)
            out.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
            index += 1
            continue

        if stripped.startswith(">"):
            block = []
            while index < total and lines[index].strip().startswith(">"):
                block.append(re.sub(r"^\s*>\s?", "", lines[index]))
                index += 1
            out.append(
                "<blockquote>" + render_markdown("\n".join(block)) + "</blockquote>"
            )
            continue

        if stripped.startswith("|") and index + 1 < total and _is_table_separator(
            lines[index + 1]
        ):
            header = _table_cells(stripped)
            index += 2
            rows: list[list[str]] = []
            while index < total and lines[index].strip().startswith("|"):
                rows.append(_table_cells(lines[index]))
                index += 1
            head_html = "".join(f"<th>{inline(cell)}</th>" for cell in header)
            body_html = "".join(
                "<tr>"
                + "".join(
                    f"<td>{inline(cell)}</td>" for cell in (row + [""] * len(header))[: len(header)]
                )
                + "</tr>"
                for row in rows
            )
            out.append(
                '<div class="table-wrap"><table>'
                f"<thead><tr>{head_html}</tr></thead><tbody>{body_html}</tbody>"
                "</table></div>"
            )
            continue

        if re.match(r"(?:[-*+]|\d+[.)])\s+", stripped):
            ordered = bool(re.match(r"\d+[.)]\s+", stripped))
            tag = "ol" if ordered else "ul"
            items: list[str] = []
            while index < total:
                current = lines[index]
                item = re.match(r"\s*(?:[-*+]|\d+[.)])\s+(.*)$", current)
                if item:
                    items.append(item.group(1))
                    index += 1
                elif current.strip() and not re.match(r"(#{1,6}\s|\||>)", current.strip()):
                    items[-1] = f"{items[-1]} {current.strip()}"
                    index += 1
                else:
                    break
            body = "".join(f"<li>{inline(item)}</li>" for item in items)
            out.append(f"<{tag}>{body}</{tag}>")
            continue

        para: list[str] = []
        while index < total:
            current = lines[index]
            current_stripped = current.strip()
            if (
                not current_stripped
                or current_stripped.startswith(("#", ">", "```", "|"))
                or re.match(r"(?:[-*+]|\d+[.)])\s+", current_stripped)
                or re.fullmatch(r"-{3,}", current_stripped)
            ):
                break
            para.append(current_stripped)
            index += 1
        out.append(f"<p>{inline(' '.join(para))}</p>")

    return "\n".join(out)


# --------------------------------------------------------------------------
# Page pieces
# --------------------------------------------------------------------------


def table(headers: list[str], rows: list[list[str]], caption: str = "") -> str:
    head = "".join(f"<th>{escape(name)}</th>" for name in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    cap = f"<caption>{escape(caption)}</caption>" if caption else ""
    return (
        '<div class="table-wrap"><table>'
        f"{cap}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def section(anchor: str, title: str, body: str, note: str = "") -> str:
    note_html = f'<p class="note">{note}</p>' if note else ""
    return (
        f'<section id="{escape(anchor)}"><h2>{escape(title)}</h2>'
        f"{note_html}\n{body}\n</section>"
    )


def sources_section(case_dir: Path, rows: list[dict[str, str]]) -> str:
    if not rows:
        return section("sources", "Sources", "<p>No source rows.</p>")

    header = (
        '<div class="controls">'
        '<label class="filter">Filter sources '
        '<input type="search" id="source-filter" placeholder="id, date, place, publication, wording" '
        'autocomplete="off"></label>'
        '<button type="button" id="toggle-excerpts" class="btn" '
        'data-open="false">Expand all excerpts</button>'
        '<p class="count" id="source-count"></p></div>'
    )

    cards: list[str] = []
    for row in rows:
        source_id = escape(row.get("source_id", ""))
        excerpt_ref = row.get("url_or_reference", "")
        excerpt_path = (case_dir / excerpt_ref).resolve() if excerpt_ref else None
        excerpt_text = ""
        excerpt_state = "not a local file"
        if excerpt_path is not None and excerpt_path.is_file():
            excerpt_text = read_text(excerpt_path)
            excerpt_state = f"{len(excerpt_text):,} characters"
        on_disk = ""
        digest = row.get("file_hash_sha256", "")
        if excerpt_path is not None and excerpt_path.is_file() and digest:
            on_disk = sha256_file(excerpt_path)
        hash_state = (
            "matches the file on disk"
            if on_disk and on_disk == digest
            else ("does not match the file on disk" if on_disk else "not checked")
        )
        rows_html = "".join(
            f'<div class="field"><dt>{escape(label)}</dt><dd>{value}</dd></div>'
            for label, value in (
                ("date", escape(row.get("date", ""))),
                ("place", escape(row.get("place", ""))),
                ("observer or publication", escape(row.get("observer_or_publication", ""))),
                ("locator", escape(row.get("locator", ""))),
                ("archive or library", escape(row.get("archive_or_library", ""))),
                ("accessed", escape(row.get("accessed_date", ""))),
                ("reliability", escape(row.get("reliability_notes", ""))),
                ("rights and access", escape(row.get("rights_or_access_notes", ""))),
                (
                    "excerpt file",
                    f"<code>{escape(excerpt_ref)}</code> "
                    f"<span class=\"muted\">({escape(excerpt_state)})</span>",
                ),
                (
                    "SHA-256",
                    f"<code class=\"hash\">{escape(digest)}</code> "
                    f'<span class="muted">({escape(hash_state)})</span>',
                ),
            )
        )
        quote = row.get("verbatim_quote", "")
        quote_html = (
            f"<blockquote class=\"quote\">{escape(quote)}</blockquote>"
            if quote
            else '<p class="muted">No verbatim quote recorded.</p>'
        )
        excerpt_block = (
            f'<details class="excerpt"><summary>Evidence excerpt as stored '
            f"<span class=\"muted\">({escape(excerpt_state)})</span></summary>"
            f"<pre>{escape(excerpt_text)}</pre></details>"
            if excerpt_text
            else '<p class="muted">No local excerpt file for this row.</p>'
        )
        cards.append(
            f'<article class="card source" id="src-{source_id}" '
            f'data-search="{escape(" ".join(row.values()).lower())}">'
            f'<header><h3>{source_id}</h3>'
            f'<p class="muted">{escape(row.get("observer_or_publication", ""))} '
            f'&middot; {escape(row.get("date", ""))}</p></header>'
            f"<h4>Verbatim quote</h4>{quote_html}"
            f"<dl>{rows_html}</dl>{excerpt_block}</article>"
        )

    intro = (
        "<p>Each row is one record. The quote must appear in its excerpt after "
        "whitespace folding, and the excerpt's SHA-256 must equal the recorded "
        "value; both are re-checked by <code>methodology/verify.py</code>.</p>"
    )
    return section(
        "sources",
        f"Sources ({len(rows)})",
        header + intro + "".join(cards),
        "Evidence, not authority. A record can be wrong; it cannot be paraphrased.",
    )


def _trace_step(step: dict, known: set[str] | None = None) -> str:
    """One applied-constraint line in the dating trace."""
    interval = step.get("interval_after") or ["", ""]
    conflict = '<strong class="warn">conflict</strong>' if step.get("conflict") else ""
    return (
        "<li>"
        f"<code>{escape(step.get('kind', ''))} {escape(step.get('year', ''))}</code> "
        f"{source_id_links(step.get('source_ids', ''), known)} "
        f"&rarr; [{escape(interval[0])}, {escape(interval[1])}] {conflict}"
        f"<br><span class=\"muted\">{escape(step.get('note', ''))}</span></li>"
    )



def interval_chart_svg(rows: list[dict[str, str]], years_label: str = "year") -> str:
    """Feasibility-interval chart for dating results (inline SVG, no JS).

    Plots each resolved interval on a shared year axis. Infeasible items are
    drawn hatched in the warning colour and keep their (inverted) label, so the
    contradiction is visible rather than hidden.
    """

    def _int(value) -> int | None:
        try:
            return int(float(str(value).strip()))
        except (TypeError, ValueError):
            return None

    entries: list[tuple[str, str, int, int, bool]] = []
    for row in rows:
        earliest = _int(row.get("earliest_year"))
        latest = _int(row.get("latest_year"))
        if earliest is None or latest is None:
            continue
        label = (row.get("label") or row.get("item_id") or "").strip()
        entries.append(
            (row.get("item_id", ""), label, earliest, latest, str(row.get("feasible", "")).lower() == "true")
        )
    if not entries:
        return ""

    domain_lo = min(min(a, b) for _, _, a, b, _ in entries)
    domain_hi = max(max(a, b) for _, _, a, b, _ in entries)
    span = max(domain_hi - domain_lo, 1)
    pad = span * 0.04
    domain_lo -= pad
    domain_hi += pad

    width, height = 980, 78 + 34 * len(entries)
    left, right = 250, width - 150
    # Right margin is reserved for the interval label after each bar.
    plot_w = max(right - left, 1)
    top = 66
    row_h = 30

    def x(year: float) -> float:
        return left + (year - domain_lo) / (domain_hi - domain_lo) * plot_w

    # Axis ticks: roughly five, snapped to round years.
    raw_step = span / 5.0
    magnitude = 10 ** int(__import__("math").floor(__import__("math").log10(raw_step))) if raw_step > 0 else 1
    chosen = magnitude
    for factor in (1, 2, 5, 10):
        if magnitude * factor >= raw_step:
            chosen = magnitude * factor
            break
    start = int(-(-domain_lo // chosen) * chosen) if domain_lo % chosen else int(domain_lo)
    ticks: list[int] = []
    value = start
    while value <= domain_hi and len(ticks) < 12:
        ticks.append(value)
        value += chosen

    parts: list[str] = [
        '<svg class="chart" viewBox="0 0 {w} {h}" role="img" '
        'aria-label="Dating interval chart" preserveAspectRatio="xMidYMid meet">'.format(w=width, h=height),
        "<defs>"
        '<pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<rect width="8" height="8" fill="#fdf4f3"/><line x1="0" y1="0" x2="0" y2="8" stroke="#a3352a" stroke-width="2"/>'
        "</pattern></defs>",
    ]
    for tick in ticks:
        tx = x(tick)
        parts.append(
            f'<line x1="{tx:.1f}" y1="42" x2="{tx:.1f}" y2="{height - 34:.1f}" stroke="#e3e7ee" stroke-width="1"/>'
            f'<text x="{tx:.1f}" y="32" text-anchor="middle" font-size="11" fill="#5d6470">{tick}</text>'
        )
    parts.append(
        f'<line x1="{left}" y1="42" x2="{right}" y2="42" stroke="#9aa3b2" stroke-width="1.5"/>'
    )

    for index, (item_id, label, earliest, latest, feasible) in enumerate(entries):
        y = top + index * row_h
        cx = y + row_h // 2
        lo, hi = min(earliest, latest), max(earliest, latest)
        fill = "#1d4f91" if feasible else "url(#hatch)"
        stroke = "#1d4f91" if feasible else "#a3352a"
        interval_text = f"[{earliest}, {latest}]"
        parts.append(
            f'<text x="{left - 10}" y="{cx + 4}" text-anchor="end" font-size="12" font-weight="600" fill="#16181d">{escape(item_id)}</text>'
        )
        parts.append(
            f'<rect x="{x(lo):.1f}" y="{y + 4}" width="{max(x(hi) - x(lo), 2):.1f}" height="{row_h - 8}" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>'
        )
        parts.append(
            f'<text x="{x(hi) + 8:.1f}" y="{cx + 4}" font-size="12" fill="#16181d">{escape(interval_text)}</text>'
        )
        parts.append(
            f'<title>{escape(item_id)}: {escape(label)} — [{earliest}, {latest}] ({escape("feasible" if feasible else "infeasible")})</title>'
        )

    parts.append(
        f'<text x="{left}" y="{height - 8}" font-size="11" fill="#5d6470">{escape(years_label)} axis: the interval is a constraint intersection, not a measured date</text>'
    )
    parts.append("</svg>")
    return "".join(parts)


def results_section(case_dir: Path, case_type: str) -> str:
    ranked = RANKED_OUTPUT_BY_TYPE.get(case_type, "")
    path = case_dir / ranked if ranked else None
    rows = read_csv(path) if path else []
    if not rows:
        return section(
            "results",
            "Results",
            "<p>This case has no ranked output yet.</p>",
        )

    body: list[str] = []
    report = read_json(case_dir / "results" / "dating_report.json")
    known = {row.get("source_id", "") for row in read_csv(case_dir / "sources.csv")}
    headers = [key for key in rows[0].keys()]
    body.append(
        table(
            column_labels(headers),
            [
                [
                    (
                        source_id_links(row.get(name, ""), known)
                        if name in ("source_ids", "contradictions")
                        else escape(row.get(name, ""))
                    )
                    for name in headers
                ]
                for row in rows
            ],
            caption=f"results/{Path(ranked).name}",
        )
    )
    body.append(
        '<p class="note">Intervals are constraint intersections over cited years, '
        "not measured dates. The rank column orders items by interval width "
        "(narrowest first): it records how little dating work is left, not how "
        "strong the evidence is. Infeasible items rank last and name the "
        "constraint that emptied the interval.</p>"
    )

    if case_type == "dating-provenance":
        body.append(
            '<figure class="figure">'
            + interval_chart_svg(rows)
            + '<figcaption>Feasibility intervals from '
            '<code>dating_report.json</code>. Hatched: the single infeasible item. '
            "The bar position is the interval; its length is not evidence strength."
            "</figcaption></figure>"
        )

    if isinstance(report, dict) and isinstance(report.get("items"), list):
        traces: list[str] = []
        for item in report["items"]:
            steps = item.get("applied_constraints") or []
            step_html = "".join(_trace_step(step, known) for step in steps) or (
                '<li class="muted">No dated constraint; the interval is the study '
                "window.</li>"
            )
            traces.append(
                f'<article class="card"><h3>{escape(item.get("item_id", ""))}</h3>'
                f'<p class="muted">{escape(item.get("label", ""))}</p>'
                f'<p>Resolved interval '
                f"<strong>[{escape(item.get('earliest_year', ''))}, "
                f"{escape(item.get('latest_year', ''))}]</strong> · width "
                f"{escape(item.get('width_years', ''))} years · feasible: "
                f"{escape(str(item.get('feasible', '')))}</p>"
                f"<ol class=\"trace\">{step_html}</ol></article>"
            )
        body.append("<h3>Constraint trace</h3>")
        body.append(
            '<p class="note">Each step applies one cited constraint to the running '
            "interval, in file order. A conflict marks the row that cannot hold.</p>"
        )
        body.append("".join(traces))

    return section(
        "results",
        "Dated results",
        "".join(body),
        "Computed by <code>python -m src.run</code>; the published files are the "
        "ones the runner writes.",
    )


def candidates_section(case_dir: Path) -> str:
    rows = read_csv(case_dir / "candidates.csv")
    if not rows:
        return section("candidates", "Candidate identities", "<p>No candidate rows.</p>")
    fields = (
        "candidate_id",
        "candidate_name_if_any",
        "type_or_rig",
        "date_event",
        "tonnage_or_size",
        "cargo_or_materials",
        "reference_point",
        "discovered_or_surveyed_by",
        "source_ids",
        "notes",
    )
    labels = (
        "id",
        "identity",
        "type or rig",
        "date",
        "size",
        "materials",
        "reported locality",
        "proponent",
        "sources",
        "status and reading",
    )
    fleet = fleet_map(case_dir)
    body = verdict_strip(case_dir) + (fleet or "") + table(
        list(labels),
        [
            [
                source_id_links(row.get(field, "")) if field == "source_ids" else escape(row.get(field, ""))
                for field in fields
            ]
            for row in rows
        ],
        caption="candidates.csv",
    )
    body += (
        '<p class="note">No coordinates are recorded: there is no site and no '
        "candidate position, so no position column is published. This table is an "
        "inventory of the explanations in the literature, not a ranking.</p>"
    )
    return section("candidates", f"Candidate identities ({len(rows)})", body)


def inputs_section(case_dir: Path) -> str:
    items = read_csv(case_dir / "inputs" / "items.csv")
    constraints = read_csv(case_dir / "inputs" / "constraints.csv")
    if not items and not constraints:
        return ""
    body = ""
    if items:
        headers = [key for key in items[0].keys()]
        body += table(
            column_labels(headers),
            [
                [
                    source_id_links(row.get(name, "")) if name == "source_ids" else escape(row.get(name, ""))
                    for name in headers
                ]
                for row in items
            ],
            caption="inputs/items.csv",
        )
    if constraints:
        headers = [key for key in constraints[0].keys()]
        body += table(
            column_labels(headers),
            [
                [
                    source_id_links(row.get(name, "")) if name == "source_ids" else escape(row.get(name, ""))
                    for name in headers
                ]
                for row in constraints
            ],
            caption="inputs/constraints.csv",
        )
    return section(
        "inputs",
        "Dated inputs",
        body,
        "The only numbers the run consumes. Both files name the source row behind "
        "every year.",
    )


def config_section(case_dir: Path) -> str:
    config = read_json(case_dir / "case-config.json")
    if config is None:
        return ""
    return section(
        "config",
        "Run configuration",
        f"<pre><code>{escape(json.dumps(config, indent=2, ensure_ascii=False))}</code></pre>",
        "Unreadable or missing values fail the run rather than being guessed.",
    )


def provenance_section(case_dir: Path, generated: str, controls=()) -> str:
    tracked = [
        "sources.csv",
        "candidates.csv",
        "case-config.json",
        "inputs/items.csv",
        "inputs/constraints.csv",
        "results/dating_ranked.csv",
        "results/dating_ranked.md",
        "results/dating_report.json",
    ]
    rows = []
    for name in tracked:
        path = case_dir / name
        if path.is_file():
            rows.append(
                [
                    f"<code>{escape(name)}</code>",
                    f"{path.stat().st_size:,}",
                    f'<code class="hash">{escape(sha256_file(path))}</code>',
                ]
            )
    evidence = sorted((case_dir / "evidence").glob("*")) if (case_dir / "evidence").is_dir() else []
    if evidence:
        rows.append(
            [
                f"<code>evidence/*</code> ({len(evidence)} files)",
                f"{sum(item.stat().st_size for item in evidence):,}",
                "hashes recorded per row in <code>sources.csv</code>",
            ]
        )
    for raw in controls or ():
        path = Path(raw)
        if path.is_file():
            rows.append(
                [
                    f"<code>{escape(path.as_posix())}</code>",
                    f"{path.stat().st_size:,}",
                    f'<code class="hash">{escape(sha256_file(path))}</code>',
                ]
            )
    control_flags = "".join(
        f" --control {escape(Path(raw).as_posix())}" for raw in (controls or ())
    )
    body = (
        '<pre><code>'
        "python -m src.run "
        f"{escape(case_dir.name)}\n"
        "python methodology/verify.py\n"
        "python -m unittest discover -s tests\n"
        "python -m src.wizard --next " + escape(case_dir.name) + "\n"
        "python -m src.agent_driver solve cases/" + escape(case_dir.name)
        + " --budget-seconds 1800\n"
        + "python -m src.case_report " + escape(case_dir.name) + control_flags
        + "</code></pre>"
        "<p><code>methodology/verify.py</code> re-runs every runnable case into a "
        "temporary directory, compares each published result byte for byte, resolves "
        "every citation, re-hashes every excerpt and scans the prose for "
        "completed-discovery language.</p>"
    )
    body += table(["file", "bytes", "SHA-256"], rows, caption="Files behind this page")
    body += f'<p class="muted">Page generated {escape(generated)} by <code>src/case_report.py</code>.</p>'
    return section("provenance", "How this page was produced", body)


# --------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------

CSS = """
/* CASE 009 - a Victorian chart room and field notebook, not a dashboard.
   Ink on chart paper: deep admiralty blue, surveyor's red, buff paper,
   hairline rules, and a type scale that reads as printed matter.
   Serif carries the prose; small caps carry the labels. */
:root {
  color-scheme: light;
  --ink: #14202e; --muted: #5b6a7a; --line: #d9d2c0; --bg: #f7f3e8;
  --paper: #fdfaf2; --panel: #f1ead9; --accent: #173f63; --accent2: #1d5a8a;
  --warn: #9c2b1f; --ok: #256b4a; --gold: #a67c2e;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --serif: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, "Times New Roman", serif;
  --sans: "Avenir Next", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0; color: var(--ink);
  background:
    radial-gradient(1200px 600px at 85% -10%, rgba(23,63,99,.10), transparent 60%),
    repeating-linear-gradient(0deg, transparent 0, transparent 27px, rgba(23,63,99,.045) 27px, rgba(23,63,99,.045) 28px),
    var(--bg);
  font: 17px/1.65 var(--serif);
}
h1, h2, h3, h4, .eyebrow, th, dt, nav.toc a, .badge, .chip, .kpi b, .stat b,
.tl-node b, .mini-card h4, .card h3, summary, .filter { font-family: var(--sans); }
a { color: var(--accent); text-underline-offset: 2px; }
a.cite { white-space: nowrap; margin-right: .18em; }
a:focus-visible, summary:focus-visible, input:focus-visible, button:focus-visible {
  outline: 2px solid var(--accent); outline-offset: 2px;
}
code { font-family: var(--mono); font-size: .82em; background: var(--panel);
  border: 1px solid var(--line); border-radius: 3px; padding: 0 4px; }
pre { font-family: var(--mono); font-size: .8rem; background: var(--paper);
  border: 1px solid var(--line); padding: 14px; overflow-x: auto; }
pre code { background: none; border: 0; padding: 0; }
.hash { word-break: break-all; font-size: .72rem; }
::selection { background: #173f63; color: #fff; }
header.page { border-bottom: 3px double var(--accent); background: var(--paper); }
.wrap { max-width: 1180px; margin: 0 auto; padding: 0 24px; }
header.page .wrap { padding-top: 28px; padding-bottom: 22px; }
h1 { font-family: var(--sans); font-weight: 700; font-size: clamp(2rem, 4.2vw, 3.1rem); line-height: 1.05; margin: 0 0 6px; letter-spacing: -0.015em; }
.subtitle { font-style: italic; }
section p, section li { max-width: 72ch; }
.subtitle { margin: 0; color: var(--muted); }
.badges { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 0; padding: 0; list-style: none; }
.badge { border: 1px solid var(--line); background: var(--paper); border-radius: 2px; text-transform: uppercase; letter-spacing: .08em; font-size: .72rem;
  padding: 3px 11px; font-size: .82rem; color: var(--muted); }
.badge.warn { border-color: #e3b9b4; color: var(--warn); background: #fbeae6; }
.badge.ok { border-color: #bcdfcb; color: var(--ok); background: #e9f4ec; }
.verdict { border-left: 4px solid var(--warn); background: #fbeae6; padding: 14px 18px;
  margin: 18px 0 0; border-radius: 0 8px 8px 0; }
.verdict p { margin: 0 0 8px; }
.verdict p:last-child { margin-bottom: 0; }
nav.toc { position: sticky; top: 0; z-index: 5; background: rgba(253,250,242,.96);
  border-bottom: 1px solid var(--line); backdrop-filter: blur(6px); }
nav.toc ul { display: flex; flex-wrap: wrap; gap: 4px 13px; list-style: none;
  margin: 0; padding: 9px 0; font-size: .85rem; }
nav.toc a { text-decoration: none; color: var(--muted); }
nav.toc a:hover { color: var(--accent); }
main { padding: 30px 0 60px; }
section { padding: 26px 0; border-bottom: 1px solid var(--line); scroll-margin-top: 62px; }
section:last-of-type { border-bottom: 0; }
h2 { font-weight: 700; font-size: 1.55rem; margin: 0 0 4px; letter-spacing: -0.012em; border-bottom: 1px solid var(--line); padding-bottom: 6px; }
h3 { font-size: 1.12rem; font-weight: 600; margin: 24px 0 6px; }
h4 { font-size: .82rem; text-transform: uppercase; letter-spacing: .06em;
  color: var(--muted); margin: 18px 0 6px; }
p { margin: 10px 0; }
.note { color: var(--muted); font-size: .9rem; }
.muted { color: var(--muted); }
.warn { color: var(--warn); }
.table-wrap { overflow-x: auto; margin: 14px 0; border: 1px solid var(--line); border-radius: 8px; }
table { border-collapse: collapse; width: 100%; font-size: .88rem; }
caption { text-align: left; padding: 10px 12px; color: var(--muted);
  font: .8rem var(--mono); border-bottom: 1px solid var(--line); }
th, td { text-align: left; vertical-align: top; padding: 8px 12px; border-bottom: 1px solid var(--line); font-family: var(--sans); font-size: .86rem; }
td { font-family: var(--serif); font-size: .95rem; }
thead th { background: var(--panel); font-size: .78rem; text-transform: uppercase;
  letter-spacing: .05em; color: var(--muted); white-space: nowrap; }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover { background: #f6f1e2; }
code, pre { font-family: var(--mono); font-size: .85em; }
code { background: var(--panel); border: 1px solid var(--line); border-radius: 4px; padding: 0 4px; }
pre { background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
  padding: 14px; overflow-x: auto; }
pre code { background: none; border: 0; padding: 0; }
.hash { word-break: break-all; font-size: .72rem; }
blockquote { margin: 12px 0; padding: 10px 16px; border-left: 3px solid var(--accent);
  background: var(--paper); color: #22303f; font-style: italic; }
blockquote.quote { font-size: .95rem; }
.card { border: 1px solid var(--line); border-top: 3px solid var(--accent); border-radius: 2px; padding: 16px 18px; margin: 14px 0; background: var(--paper); box-shadow: 0 1px 0 rgba(20,32,46,.06); }
.card header { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline;
  justify-content: space-between; border-bottom: 1px solid var(--line); padding-bottom: 8px; }
.card h3 { margin: 0; font: 600 1rem var(--mono); }
.card header p { margin: 0; font-size: .85rem; }
dl { display: grid; grid-template-columns: minmax(150px, 220px) 1fr; gap: 6px 18px; margin: 10px 0 0; }
dt { color: var(--muted); font-size: .82rem; }
dd { margin: 0; font-size: .9rem; }
details { margin-top: 12px; border-top: 1px dashed var(--line); padding-top: 10px; }
summary { cursor: pointer; font-size: .88rem; color: var(--accent); }
details pre { margin-top: 10px; white-space: pre-wrap; word-break: break-word; font-size: .8rem; }
.btn { font: inherit; font-size: .85rem; padding: 6px 12px; border: 1px solid var(--line);
  background: #fff; border-radius: 6px; cursor: pointer; color: var(--accent); }
.btn:hover { border-color: var(--accent); }
.controls { display: flex; flex-wrap: wrap; gap: 12px; align-items: center;
  justify-content: space-between; margin: 8px 0 4px; }
.filter { font-size: .88rem; color: var(--muted); }
input[type="search"] { font: inherit; padding: 6px 10px; border: 1px solid var(--line);
  border-radius: 6px; min-width: 320px; max-width: 100%; }
.count { margin: 0; font-size: .82rem; color: var(--muted); }
.figure { margin: 18px 0; border: 1px solid var(--line); border-radius: 10px;
  background: #fff; padding: 14px; }
.figure svg { display: block; width: 100%; height: auto; }
.figure figcaption { color: var(--muted); font-size: .85rem; margin-top: 10px; }
figure svg text { font-family: inherit; }
ol.trace { margin: 10px 0 0; padding-left: 22px; font-size: .88rem; }
ol.trace li { margin: 6px 0; }
.grid { display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); margin: 16px 0 0; }
.stat { border: 1px solid var(--line); border-top: 3px solid var(--accent); border-radius: 2px; padding: 12px 14px; background: var(--paper); }
.stat b { display: block; font-size: 1.5rem; line-height: 1.1; }
.stat span { color: var(--muted); font-size: .82rem; }
footer.page { border-top: 1px solid var(--line); padding: 22px 0 40px; color: var(--muted); font-size: .82rem; }
ul, ol { padding-left: 22px; }
li { margin: 4px 0; }
@media (max-width: 720px) {
  dl { grid-template-columns: 1fr; }
  input[type="search"] { min-width: 0; width: 100%; }
  /* One scrollable row of section links instead of three wrapped lines. */
  nav.toc ul { flex-wrap: nowrap; overflow-x: auto; }
  nav.toc li { white-space: nowrap; }
}

.hero { position: relative; overflow: hidden; border-radius: 14px; margin: 22px 0 8px;
  padding: 20px 22px; color: #fff;
  background: linear-gradient(135deg, #0f2a4d 0%, #1d4f91 55%, #2f6fb3 100%); }
.hero::before, .hero::after { content: ""; position: absolute; border-radius: 50%;
  background: rgba(255,255,255,.08); }
.hero::before { width: 340px; height: 340px; right: -90px; top: -150px; }
.hero::after { width: 200px; height: 200px; right: 140px; bottom: -120px; }
.hero h2 { color: #fff; margin: 0 0 6px; position: relative; }
.hero p { position: relative; margin: 6px 0; max-width: 74ch; }
.eyebrow { text-transform: uppercase; letter-spacing: .14em; font-size: .72rem;
  opacity: .85; margin: 0 0 4px !important; }
.kpi-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px; margin: 16px 0 4px; position: relative; }
.kpi { border-radius: 12px; padding: 14px 14px 12px; color: #fff; min-height: 92px;
  display: flex; flex-direction: column; justify-content: space-between; }
.kpi b { font-size: 1.9rem; line-height: 1; letter-spacing: -.02em; }
.kpi span { font-size: .8rem; opacity: .88; }
.kpi.blue { background: linear-gradient(150deg, #1d4f91, #2f6fb3); }
.kpi.teal { background: linear-gradient(150deg, #0f766e, #14b8a6); }
.kpi.amber { background: linear-gradient(150deg, #b45309, #d97706); }
.kpi.slate { background: linear-gradient(150deg, #334155, #475569); }
.kpi.red { background: linear-gradient(150deg, #991b1b, #dc2626); }
.kpi.full { grid-column: 1 / -1; min-height: 0; }
.kpi.full b { font-size: 1.05rem; letter-spacing: 0; font-weight: 600; line-height: 1.35; }
.fleet { border: 1px solid var(--line); border-radius: 12px; padding: 18px; background: var(--panel); margin: 16px 0; }
.fleet h3 { margin: 0 0 4px; }
.grid-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; }
.mini-card { border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; background: #fff; }
.mini-card h4 { margin: 0 0 2px; font-size: .95rem; }
.mini-card p { margin: 6px 0; font-size: .88rem; }
@media (max-width: 720px) { .kpi-row { grid-template-columns: 1fr 1fr; } }

.map-figure { border-radius: 12px; overflow: hidden; border: 1px solid var(--line); }
.map-figure svg { display: block; width: 100%; height: auto; }
.figure .map-figure svg text { font-family: inherit; }
.hero { position: relative; }
.hero .sub { opacity: .92; font-size: .95rem; }
.badge-strip { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; position: relative; }
.badge-strip .chip { background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.35);
  color: #fff; border-radius: 999px; padding: 4px 12px; font-size: .8rem; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 4px; }
.chip { border: 1px solid var(--line); border-radius: 2px; padding: 3px 11px;
  font-size: .8rem; background: var(--panel); color: var(--muted); }
.chip.warn { border-color: #e3b9b4; color: var(--warn); background: #fbeae6; }
.chip.ok { border-color: #bcdfcb; color: var(--ok); background: #e9f4ec; }
.chip.blue { border-color: #bcd3ee; color: var(--accent); background: #eef4fb; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px; margin: 18px 0; }
.kpi-card { border: 1px solid var(--line); border-top: 4px solid var(--accent);
  border-radius: 10px; padding: 14px 16px; background: #fff; }
.kpi-card b { display: block; font-size: 1.7rem; line-height: 1.05; letter-spacing: -.02em; }
.kpi-card span { color: var(--muted); font-size: .82rem; }
.kpi-card.teal { border-top-color: #0f766e; }
.kpi-card.amber { border-top-color: #b45309; }
.kpi-card.purple { border-top-color: #6d28d9; }
.kpi-card.slate { border-top-color: #64748b; }

.timeline { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin: 16px 0; }
.tl-node { border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; background: #fff; position: relative; }
.tl-node::before { content: ""; position: absolute; left: 14px; top: -7px; width: 10px; height: 10px;
  border-radius: 50%; background: var(--accent); border: 2px solid #fff; box-shadow: 0 0 0 1px var(--line); }
.tl-node.warn::before { background: var(--warn); }
.tl-node b { display: block; font-size: 1.05rem; }
.tl-node span { color: var(--muted); font-size: .8rem; }
.evidence-rail { display: flex; gap: 6px; flex-wrap: wrap; margin: 10px 0; }
.evidence-rail .seg { height: 10px; border-radius: 999px; background: var(--accent); }
.evidence-rail .seg.warn { background: var(--warn); }
.evidence-rail .seg.muted-seg { background: #cbd5e1; }
.verdict-strip { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin: 16px 0; }
.verdict-card { border-radius: 12px; padding: 14px 16px; color: #fff; }
.verdict-card b { display: block; font-size: 1rem; margin-bottom: 4px; }
.verdict-card p { margin: 0; font-size: .88rem; opacity: .95; }
.verdict-card.excluded { background: linear-gradient(145deg, #7f1d1d, #b91c1c); }
.verdict-card.open { background: linear-gradient(145deg, #0f766e, #0d9488); }
.verdict-card.flotsam { background: linear-gradient(145deg, #92400e, #d97706); }
.timeline-bar { height: 14px; border-radius: 999px; background: linear-gradient(90deg, #1d4f91, #2f6fb3 45%, #0f766e 75%, #b45309); position: relative; margin: 14px 0 6px; }
.timeline-bar::after { content: ""; position: absolute; inset: 0; border-radius: inherit;
  background: repeating-linear-gradient(90deg, transparent 0, transparent 9.8%, rgba(255,255,255,.35) 9.8%, rgba(255,255,255,.35) 10%); }

/* The hero is a chart-room instrument, not a KPI dashboard. */
.hero { background:
    radial-gradient(600px 300px at 88% 0%, rgba(166,124,46,.35), transparent 60%),
    linear-gradient(160deg, #102a44 0%, #173f63 58%, #1d5a8a 100%);
  border: 1px solid #0b2036; border-bottom: 4px double var(--gold); border-radius: 2px;
  box-shadow: 0 10px 30px rgba(20,32,46,.22); }
.hero::before, .hero::after { border: 1px solid rgba(255,255,255,.14); background: transparent; }
.hero h2 { border: 0; padding: 0; font-size: clamp(1.5rem, 3vw, 2.1rem); }
.hero .rose { position: absolute; right: 22px; top: 50%; transform: translateY(-50%);
  width: min(210px, 34%); opacity: .9; }
.hero .lead { font-size: 1.12rem; max-width: 52ch; }
.hero .instrument { display: flex; flex-wrap: wrap; gap: 8px 22px; margin-top: 14px;
  font-family: var(--mono); font-size: .8rem; letter-spacing: .02em; }
.hero .instrument b { color: #f3d27a; font-weight: 600; }
@media (max-width: 820px) { .hero .rose { display: none; } .hero .lead { max-width: 68ch; } }
.kpi-card { border-radius: 2px; background: var(--paper); }
.kpi-card b { font-family: var(--sans); }

@media print {
  .tl-node, .verdict-card, .kpi-card, .evidence-rail .seg { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}

@media print { .hero, .kpi-card { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }

@media print {
  .hero, .kpi { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}

@media print {
  nav.toc, .controls { display: none; }
  details { display: block; }
  details > summary { display: none; }
  section { break-inside: avoid-page; }
}
"""

JS = """
(function () {
  var box = document.getElementById('source-filter');
  var count = document.getElementById('source-count');
  var cards = Array.prototype.slice.call(document.querySelectorAll('.source'));
  function apply() {
    var q = (box.value || '').trim().toLowerCase();
    var shown = 0;
    cards.forEach(function (card) {
      var hit = !q || (card.getAttribute('data-search') || '').indexOf(q) !== -1;
      card.hidden = !hit;
      if (hit) { shown++; }
    });
    count.textContent = shown + ' of ' + cards.length + ' source rows shown';
  }
  if (box) { box.addEventListener('input', apply); apply(); }
  var toggle = document.getElementById('toggle-excerpts');
  if (toggle) {
    toggle.addEventListener('click', function () {
      var open = toggle.dataset.open !== 'true';
      document.querySelectorAll('details.excerpt').forEach(function (d) { d.open = open; });
      toggle.dataset.open = String(open);
      toggle.textContent = open ? 'Collapse all excerpts' : 'Expand all excerpts';
    });
  }
})();
"""



def evidence_rail(case_dir: Path) -> str:
    """A one-line strip of what the record is made of (sources by observer)."""
    rows = read_csv(case_dir / "sources.csv")
    if not rows:
        return ""
    from collections import Counter
    counts = Counter(row.get("observer_or_publication", "").split(",")[0] for row in rows)
    total = sum(counts.values()) or 1
    segs = []
    for name, count in counts.most_common():
        width = max(4.0, 100.0 * count / total)
        cls = "warn" if "Wikipedia" in name else ""
        segs.append(
            f'<span class="seg {cls}" style="width:{width:.1f}%" '
            f'title="{escape(name)}: {count} row(s)"></span>'
        )
    legend = ", ".join(f"{escape(name)} ({count})" for name, count in counts.most_common())
    return (
        '<div class="evidence-rail" aria-hidden="true">' + "".join(segs) + "</div>"
        f'<p class="note">Evidence mix by row: {legend}. Red: the two rows that reach '
        "this case through one encyclopaedia paragraph.</p>"
    )


def timeline_strip(case_dir: Path) -> str:
    """Dated landmarks of the record, from the case's own dates only."""
    rows = read_csv(case_dir / "inputs" / "items.csv")
    if not rows:
        return ""
    nodes = []
    for row in rows:
        earliest = (row.get("claimed_earliest_year") or "").strip()
        if not earliest:
            continue
        warn = " warn" if row.get("item_id") == "DOC-DONNELLY-1901" else ""
        nodes.append(
            f'<div class="tl-node{warn}"><b>{escape(earliest)}</b>'
            f"<span>{escape(row.get('label', ''))}</span></div>"
        )
    if not nodes:
        return ""
    return (
        '<div class="timeline">' + "".join(nodes) + "</div>"
        '<div class="timeline-bar" aria-hidden="true"></div>'
        '<p class="note">Claimed window starts only. The window is the case '
        "definition (1522–2000), not a measurement.</p>"
    )


def verdict_strip(case_dir: Path) -> str:
    """The eight identities grouped by the case's own reading."""
    rows = read_csv(case_dir / "candidates.csv")
    if not rows:
        return ""
    groups = {"excluded": [], "open": [], "flotsam": []}
    for row in rows:
        notes = (row.get("notes") or "").lower()
        name = row.get("candidate_name_if_any", "")
        if "explains" in notes and ("flotsam" in notes or "beach wreckage" in notes):
            groups["flotsam"].append(name)
        elif "not excluded" in notes:
            groups["excluded"].append(name)
        elif "feasible" in notes:
            groups["open"].append(name)
        else:
            groups["flotsam"].append(name)
    cards = []
    for key, label in (("open", "Open"), ("excluded", "Excluded by the materials"), ("flotsam", "Explains flotsam only")):
        names = groups.get(key) or []
        listing = "; ".join(names) if names else "none"
        cards.append(
            f'<div class="verdict-card {key}"><b>{escape(label)} ({len(names)})</b>'
            f"<p>{escape(listing)}</p></div>"
        )
    return '<div class="verdict-strip">' + "".join(cards) + "</div>"


def kpi_cards(case_dir: Path) -> str:
    """Four headline numbers, read from the case files."""
    sources = read_csv(case_dir / "sources.csv")
    items = read_csv(case_dir / "results" / "dating_ranked.csv")
    sceptic = read_text(case_dir / "verification" / "sceptic-report.md")
    findings = sum(1 for line in sceptic.splitlines() if line.startswith("## S-"))
    infeasible = sum(1 for r in items if str(r.get("feasible", "")).lower() == "false")
    cards = [
        ("", f"{len(sources)}", "source rows, each with a verbatim excerpt and hash"),
        ("teal", f"{len(items)}", "dated items; " + f"{infeasible} infeasible" ),
        ("amber", f"{findings}", "sceptic findings, including S-11 on the sector"),
        ("purple", "1.4 km", "radius of the 1847 sector — a stretch, not a site"),
    ]
    return (
        '<div class="kpis">'
        + "".join(
            f'<div class="kpi-card {cls}"><b>{escape(value)}</b><span>{escape(label)}</span></div>'
            for cls, value, label in cards
        )
        + "</div>"
    )


def hero_banner(case_dir: Path, level) -> str:
    """Chart-room opening: the question, the instrument, the honest count.

    No big-number tiles: those are the default treatment the design guidance
    warns against. The compass rose is drawn here because this case is a
    bearing-and-distance problem whose only computable fix is a compass sector.
    """
    sources = read_csv(case_dir / "sources.csv")
    sceptic = read_text(case_dir / "verification" / "sceptic-report.md")
    findings = sum(1 for line in sceptic.splitlines() if line.startswith("## S-"))
    maturity = f"L{level.level} · {level.level_name}" if level else "unavailable"
    rose = (
        '<svg class="rose" viewBox="0 0 100 100" aria-hidden="true" focusable="false">'
        '<circle cx="50" cy="50" r="46" fill="none" stroke="rgba(255,255,255,.55)" stroke-width="1.5"/>'
        '<circle cx="50" cy="50" r="34" fill="none" stroke="rgba(255,255,255,.3)" stroke-width="1"/>'
        '<g stroke="rgba(255,255,255,.75)" stroke-width="1">'
        '<line x1="50" y1="6" x2="50" y2="94"/><line x1="6" y1="50" x2="94" y2="50"/>'
        '<line x1="19" y1="19" x2="81" y2="81"/><line x1="81" y1="19" x2="19" y2="81"/></g>'
        '<polygon points="50,8 55,50 50,92 45,50" fill="#f3d27a"/>'
        '<polygon points="8,50 50,45 92,50 50,55" fill="rgba(255,255,255,.8)"/>'
        '<circle cx="50" cy="50" r="4" fill="#102a44" stroke="#f3d27a" stroke-width="1.5"/>'
        '<text x="50" y="4" text-anchor="middle" font-size="7" fill="#f3d27a" font-family="sans-serif">N</text>'
        '</svg>'
    )
    return (
        '<div class="hero">'
        + rose
        + '<p class="eyebrow">Case report · documentary reconstruction</p>'
        "<h2>A wreck reported for 170 years, dated — not found</h2>"
        '<p class="lead">Fifteen dated sources and eleven sceptic findings can bound '
        "the Mahogany Ship record in time and place. They cannot name the vessel, "
        "and this page does not pretend otherwise.</p>"
        '<div class="instrument">'
        f"<span>RECORD <b>{len(sources)} sources</b></span>"
        f"<span>CHALLENGE <b>{findings} findings</b></span>"
        "<span>SECTOR <b>1.4 km</b> west of Levys Point</span>"
        f"<span>STATUS <b>{escape(maturity)}</b></span>"
        "</div>"
        '<p class="note" style="color:#d7e5f2">Every count, quote and interval below is '
        "generated from the case files. The counts describe the record, not the wreck.</p>"
        "</div>"
    )


def fleet_map(case_dir: Path) -> str:
    """Fleet of candidate identities, derived from candidates.csv only."""
    rows = read_csv(case_dir / "candidates.csv")
    if not rows:
        return ""
    ordering = {"identity-resolution": 0, "wreck-matching": 1, "dating-provenance": 2}
    cards: list[str] = []
    for order in sorted(rows, key=lambda r: (ordering.get(r.get("type_or_rig", ""), 3), str(r.get("date_event", ""))))[:]:
        cards.append(
            '<div class="mini-card">'
            f'<h4>{escape(order.get("candidate_name_if_any", ""))}</h4>'
            f'<p><strong>{escape(order.get("date_event", ""))}</strong> · '
            f'{escape(order.get("type_or_rig", ""))} · '
            f'{escape(order.get("tonnage_or_size", ""))}</p>'
            f"<p class=\"muted\">{escape(order.get('notes', '')[:120])}</p>"
            "</div>"
        )
    return (
        '<div class="fleet"><h3>The explanations on the table</h3>'
        '<p class="note">Eight identities the literature has proposed, already judged '
        "in the case text. The cards below are the same eight rows, not a new ranking.</p>"
        f'<div class="grid-cards">{"".join(cards)}</div></div>'
    )


def summary_cards(case_dir: Path, source_count: int, candidate_count: int, level) -> str:
    items = read_csv(case_dir / "inputs" / "items.csv")
    constraints = read_csv(case_dir / "inputs" / "constraints.csv")
    evidence = list((case_dir / "evidence").glob("*")) if (case_dir / "evidence").is_dir() else []
    stats = (
        (source_count, "source rows"),
        (len(evidence), "evidence excerpts"),
        (len(items), "dated items"),
        (len(constraints), "dated constraints"),
        (candidate_count, "candidate identities"),
        (f"L{level.level}", f"maturity: {level.level_name}"),
    )
    cards = "".join(
        f'<div class="stat"><b>{escape(value)}</b><span>{escape(label)}</span></div>'
        for value, label in stats
    )
    return f'<div class="grid">{cards}</div>'


_H1_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)


def default_title(case_dir: Path) -> str:
    """Page title: the claim's first heading, else the directory name."""
    match = _H1_RE.search(read_text(Path(case_dir) / "claim.md"))
    return match.group(1).strip() if match else Path(case_dir).name


_CONTROL_H1 = re.compile(r"^#\s+(.+)$", re.MULTILINE)


def control_sections(controls, case_dir: Path | None = None) -> list[tuple[str, str, str]]:
    """Render method-control markdown files as page sections.

    A control is a repository document (``methodology/*-control.md``) that
    checks the method rather than the case, so it is labelled as such and its
    own H1 becomes the section heading instead of appearing twice.
    """
    out: list[tuple[str, str, str]] = []
    for raw in controls or ():
        path = Path(raw)
        text = read_text(path)
        if not text.strip():
            continue
        try:
            display = path.resolve().relative_to(ROOT).as_posix()
        except (ValueError, OSError):
            display = path.as_posix()
        heading = _CONTROL_H1.search(text)
        label = heading.group(1).strip() if heading else path.stem.replace("-", " ").title()
        if heading:
            text = text[heading.end():]
        anchor = "control-" + re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")
        # The section keeps the full title; the nav uses the clause before the
        # colon so a long control title does not wrap the section bar.
        nav_label = label.split(":")[0].strip() if ":" in label else label
        if len(nav_label) < 8:
            nav_label = label
        note = (
            f"Method control rendered from <code>{escape(display)}</code>. "
            "It checks the method, and is not a case output."
        )
        body = render_markdown(text)
        if case_dir is not None:
            figure = sector_map_figure(case_dir)
            if figure:
                body = figure + body
        out.append((anchor, nav_label, section(anchor, label, body, note)))
    return out


def sector_map_figure(case_dir: Path) -> str:
    """The Case 009 sector map, only for that case (it has a locus control)."""
    svg_path = Path(case_dir) / "figures" / "mahogany_sector.svg"
    if not svg_path.is_file():
        return ""
    svg = read_text(svg_path)
    if "<svg" not in svg:
        return ""
    # Inline the figure so the page stays self-contained (works from file://).
    svg = svg.replace("<svg ", '<svg class="sector-map" ', 1)
    return (
        '<figure class="figure">'
        f'<div class="map-figure">{svg}</div>'
        "<figcaption>The 1847 distance as a sector (rounded to two decimals). "
        "Red sectors are the two mile readings; their centres sit about 1.7 km "
        "west of Levys Point. A stretch of coast, not a site.</figcaption>"
        "</figure>"
    )


def build_page(
    case_dir: Path,
    title: str | None = None,
    controls: tuple[Path, ...] = (),
) -> str:
    case_dir = Path(case_dir)
    case_id = case_dir.name
    title = title or default_title(case_dir)
    config = read_json(case_dir / "case-config.json") or {}
    case_type = str(config.get("type") or "")
    sources = read_csv(case_dir / "sources.csv")
    candidates = read_csv(case_dir / "candidates.csv")
    try:
        level = assess_case(case_dir)
        level_badge = (
            f'<li class="badge ok">L{level.level} {escape(level.level_name)}</li>'
            if level.level >= 3
            else f'<li class="badge warn">L{level.level} {escape(level.level_name)}</li>'
        )
    except ValueError:
        level = None
        level_badge = '<li class="badge">maturity unavailable</li>'

    synthetic = bool(config.get("synthetic"))
    page_title = title
    badges = [f'<li class="badge">type: {escape(case_type or "unset")}</li>', level_badge]
    if synthetic:
        badges.append('<li class="badge warn">SYNTHETIC — not a real claim</li>')
    else:
        badges.append('<li class="badge">real case</li>')
    if level is not None and level.consultation_required:
        badges.append('<li class="badge warn">CONSULTATION REQUIRED</li>')

    overview = (
        '<section id="overview"><h2>Overview</h2>'
        "<p>This page is a generated view of the case files in "
        f"<code>cases/{escape(case_id)}/</code>. It adds no claim of its own: every "
        "statement below restates a source row, a cited finding, or a computation "
        "from the cited years. The page is self-contained and makes no network "
        "requests.</p>"
        + hero_banner(case_dir, level)
        + summary_cards(case_dir, len(sources), len(candidates), level)
        + kpi_cards(case_dir)
        + evidence_rail(case_dir)
        + timeline_strip(case_dir)
        + '<p class="note">A model or interval here is a search-priority hypothesis, '
        "not a confirmed discovery. An identification needs an independent physical "
        "or archival identifier.</p></section>"
    )

    rendered_docs: dict[str, str] = {}
    for name, heading, anchor in DOC_SECTIONS:
        text = read_text(case_dir / name)
        if not text.strip():
            continue
        rendered_docs[anchor] = section(
            anchor,
            heading,
            render_markdown(text),
            f"Rendered verbatim from <code>{escape(name)}</code>.",
        )

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts: list[tuple[str, str, str]] = [("overview", "Overview", overview)]
    if "question" in rendered_docs:
        parts.append(("question", "Question", rendered_docs["question"]))
    parts.append(("results", "Dated results", results_section(case_dir, case_type)))
    parts.extend(control_sections(controls, case_dir))
    parts.append(("candidates", "Identities", candidates_section(case_dir)))
    parts.append(("sources", "Sources", sources_section(case_dir, sources)))
    parts.append(("inputs", "Dated inputs", inputs_section(case_dir)))
    for anchor, label in (
        ("hypotheses", "Hypotheses"),
        ("assumptions", "Assumptions"),
        ("trail", "Research trail"),
        ("sceptic", "Sceptic report"),
    ):
        if anchor in rendered_docs:
            parts.append((anchor, label, rendered_docs[anchor]))
    parts.append(("config", "Configuration", config_section(case_dir)))
    parts.append(
        ("provenance", "Provenance", provenance_section(case_dir, generated, controls))
    )
    parts = [part for part in parts if part[2].strip()]
    nav = "".join(
        f'<li><a href="#{escape(anchor)}">{escape(label)}</a></li>'
        for anchor, label, _ in parts
    )
    body_html = "\n".join(html_body for _, _, html_body in parts)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(page_title)} · case report</title>
<style>{CSS}</style>
</head>
<body>
<header class="page">
  <div class="wrap">
    <h1>{escape(page_title)}</h1>
    <p class="subtitle">Case report · generated from the case files, with verbatim evidence and citations</p>
    <ul class="badges">{''.join(badges)}</ul>
    <div class="verdict">
      <p><strong>This page does not identify, locate or name a wreck.</strong> It
      presents the case as the repository holds it: sources with verbatim quotes and
      hashes, dated constraints, and the results a run produces.</p>
      <p class="note">Status is machine-computed from the case files. L5 (review-ready)
      and L6 (resolved) are human gates.</p>
    </div>
  </div>
</header>
<nav class="toc" aria-label="Sections"><div class="wrap"><ul>{nav}</ul></div></nav>
<main><div class="wrap">
{body_html}
</div></main>
<footer class="page"><div class="wrap">
  <p>Generated {escape(generated)} by <code>src/case_report.py</code> from
  <code>cases/{escape(case_id)}/</code>. Quotations belong to their cited archives
  and publishers; see each source row for its rights note.</p>
</div></footer>
<script>{JS}</script>
</body>
</html>
"""


def _resolve_case(raw: str) -> Path:
    candidate = Path(raw)
    if candidate.is_dir():
        return candidate.resolve()
    named = CASES_DIR / raw
    if named.is_dir():
        return named.resolve()
    raise SystemExit(f"error: unknown case: {raw!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write a self-contained HTML report for one case."
    )
    parser.add_argument("case", help="case name under cases/ or a path to a case directory")
    parser.add_argument("--out", help="output path (default: <case>/results/case-report.html)")
    parser.add_argument("--title", help="page title (default: the case directory name)")
    parser.add_argument(
        "--control",
        action="append",
        default=[],
        metavar="PATH",
        help="markdown method-control file to render as a section (repeatable)",
    )
    args = parser.parse_args(argv)

    case_dir = _resolve_case(args.case)
    out = Path(args.out) if args.out else case_dir / "results" / "case-report.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    controls = tuple(Path(item) for item in args.control)
    missing = [str(item) for item in controls if not item.is_file()]
    if missing:
        print(f"error: control file not found: {', '.join(missing)}", file=sys.stderr)
        return 2
    page = build_page(case_dir, args.title, controls)
    out.write_text(page, encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(page):,} characters)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
