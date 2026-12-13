"""Lightweight local web GUI for the harness.

Run::

    python -m src.gui            # http://127.0.0.1:8765
    python -m src.gui --port 9000 --no-browser

Design notes
------------
* Uses only the Python standard library: ``http.server`` and vanilla
  HTML/CSS/JS. No CDN, no build step, no third-party package.
* Binds to 127.0.0.1 by default. Do not expose it to a network.
* Actions are a fixed whitelist. The client cannot run arbitrary commands.
* Case names are validated against real directories under ``cases/``.
* The GUI serves only the index, results summaries and SVG figures. It does
  not serve arbitrary files, private coordinate files or ``sources.csv``.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from src.run import RUNNERS
from src.triage import ETHICS_EXCLUSION_THRESHOLD, TriageResult, rank_cases

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "cases"
DEFAULT_CASE = "000-synthetic-test-case"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765

ACTIONS = {
    "run-case": "Run the selected case",
    "validate-sources": "Validate sources.csv, citations and hashes",
    "tests": "Run the unit test suite",
    "verify": "Run methodology/verify.py",
}

_RUN_LOCK = threading.Lock()


def _load_config(path: Path) -> dict:
    config = path / "case-config.json"
    if not config.is_file():
        return {}
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _is_synthetic(path: Path) -> bool:
    """Read the synthetic flag from a case config, if it has one."""
    return bool(_load_config(path).get("synthetic"))


def _case_type(path: Path) -> str:
    """Read the case type from a case config, or "" if none/unparseable."""
    value = _load_config(path).get("type")
    return value.strip() if isinstance(value, str) else ""


_UNRANKED = {
    "priority": None,
    "excluded": False,
    "level": None,
    "needs_human": False,
}


def _factory_fields(
    case_name: str, synthetic: bool, ranked: dict[str, TriageResult]
) -> dict[str, object]:
    """Read-only factory queue annotations for one case.

    ``needs_human`` is True when the triage queue excludes the case
    (consultation gate or no falsifier), when a real case is already at
    the L4 auto cap (L5 and L6 are human gates), or when the ethics axis
    is at the consultation threshold. Synthetic cases at L4 are finished
    fixtures, not human-needed work, so the level rule skips them.

    A case missing from the ranking (it should not happen: both walk the
    same direct children of ``cases/``) gets ``priority`` and ``level``
    of None instead of a misleading zero, and no flags.
    """
    result = ranked.get(case_name)
    if result is None:
        return dict(_UNRANKED)
    # Excluded wins first: even a synthetic excluded case needs a human
    # decision (that is the point of exclusion); the synthetic exemption
    # only applies to the level rule below.
    needs_human = (
        result.excluded
        or (result.level >= 4 and not synthetic)
        or result.axes.get("ethics_risk", 0.0) >= ETHICS_EXCLUSION_THRESHOLD
    )
    return {
        "priority": round(result.priority, 6),
        "excluded": result.excluded,
        "level": result.level,
        "needs_human": needs_human,
    }


def list_cases() -> list[dict[str, object]]:
    """Return case directories with their type and synthetic flags.

    ``runnable`` is True only when the type names a known runner
    (``src.run.RUNNERS``); an unknown type is not runnable.

    Each item also carries read-only factory fields from one triage pass
    over ``cases/``: ``priority`` (float or None), ``excluded`` (bool),
    ``level`` (int or None) and ``needs_human`` (bool; see
    :func:`_factory_fields`).
    """
    ranked = {result.case_id: result for result in rank_cases(CASES_DIR)}
    cases = []
    for path in sorted(CASES_DIR.iterdir()):
        if path.is_dir() and not path.name.startswith("."):
            case_type = _case_type(path)
            synthetic = _is_synthetic(path)
            cases.append(
                {
                    "name": path.name,
                    "type": case_type,
                    "runnable": case_type in RUNNERS,
                    "synthetic": synthetic,
                    **_factory_fields(path.name, synthetic, ranked),
                }
            )
    return cases


def resolve_case(name: str) -> Path:
    """Resolve a case name to a directory under cases/, or raise ValueError."""
    text = str(name or "").strip()
    if (
        not text
        or text in {".", ".."}
        or text.startswith(".")
        or "/" in text
        or "\\" in text
    ):
        raise ValueError(f"invalid case name: {name!r}")
    path = (CASES_DIR / text).resolve()
    if path.parent != CASES_DIR.resolve() or not path.is_dir():
        raise ValueError(f"unknown case: {name!r}")
    return path


def _map_url(case: Path) -> str | None:
    figures = sorted((case / "figures").glob("*.svg"))
    if not figures:
        return None
    return f"/api/map?case={quote(case.name)}&file={quote(figures[0].name)}"


def load_results(case_name: str) -> dict[str, object]:
    """Read the public results of a case. Never reads private files."""
    case = resolve_case(case_name)
    ranked: list[dict[str, str]] = []
    ranked_path = case / "results" / "ranked.csv"
    if ranked_path.is_file():
        with ranked_path.open(newline="", encoding="utf-8") as handle:
            ranked = list(csv.DictReader(handle))
    reconstruction: dict[str, object] = {}
    reconstruction_path = case / "results" / "reconstruction.json"
    if reconstruction_path.is_file():
        reconstruction = json.loads(reconstruction_path.read_text(encoding="utf-8"))
    drift: dict[str, object] = {}
    drift_path = case / "results" / "drift_sensitivity.csv"
    if drift_path.is_file():
        with drift_path.open(newline="", encoding="utf-8") as handle:
            runs = list(csv.DictReader(handle))
        distances = [
            float(row["distance_from_baseline_km"])
            for row in runs
            if row.get("distance_from_baseline_km")
        ]
        if distances:
            drift = {
                "runs": len(distances),
                "max_distance_from_baseline_km": round(max(distances), 2),
            }
    source_count = 0
    sources_path = case / "sources.csv"
    if sources_path.is_file():
        with sources_path.open(newline="", encoding="utf-8") as handle:
            source_count = sum(1 for _ in csv.DictReader(handle))
    return {
        "case": case.name,
        "ranked": ranked,
        "reconstruction": reconstruction,
        "drift": drift,
        "map": _map_url(case),
        "sources": source_count,
        "synthetic": _is_synthetic(case),
    }


def map_file(case_name: str, file_name: str) -> Path:
    """Resolve a figure name to an SVG under the case's figures directory."""
    case = resolve_case(case_name)
    figures = {path.name: path for path in (case / "figures").glob("*.svg")}
    if file_name not in figures:
        raise ValueError(f"unknown figure: {file_name!r}")
    return figures[file_name]


def _validate_sources(case_name: str) -> tuple[str, bool]:
    from src.source_table import validate_case

    report = validate_case(resolve_case(case_name))
    lines = [report.summary()]
    lines += [f"ERROR {error}" for error in report.errors]
    lines += [f"WARN  {warning}" for warning in report.warnings]
    return "\n".join(lines), report.ok


def run_action(action: str, case_name: str) -> tuple[str, bool]:
    """Run one whitelisted action. Returns (output, ok)."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action: {action!r}")
    case = resolve_case(case_name)
    if action == "validate-sources":
        return _validate_sources(case_name)
    if action == "run-case" and _case_type(case) not in RUNNERS:
        return (
            "This case has no runnable type in case-config.json yet. "
            "Fill the template before running.",
            False,
        )
    commands = {
        "run-case": [sys.executable, "-m", "src.run", case_name],
        "tests": [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        "verify": [sys.executable, str(ROOT / "methodology" / "verify.py")],
    }
    if not _RUN_LOCK.acquire(blocking=False):
        return "Another action is already running. Wait for it to finish.", False
    try:
        completed = subprocess.run(
            commands[action],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=600,
        )
        output = completed.stdout
        if completed.stderr:
            output += ("\n" if output else "") + completed.stderr
        return output.strip() or "(no output)", completed.returncode == 0
    finally:
        _RUN_LOCK.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "MH-GUI/1.0"

    def _send(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: object, status: int = 200) -> None:
        self._send(
            json.dumps(payload).encode("utf-8"),
            "application/json; charset=utf-8",
            status,
        )

    def _html(self) -> None:
        self._send(INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            if parsed.path == "/":
                self._html()
            elif parsed.path == "/api/cases":
                self._json({"cases": list_cases()})
            elif parsed.path == "/api/results":
                self._json(load_results((query.get("case") or [""])[0]))
            elif parsed.path == "/api/map":
                figure = map_file(
                    (query.get("case") or [""])[0],
                    (query.get("file") or [""])[0],
                )
                self._send(figure.read_bytes(), "image/svg+xml")
            else:
                self._json({"error": "not found"}, 404)
        except ValueError as error:
            self._json({"error": str(error)}, 400)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        if urlparse(self.path).path != "/api/run":
            self._json({"error": "not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 100_000:
            self._json({"error": "invalid request size"}, 400)
            return
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json({"error": "invalid JSON"}, 400)
            return
        try:
            output, ok = run_action(
                str(body.get("action", "")), str(body.get("case", ""))
            )
        except ValueError as error:
            self._json({"error": str(error)}, 400)
            return
        self._json({"ok": ok, "output": output})

    def log_message(self, format: str, *args: object) -> None:
        if getattr(self.server, "verbose", False):
            super().log_message(format, *args)


def make_server(port: int = DEFAULT_PORT, verbose: bool = False) -> ThreadingHTTPServer:
    """Create a localhost-only HTTP server. Port 0 picks a free port."""
    server = ThreadingHTTPServer((HOST, port), Handler)
    server.verbose = verbose  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    options = parser.parse_args(argv)
    server = make_server(options.port, options.verbose)
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"Mystery Harness GUI: {url}  (Ctrl+C to stop)")
    if not options.no_browser:
        webbrowser.open(url)
    try:
        # Short poll interval so shutdown() is not delayed up to the
        # 0.5 s socketserver default; wakeups are 20/s, negligible here.
        server.serve_forever(poll_interval=0.05)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


INDEX_HTML = (Path(__file__).with_name("gui_template.html")).read_text(encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
