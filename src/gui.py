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


def list_cases() -> list[dict[str, object]]:
    """Return case directories with a flag for whether they can run."""
    cases = []
    for path in sorted(CASES_DIR.iterdir()):
        if path.is_dir() and not path.name.startswith("."):
            cases.append({"name": path.name, "has_runner": (path / "run_case.py").is_file()})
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
    return {
        "case": case.name,
        "ranked": ranked,
        "reconstruction": reconstruction,
        "drift": drift,
        "map": _map_url(case),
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
    if action == "run-case" and not (case / "run_case.py").is_file():
        return "This case has no run_case.py yet. Fill the template before running.", False
    commands = {
        "run-case": [sys.executable, str(case / "run_case.py")],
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
    server_version = "AHM-GUI/1.0"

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
    print(f"AHM harness GUI: {url}  (Ctrl+C to stop)")
    if not options.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AHM Harness</title>
<style>
  :root { --bg:#f6f4ef; --panel:#fff; --ink:#22201b; --muted:#6f6a5f; --line:#ddd7ca;
          --accent:#1f5f8b; --warn:#a33a2c; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink);
         font:14px/1.45 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; }
  header { padding:16px 22px; border-bottom:1px solid var(--line);
           display:flex; align-items:baseline; gap:14px; flex-wrap:wrap; }
  header h1 { font-size:18px; margin:0; letter-spacing:.2px; }
  .badge { font-size:11px; color:var(--warn); border:1px solid var(--warn);
           border-radius:999px; padding:2px 8px; text-transform:uppercase; letter-spacing:.6px; }
  main { display:grid; grid-template-columns:290px minmax(0,1fr); gap:18px;
         padding:18px 22px 28px; max-width:1400px; }
  .panel { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:14px; }
  .panel h2 { font-size:12px; text-transform:uppercase; letter-spacing:.8px;
              color:var(--muted); margin:0 0 10px; }
  label { display:block; font-size:12px; color:var(--muted); margin-bottom:4px; }
  select { width:100%; padding:7px 8px; border:1px solid var(--line);
           border-radius:6px; background:#fff; font:inherit; }
  .actions { display:grid; gap:8px; margin-top:14px; }
  button { padding:8px 10px; border:1px solid var(--line); border-radius:6px;
           background:#faf9f5; cursor:pointer; text-align:left; font:inherit; }
  button:hover { border-color:var(--accent); }
  button:disabled { opacity:.5; cursor:wait; }
  button.primary { background:var(--accent); color:#fff; border-color:var(--accent); }
  #status { margin-top:10px; font-size:12px; color:var(--muted); min-height:18px; }
  .cols { display:grid; gap:18px; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
  th { font-size:11px; text-transform:uppercase; letter-spacing:.6px; color:var(--muted); }
  td.num { font-variant-numeric: tabular-nums; }
  .elim { color:var(--warn); font-weight:600; }
  .breakdown { color:var(--muted); font-size:12px; max-width:560px; }
  #map { width:100%; border:1px solid var(--line); border-radius:6px; background:#fff; display:none; }
  #log { white-space:pre-wrap; font:12px/1.4 ui-monospace, SFMono-Regular, Menlo, monospace;
         background:#1f1e1a; color:#e8e4da; padding:12px; border-radius:8px;
         max-height:320px; overflow:auto; margin:0; }
  .kv { display:grid; grid-template-columns:auto 1fr; gap:4px 12px; font-size:13px; margin:0 0 12px; }
  .kv dt { color:var(--muted); }
  .kv dd { margin:0; }
  .muted { color:var(--muted); }
  @media (max-width:860px) { main { grid-template-columns:1fr; } }
</style>
</head>
<body>
<header>
  <h1>Australian Historical Mysteries Harness</h1>
  <span class="badge">Case 000 is synthetic</span>
</header>
<main>
  <section class="panel">
    <h2>Case</h2>
    <label for="case">Working case</label>
    <select id="case"></select>
    <div class="actions">
      <button id="btn-run" class="primary">Run case</button>
      <button id="btn-validate">Validate sources</button>
      <button id="btn-tests">Run tests</button>
      <button id="btn-verify">Run verifier</button>
    </div>
    <div id="status">Ready.</div>
  </section>

  <section class="cols">
    <div class="panel">
      <h2>Results</h2>
      <dl id="summary" class="kv"></dl>
      <div id="ranked"></div>
    </div>
    <div class="panel">
      <h2>Map</h2>
      <img id="map" alt="Public-safe case map">
      <p class="muted" id="map-note"></p>
    </div>
    <div class="panel">
      <h2>Action log</h2>
      <pre id="log">No action yet.</pre>
    </div>
  </section>
</main>
<script>
const $ = (id) => document.getElementById(id);
let busy = false;

async function api(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || response.statusText);
  return payload;
}

async function loadCases() {
  const { cases } = await api('/api/cases');
  const select = $('case');
  select.innerHTML = '';
  for (const item of cases) {
    const option = document.createElement('option');
    option.value = item.name;
    option.textContent = item.name + (item.has_runner ? '' : ' (no runner)');
    select.appendChild(option);
  }
  const names = cases.map((item) => item.name);
  select.value = names.includes('000-synthetic-test-case') ? '000-synthetic-test-case' : (names[0] || '');
  await refresh();
}

function addRow(list, key, value) {
  const dt = document.createElement('dt'); dt.textContent = key;
  const dd = document.createElement('dd'); dd.textContent = value;
  list.append(dt, dd);
}

async function refresh() {
  const name = $('case').value;
  if (!name) return;
  const data = await api('/api/results?case=' + encodeURIComponent(name));
  const summary = $('summary');
  summary.innerHTML = '';
  addRow(summary, 'Case', data.case);
  if (data.reconstruction.true_bearing_deg != null) {
    addRow(summary, 'True bearing', data.reconstruction.true_bearing_deg + '\\u00b0');
    addRow(summary, 'Public centre', data.reconstruction.public_center_lat + ', ' + data.reconstruction.public_center_lon);
    addRow(summary, 'Uncertainty radius', data.reconstruction.uncertainty_radius_km + ' km');
  }
  if (data.drift && data.drift.max_distance_from_baseline_km != null) {
    addRow(summary, 'Drift sensitivity', data.drift.max_distance_from_baseline_km + ' km over ' + data.drift.runs + ' runs');
  }

  const ranked = $('ranked');
  ranked.innerHTML = '';
  if (!data.ranked.length) {
    ranked.innerHTML = '<p class="muted">No ranked results yet. Run the case.</p>';
  } else {
    const table = document.createElement('table');
    const head = document.createElement('tr');
    for (const label of ['Rank', 'Candidate', 'Total', 'Status', 'Breakdown']) {
      const th = document.createElement('th'); th.textContent = label; head.appendChild(th);
    }
    table.appendChild(head);
    for (const row of data.ranked) {
      const tr = document.createElement('tr');
      const cells = [
        row.rank,
        row.candidate_id,
        Number(row.total).toFixed(2),
        row.eliminated === 'yes' ? 'eliminated' : 'ranked',
        row.breakdown,
      ];
      cells.forEach((value, index) => {
        const td = document.createElement('td');
        td.textContent = value;
        if (index === 2) td.className = 'num';
        if (index === 3 && row.eliminated === 'yes') td.className = 'elim';
        if (index === 4) td.className = 'breakdown';
        tr.appendChild(td);
      });
      table.appendChild(tr);
    }
    ranked.appendChild(table);
  }

  const map = $('map');
  if (data.map) {
    map.src = data.map + '&t=' + Date.now();
    map.style.display = 'block';
    $('map-note').textContent = 'Public-safe figure. Coordinates are rounded.';
  } else {
    map.removeAttribute('src');
    map.style.display = 'none';
    $('map-note').textContent = 'No figure yet for this case.';
  }
}

async function act(action) {
  if (busy) return;
  busy = true;
  document.querySelectorAll('button').forEach((button) => { button.disabled = true; });
  $('status').textContent = 'Running ' + action + '...';
  $('log').textContent = '';
  try {
    const result = await api('/api/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, case: $('case').value }),
    });
    $('log').textContent = result.output;
    $('status').textContent = (result.ok ? 'Done: ' : 'Failed: ') + action;
    await refresh();
  } catch (error) {
    $('log').textContent = String(error);
    $('status').textContent = 'Failed: ' + action;
  } finally {
    busy = false;
    document.querySelectorAll('button').forEach((button) => { button.disabled = false; });
  }
}

$('case').addEventListener('change', refresh);
$('btn-run').addEventListener('click', () => act('run-case'));
$('btn-validate').addEventListener('click', () => act('validate-sources'));
$('btn-tests').addEventListener('click', () => act('tests'));
$('btn-verify').addEventListener('click', () => act('verify'));
loadCases().catch((error) => { $('status').textContent = String(error); });
</script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main())
