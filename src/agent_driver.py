"""Pi agent driver: bounded, audited agent stages for the proactive solver.

This module plugs the ``pi`` coding agent (earendil-works/pi) into the
existing proactive solver seam (:func:`src.proactive.proactive_solve`
``solver`` hook, :func:`src.solver_stages.file_stage` contract). It is not a
kernel change: the deterministic pipeline stays authoritative. A pi run is a
bounded subprocess stage, and everything it writes is re-read and
re-verified by the deterministic stages and by the file audit below.

Stage contract
--------------
:func:`run_pi_stage` runs one role:

1. Snapshot ``case_dir`` (relative path to SHA-256; symlinks recorded
   as markers and never followed; ``__pycache__`` is included).
2. Run ``pi`` with :func:`build_pi_argv`.
3. Snapshot again. Added, modified and deleted paths are the audit.

The result is an :class:`AgentRunResult`, never an exception, for a stage
failure (non-zero exit, timeout, changed files). Setup errors raise
:class:`AgentDriverError` (or ``ValueError`` for an unknown role): missing
pi binary, missing role prompt file. The CLI maps those to exit 2.

Model resolution fails fast: ``solve`` probes ``pi --list-models <model>``
(:func:`validate_model_resolves`, 5s bound) before any stage runs and
exits 2 when the configured model does not resolve. A stage that exits
non-zero with an unknown-provider / no-models error for the configured
model is likewise a config error, not a stall to retry. Ambient pi
warnings about *other* model patterns never trigger this by themselves.

Persistent solve loop
---------------------
:func:`make_pi_solver` is planner-led: each solver call first runs the
``planner`` role, which reads the disk state (claim, hypotheses,
research trail, ledger, maturity summary) and writes
``agent/plan.json`` naming the next role stages (or declaring the case
solved, with ``agent/verdict.md``). The controller validates/clamps
the plan, runs those stages in order, then the deterministic stages.
A declaration is only accepted after a fresh ``verifier`` stage passes or warns (minor
findings only) with deterministic validate/quotes green (see
``src.proactive`` ``agent_solved``). All durable state lives in
the case directory and the loop ledger, so any fresh process can
resume a case mid-loop (disk-first; no session or host service is
required at run time — pi is a local subprocess). The ``solve`` CLI
subcommand runs the whole loop:

    python -m src.agent_driver solve cases/<case> --budget-seconds 1800

Allowed writes
--------------
An agent may change only case inputs and its own output::

    agent/  evidence/  inputs/  raw/  verification/
    sources.csv  hypotheses.md  claim.md  assumptions-log.md
    research-trail.md  candidates.csv

``raw/`` is leads material only (raw downloads, scratch HTML, search
output; gitignored). A ``raw/`` file never backs a ``sources.csv`` row:
only a verbatim excerpt under ``evidence/``, hashed in the row, does
(``src.quote_verifier.verify_case_quotes`` enforces this).
Everything else (``results/``, ``case-config.json``, markdown not listed,
any deletion anywhere) is a violation. Violations are recorded, not
prevented. The owner chose full bash tools for research (the vendored
RustScrapling/Trove/run CLIs must be runnable by the agent): the file
audit is therefore the backstop for case-dir writes, and writes
outside the case directory are invisible to it. Keep agent runs on a
machine whose account you trust with that access.

Auth and cost
-------------
The driver passes no API key. pi uses its own configuration and
environment for provider auth. Each stage is a full LLM call with the role
prompt and ``thinking`` level; token cost is not accounted here, so measure
a real pilot before queue-scale use.

Trust boundary
--------------
Case text placed in the task (claim excerpt, source ids) is untrusted
data, and a prompt cannot enforce anything. The controls are the tool
allowlist, the file audit and the deterministic stages that re-check the
result, not the task wording. The audit sees files only: an empty
directory, or a write through a pre-existing symlink, is not detected.
Inspect the case diff after a run.

Stdlib only. Tests inject a fake runner and never invoke pi.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ROLE_PROMPTS = {
    "archivist": "prompts/01-archivist.md",
    "mapper": "prompts/02-mapper.md",
    "physicist": "prompts/03-physicist.md",
    "sceptic": "prompts/04-sceptic.md",
    "verifier": "prompts/05-verifier.md",
    "planner": "prompts/07-planner.md",
}

DEFAULT_MODEL = "subq/subq-savant-1.4"
DEFAULT_THINKING = "max"
DEFAULT_TOOLS = ("read", "write", "edit", "bash")
DEFAULT_TIMEOUT_SECONDS = 600.0
MODEL_PROBE_TIMEOUT_SECONDS = 5.0
# Successful real probes, per (pi_binary, model), for this process only.
_MODEL_PROBE_CACHE: set[tuple[str, str]] = set()

# Files and directory prefixes an agent stage may change. Anything else,
# and any deletion, is a violation. ``raw/`` is leads-only (see the module
# docstring): writable here, but it can never back a sources.csv row.
ALLOWED_FILES = frozenset(
    {
        "sources.csv",
        "hypotheses.md",
        "claim.md",
        "assumptions-log.md",
        "research-trail.md",
        "candidates.csv",
    }
)
ALLOWED_PREFIXES = ("agent/", "evidence/", "inputs/", "raw/")

# Exact verification outputs per role: a sceptic report only counts
# when the sceptic wrote it, likewise the verifier report — otherwise
# any role could fabricate the L4 sceptic artifact.
ROLE_FILES = {
    "sceptic": frozenset({"verification/sceptic-report.md"}),
    "verifier": frozenset({"verification/verifier-report.md"}),
}

MAX_TAIL = 4000
MAX_CLAIM_CHARS = 2000
MAX_SOURCE_IDS = 200
MAX_DETAIL = 600

DEFAULT_TASK_TEMPLATE = """\
You are the {role} agent working on one case.

Work only inside the case directory: {case_dir}
Do not create, edit or delete anything outside it. Do not edit results/ or
the case state files.

Rules:
- Research actively with bash. Run harness CLIs from the repository
  root ({repo_root}), for example:
  * inventory what exists: ls, cat of case files (you are already in
    the case directory; repo root is {repo_root})
  * vendored research lane: python3 -m src.connectors.rustscrapling doctor
  * open one public page into an evidence excerpt:
    python3 -m src.connectors.rustscrapling page <url> --out {case_dir}/evidence/<file>.txt
  * web research leads (not evidence by themselves):
    python3 -m src.connectors.rustscrapling research "<query>" --out {case_dir}/raw/research-leads.md
  * stdlib lane: python3 -m src.connectors.web_fetch <url> --backend stdlib --out {case_dir}/evidence/<file>.txt
  Paths in --out are relative to your cwd (the repo root after cd),
  so always pass absolute {case_dir}/evidence/... or
  {case_dir}/raw/... paths like these.
  Do NOT run `python3 -m src.run` yourself: the controller runs it
  (it writes results/, which the stage audit forbids for agents).
  Keep writes inside this case directory (plus the repo cache/).
- Do not invent a source, page, date or quotation. Research leads and
  search snippets are not evidence: open the record itself first.
- Two tiers: raw/ is leads only (raw downloads, scratch HTML, search
  output; gitignored). Put downloads and working files under raw/.
  A raw/ file never backs a sources.csv row. Only a verbatim excerpt
  under evidence/, hashed in the row, backs a row: point
  url_or_reference at evidence/<file>.txt, never at raw/.
- Every quotation must be a verbatim excerpt from a source row or an
  evidence file in this case, with its locator. A new sources.csv row
  needs its excerpt file under evidence/ hashed (the quote check will
  verify it); use --out evidence/<file>.txt when retrieving.
- Public pages only. Never use credentials, never bypass a login or
  paywall, and never publish precise coordinates (follow your role
  prompt's hard rules).
- If you judge the case solved, also write agent/verdict.md: leading
  hypothesis, [S:<source_id>] citations, confidence, and what remains
  uncertain. Scores and search results alone are never "solved".
- Write your stage results to agent/stage-results.json:
  {{"agent": "{role}", "summary": "<one line>",
   "stages": {{"<stage name>": {{"result": "pass|warn|fail|skipped",
                              "detail": "<short reason>"}}}}}}
- Keep agent/stage-results.json small: the harness caps it at 1 MB and
  validates its shape.

Claim excerpt (first {claim_limit} characters of claim.md):
{claim_excerpt}

Known source row ids:
{source_ids}

State summary:
{state_summary}
"""


class AgentDriverError(Exception):
    """A setup error: bad role prompt, missing binary, unreadable case.

    Stage failures (non-zero exit, timeout, write violations) are returned
    in :class:`AgentRunResult` instead.
    """


@dataclass(frozen=True)
class AgentRunResult:
    """Outcome of one pi stage, including its file audit."""

    role: str
    returncode: int | None
    timed_out: bool
    duration_seconds: float
    changed_files: tuple[str, ...]
    violations: tuple[str, ...]
    stdout_tail: str
    stderr_tail: str


def _prompt_path(role: str) -> Path:
    if role not in ROLE_PROMPTS:
        raise ValueError(
            f"unknown role: {role!r} (choose from {', '.join(sorted(ROLE_PROMPTS))})"
        )
    return ROOT / ROLE_PROMPTS[role]


def _prompt_text(role: str) -> str:
    path = _prompt_path(role)
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise AgentDriverError(
            f"cannot read role prompt {ROLE_PROMPTS[role]}: {error}"
        ) from error


def build_pi_argv(
    case_dir: str | Path,
    role: str,
    task: str,
    *,
    model: str = DEFAULT_MODEL,
    thinking: str = DEFAULT_THINKING,
    tools: tuple[str, ...] = DEFAULT_TOOLS,
    pi_binary: str = "pi",
) -> list[str]:
    """Build the pi command line for one role stage.

    Shape::

        pi -p --no-session [--provider P] --model MODEL:THINKING
           --tools read,write,edit --append-system-prompt <role prompt>
           -- <task>

    ``--provider`` is added only when ``model`` names a provider with a
    ``/`` (``subq/subq-savant-1.4`` -> ``subq``); pi also accepts the
    provider prefix inside ``--model``, so both forms resolve. The role
    prompt is passed as literal TEXT, not as a path: pi reads a value as a
    file only when that path exists, and the repo prompt path is not
    relative to the case directory pi runs in. ``--no-session`` keeps the
    run ephemeral. No API key is ever passed; pi uses its own auth.

    ``case_dir`` is part of the stage API for callers; the case path
    reaches the agent through the task text, not argv.
    """
    prompt = _prompt_text(role)
    # Hermetic stage: no MCP servers (their tools would act outside the
    # case-dir audit), no context-file/extension/skill/prompt-template
    # loading from the (untrusted) case directory.
    argv = [
        pi_binary,
        "-p",
        "--no-session",
        "--no-mcp",
        "--no-context-files",
        "--no-extensions",
        "--no-skills",
        "--no-prompt-templates",
    ]
    if "/" in model:
        provider = model.split("/", 1)[0]
        argv.extend(["--provider", provider])
    argv.extend(
        [
            "--model",
            f"{model}:{thinking}",
            "--tools",
            ",".join(tools),
            "--append-system-prompt",
            prompt,
            "--",
            task,
        ]
    )
    return argv


def _snapshot(case_dir: Path) -> dict[str, str]:
    """Map relative posix path to a content marker for everything under the case.

    Regular files map to their SHA-256; symlinks (files or dirs) map to
    ``symlink-><target>`` and are never followed, so creating one is at
    least a recorded change. Unreadable files map to a marker carrying
    mtime/size so later changes are still detected. ``__pycache__`` is
    NOT pruned: a write anywhere in the case must be visible.
    """
    snapshot: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(case_dir, followlinks=False):
        dirnames[:] = sorted(dirnames)
        for name in list(dirnames):
            path = Path(dirpath) / name
            if path.is_symlink():
                rel = path.relative_to(case_dir).as_posix()
                snapshot[rel] = f"symlink->{os.readlink(path)}"
                dirnames.remove(name)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(case_dir).as_posix()
            if path.is_symlink():
                snapshot[rel] = f"symlink->{os.readlink(path)}"
                continue
            try:
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)
                snapshot[rel] = digest.hexdigest()
            except OSError:
                try:
                    stat = path.stat()
                    marker = f"<unreadable:{stat.st_mtime_ns}:{stat.st_size}>"
                except OSError:
                    marker = "<unreadable>"
                snapshot[rel] = marker
    return snapshot


def _is_allowed(rel: str, role: str | None = None) -> bool:
    return (
        rel in ALLOWED_FILES
        or any(rel.startswith(prefix) for prefix in ALLOWED_PREFIXES)
        or rel in ROLE_FILES.get(role or "", frozenset())
    )


def _audit(
    before: dict[str, str], after: dict[str, str], role: str | None = None
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    added = sorted(set(after) - set(before))
    deleted = sorted(set(before) - set(after))
    modified = sorted(
        rel for rel in set(before) & set(after) if before[rel] != after[rel]
    )
    changed = tuple(sorted([*added, *deleted, *modified]))
    violations = []
    for rel in changed:
        if rel in deleted:
            violations.append(f"deleted: {rel}")
        elif not _is_allowed(rel, role):
            violations.append(f"outside allowed paths: {rel}")
    return changed, tuple(violations)


def _as_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _tail(value: object, limit: int = MAX_TAIL) -> str:
    text = _as_text(value)
    return text[-limit:]


_UNKNOWN_PROVIDER_RE = re.compile(r'Unknown provider\s+"?([^"\s]+)"?')
_NO_MODELS_RE = re.compile(
    r'No models?\s+(?:match(?:es)?|matching)(?:\s+pattern)?\s+"([^"]+)"'
)


def _model_config_error_line(text: str, model: str) -> str | None:
    """Return the pi line proving the configured model cannot resolve.

    ``Unknown provider "X"`` is a hard resolution error, so any such
    line counts. A no-models line counts only when its quoted pattern
    is exactly ``model``: ambient warnings about other patterns (for
    example a cycling-list pattern this environment lacks) are noise.
    """
    for raw_line in _as_text(text).splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _UNKNOWN_PROVIDER_RE.search(line):
            return line
        match = _NO_MODELS_RE.search(line)
        if match and match.group(1) == model:
            return line
    return None


def _nonempty_lines(text: str) -> list[str]:
    return [line.strip() for line in _as_text(text).splitlines() if line.strip()]


def _detail_line(*texts: str) -> str:
    for text in texts:
        lines = _nonempty_lines(text)
        if lines:
            return lines[-1][:300]
    return ""


def validate_model_resolves(
    model: str,
    *,
    pi_binary: str = "pi",
    runner=None,
    timeout_seconds: float = MODEL_PROBE_TIMEOUT_SECONDS,
    cwd: str | Path | None = None,
) -> None:
    """Raise :class:`AgentDriverError` unless ``pi --list-models`` lists ``model``.

    Local and bounded: one probe subprocess (or an injected ``runner``
    with the same ``(argv, cwd, timeout)`` signature as
    :func:`run_pi_stage`) with ``timeout_seconds`` (default 5s). Real
    ``pi --list-models <pattern>`` exits 0 even when nothing matches,
    printing ``No models matching "<pattern>"`` on stdout, so success
    requires a listed row and no config-error line for this model.
    Ambient stderr warnings about other patterns do not fail the probe
    when rows are listed. The failure message names the model pattern
    and the relevant pi line. Successful real probes are cached per
    ``(pi_binary, model)`` for this process; injected-runner results
    are never cached. Tests inject a fake runner and never invoke pi.
    """
    if not model or not str(model).strip():
        raise AgentDriverError("pi model pattern is empty")
    model = str(model)
    if timeout_seconds <= 0:
        raise ValueError(f"timeout_seconds must be > 0 (got {timeout_seconds})")
    cache_key = (str(pi_binary), model)
    if runner is None and cache_key in _MODEL_PROBE_CACHE:
        return
    argv = [str(pi_binary), "--list-models", model]
    probe_cwd = Path(cwd) if cwd is not None else Path(".")
    try:
        if runner is None:
            completed = subprocess.run(
                argv,
                cwd=str(probe_cwd),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        else:
            completed = runner(argv, probe_cwd, timeout_seconds)
    except subprocess.TimeoutExpired as error:
        detail = (
            _model_config_error_line(
                f"{_as_text(error.stdout)}\n{_as_text(error.stderr)}", model
            )
            or _detail_line(_as_text(error.stderr), _as_text(error.stdout))
            or "timed out"
        )
        raise AgentDriverError(
            f"pi model {model!r} does not resolve: probe timed out after "
            f"{timeout_seconds:g}s: {detail}"
        ) from error
    except OSError as error:
        raise AgentDriverError(
            f"pi model {model!r} does not resolve: cannot run "
            f"{pi_binary!r} --list-models: {error}"
        ) from error
    stdout = _as_text(getattr(completed, "stdout", ""))
    stderr = _as_text(getattr(completed, "stderr", ""))
    returncode = getattr(completed, "returncode", None)
    config_line = _model_config_error_line(f"{stdout}\n{stderr}", model)
    if returncode != 0:
        detail = config_line or _detail_line(stderr, stdout) or f"exit {returncode}"
        raise AgentDriverError(
            f"pi model {model!r} does not resolve "
            f"(pi --list-models exit {returncode}): {detail}"
        )
    if config_line is not None:
        raise AgentDriverError(
            f"pi model {model!r} does not resolve (pi --list-models): {config_line}"
        )
    lines = _nonempty_lines(stdout)
    listed = bool(lines) and not (
        len(lines) == 1 and lines[0].lower().startswith("provider")
    )
    if not listed:
        detail = _detail_line(stdout, stderr) or "pi --list-models listed no models"
        raise AgentDriverError(
            f"pi model {model!r} does not resolve (pi --list-models): {detail}"
        )
    if runner is None:
        _MODEL_PROBE_CACHE.add(cache_key)


def run_pi_stage(
    case_dir: str | Path,
    role: str,
    task: str,
    *,
    model: str = DEFAULT_MODEL,
    thinking: str = DEFAULT_THINKING,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    runner=None,
    pi_binary: str = "pi",
) -> AgentRunResult:
    """Run one pi role stage and audit its writes.

    ``runner`` is an injectable ``runner(argv, cwd, timeout)`` returning a
    ``CompletedProcess``-like object (``returncode``, ``stdout``,
    ``stderr``). It defaults to :func:`subprocess.run` with captured text
    output. Tests pass a fake runner; they never invoke pi.

    A timeout from the runner becomes ``returncode=None, timed_out=True``
    and the audit still runs on whatever was written before the kill. A
    non-zero exit is a result, not an exception. Setup errors raise
    :class:`AgentDriverError`: an unknown role raises ``ValueError``, a
    missing prompt file or (with the default runner) a missing pi binary
    raises :class:`AgentDriverError` before any snapshot.
    """
    case_path = Path(case_dir)
    if timeout_seconds <= 0:
        raise ValueError(f"timeout_seconds must be > 0 (got {timeout_seconds})")
    _prompt_path(role)  # unknown role -> ValueError before any work
    if runner is None and shutil.which(pi_binary) is None:
        raise AgentDriverError(f"pi binary not found: {pi_binary}")

    argv = build_pi_argv(
        case_path,
        role,
        task,
        model=model,
        thinking=thinking,
        pi_binary=pi_binary,
    )
    before = _snapshot(case_path)
    started = time.monotonic()
    timed_out = False
    completed = None
    stdout = ""
    stderr = ""
    try:
        if runner is None:
            completed = subprocess.run(
                argv,
                cwd=str(case_path),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        else:
            completed = runner(argv, case_path, timeout_seconds)
    except subprocess.TimeoutExpired as error:
        timed_out = True
        stdout = _as_text(error.stdout)
        stderr = _as_text(error.stderr)
    except OSError as error:
        raise AgentDriverError(f"cannot run pi: {error}") from error
    duration = time.monotonic() - started

    if completed is not None:
        stdout = _as_text(getattr(completed, "stdout", ""))
        stderr = _as_text(getattr(completed, "stderr", ""))
        returncode = getattr(completed, "returncode", None)
    else:
        returncode = None

    after = _snapshot(case_path)
    changed, violations = _audit(before, after, role)
    return AgentRunResult(
        role=role,
        returncode=returncode,
        timed_out=timed_out,
        duration_seconds=duration,
        changed_files=changed,
        violations=violations,
        stdout_tail=_tail(stdout),
        stderr_tail=_tail(stderr),
    )


def _claim_excerpt(case_dir: Path) -> str:
    path = case_dir / "claim.md"
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.read(MAX_CLAIM_CHARS)
    except FileNotFoundError:
        return "(no claim.md)"
    except OSError as error:
        return f"(claim.md unreadable: {error})"


def _source_ids(case_dir: Path) -> str:
    path = case_dir / "sources.csv"
    if not path.is_file():
        return "(no sources.csv)"
    ids: list[str] = []
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                source_id = (row.get("source_id") or "").strip()
                if source_id:
                    ids.append(source_id)
    except (OSError, csv.Error, UnicodeDecodeError) as error:
        return f"(sources.csv unreadable: {error})"
    if not ids:
        return "(no source rows)"
    shown = ids[:MAX_SOURCE_IDS]
    suffix = (
        ""
        if len(ids) <= MAX_SOURCE_IDS
        else f" ... (+{len(ids) - MAX_SOURCE_IDS} more)"
    )
    return ", ".join(shown) + suffix


def _state_summary(case_dir: Path) -> str:
    """Bounded deterministic progress summary for the planner stage."""
    try:
        from src.maturity import assess_case

        assessment = assess_case(case_dir)
    except Exception as error:  # noqa: BLE001 - summary is advisory text
        return f"(maturity assessment unavailable: {type(error).__name__})"
    unmet = "; ".join(assessment.unmet[:6]) or "none"
    source_count: object
    sources_path = case_dir / "sources.csv"
    if not sources_path.is_file():
        source_count = 0
    else:
        try:
            from src.source_table import ValidationReport, load_sources

            source_count = len(load_sources(sources_path, ValidationReport()))
        except Exception:  # noqa: BLE001 - advisory summary only
            source_count = "unknown"
    return (
        f"Maturity L{assessment.level} ({assessment.level_name}); "
        f"unmet: {unmet}; sources listed: {source_count}; "
        "consultation_required: "
        f"{assessment.consultation_required}. "
        "Continue until the gates pass, you declare the case solved "
        "with agent/verdict.md, the loop stalls, or budget ends."
    )[:1200]


PLAN_PATH = "agent/plan.json"
MAX_PLAN_ACTIONS = 3


MAX_PLAN_BYTES = 1_000_000


def _read_plan(case_dir: Path) -> dict | None:
    """Read/clamp agent/plan.json, or ``None`` when absent/invalid.

    ``None`` (no usable plan — caller falls back to the default role)
    is distinct from a valid plan whose ``actions`` is empty (planner
    deliberately wants nothing run this iteration, e.g. a heritage
    consultation gate).
    """
    path = case_dir / PLAN_PATH
    try:
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            data = handle.read(MAX_PLAN_BYTES + 1)
        if len(data) > MAX_PLAN_BYTES:
            return None
        raw = json.loads(data.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(raw, dict):
        return None
    actions: list[str] = []
    requested = raw.get("next_actions")
    if isinstance(requested, list):
        for item in requested:
            if (
                isinstance(item, str)
                and item in ROLE_PROMPTS
                and item != "planner"
                and item not in actions
            ):
                actions.append(item)
            if len(actions) >= MAX_PLAN_ACTIONS:
                break
    rationale = raw.get("rationale")
    return {
        "actions": actions,
        "declared_solved": raw.get("declared_solved") is True,
        "rationale": " ".join(str(rationale).split())[:300]
        if isinstance(rationale, str)
        else "",
    }


def build_task(
    case_dir: str | Path,
    role: str,
    task_template: str | None = None,
    *,
    state_summary: str | None = None,
) -> str:
    """Fill the task template with bounded case context.

    Available placeholders: ``{role}``, ``{case_dir}``, ``{claim_excerpt}``,
    ``{source_ids}``, ``{claim_limit}``, ``{repo_root}`` and
    ``{state_summary}``. The claim excerpt is capped at 2000 characters
    and the source id list at 200 ids.
    """
    case_path = Path(case_dir).resolve()
    template = task_template if task_template is not None else DEFAULT_TASK_TEMPLATE
    try:
        return template.format(
            role=role,
            case_dir=case_path,
            claim_excerpt=_claim_excerpt(case_path),
            source_ids=_source_ids(case_path),
            claim_limit=MAX_CLAIM_CHARS,
            repo_root=ROOT,
            state_summary=state_summary
            if state_summary is not None
            else "(read the case files; no separate summary supplied)",
        )
    except (KeyError, IndexError, ValueError) as error:
        raise ValueError(
            f"task_template has an unknown placeholder: {error}"
        ) from error


def make_pi_solver(
    role: str = "archivist",
    task_template: str | None = None,
    *,
    model: str = DEFAULT_MODEL,
    thinking: str = DEFAULT_THINKING,
    timeout_cap_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    runner=None,
    pi_binary: str = "pi",
    probe_runner=None,
    probe_timeout_seconds: float = MODEL_PROBE_TIMEOUT_SECONDS,
):
    """Return a planner-led solver for ``proactive_solve``.

    One solver call (one loop iteration) runs:

    1. the ``planner`` pi stage with a deterministic state summary
       (maturity level + unmet criteria); it writes
       ``agent/plan.json``;
    2. the planned role stages in order (clamped to known non-planner
       roles, at most ``MAX_PLAN_ACTIONS``; an absent/invalid plan or a
       failed planner stage falls back to ``[role]``). A plan with
       ``declared_solved: true`` instead runs the ``verifier`` stage;
    3. the deterministic stages via
       :func:`src.proactive._deterministic_solver`, then re-reads the
       file seam with :func:`src.solver_stages.file_stage` so
       ``stages["agent"]`` reflects the last pi stage.

    ``details["declared_solved"]`` is ``"true"`` only when the planner
    declared the case solved, every pi run succeeded without audit
    violations, the verifier freshly wrote ``agent/stage-results.json``,
    and its token is ``pass``/``warn`` with deterministic gates green — the
    proactive loop's ``agent_solved`` stop. ``details["planner"]``
    records the clamped actions and rationale (bounded).

    ``agent`` is ``error`` when any pi run timed out, exited non-zero,
    or changed a path outside the allowed set, whatever the file says.
    Otherwise it is the file stage's own token.

    ``task_template`` applies to stages of the primary ``role`` only;
    ``runner`` is forwarded to :func:`run_pi_stage` (tests inject a
    fake; production leaves it ``None``).

    Before the planner stage, the configured model is probed with
    :func:`validate_model_resolves` and a failure raises
    :class:`AgentDriverError` with zero stages run. Production
    (``runner is None``) always probes for real (cached per process);
    an injected stage ``runner`` skips the probe unless
    ``probe_runner`` is given, so tests never invoke pi. A stage that
    exits non-zero with an unknown-provider / no-models error for the
    configured model likewise raises :class:`AgentDriverError`
    immediately instead of being retried as a stall.
    """

    def solver(case_dir, timeout=None):
        # Lazy imports: src.proactive imports src.solver_stages, and the
        # driver must stay importable from either side without a cycle.
        from src.proactive import _deterministic_solver
        from src.solver_stages import file_stage

        case_path = Path(case_dir)
        if probe_runner is not None:
            validate_model_resolves(
                model,
                pi_binary=pi_binary,
                runner=probe_runner,
                timeout_seconds=probe_timeout_seconds,
                cwd=case_path,
            )
        elif runner is None:
            validate_model_resolves(
                model,
                pi_binary=pi_binary,
                timeout_seconds=probe_timeout_seconds,
                cwd=case_path,
            )
        runs: list[AgentRunResult] = []
        stage_tokens: dict[str, tuple[str, str]] = {}
        spent = 0.0

        def run_role(stage_role, template=None, summary=None):
            nonlocal spent
            if timeout is None:
                stage_timeout = timeout_cap_seconds
            else:
                stage_timeout = min(timeout_cap_seconds, max(timeout - spent, 0.1))
            task = build_task(case_path, stage_role, template, state_summary=summary)
            # Freshness: the file seam must only ever read this stage's
            # own stage-results, never an earlier stage's leftovers.
            _fresh_file("agent/stage-results.json")
            result = run_pi_stage(
                case_path,
                stage_role,
                task,
                model=model,
                thinking=thinking,
                timeout_seconds=stage_timeout,
                runner=runner,
                pi_binary=pi_binary,
            )
            if result.returncode != 0 or result.timed_out:
                config_line = _model_config_error_line(
                    f"{result.stdout_tail}\n{result.stderr_tail}", model
                )
                if config_line is not None:
                    raise AgentDriverError(
                        f"pi model {model!r} does not resolve "
                        f"(pi {stage_role} config error): {config_line}"
                    )
            spent += result.duration_seconds
            runs.append(result)
            # Record this stage's own token now: the next stage unlinks
            # stage-results.json, so without this only the last
            # stage's outcome would survive into the ledger.
            token, token_detail = file_stage(case_path)
            stage_tokens[stage_role] = (token, token_detail)
            return result

        def _ok(result) -> bool:
            return (
                not result.timed_out
                and result.returncode == 0
                and not result.violations
            )

        def _fresh_file(rel: str) -> None:
            # Remove a stale agent-written file so only a fresh write
            # by the stage about to run can be read back (disk-first
            # resume otherwise resurrects previous iterations' files).
            try:
                (case_path / rel).unlink()
            except OSError:
                pass

        _fresh_file(PLAN_PATH)
        _fresh_file("agent/verdict.md")
        planner_result = run_role("planner", None, _state_summary(case_path))
        planner_fresh = (
            _ok(planner_result) and PLAN_PATH in planner_result.changed_files
        )
        verdict_fresh = "agent/verdict.md" in planner_result.changed_files
        plan = _read_plan(case_path) if planner_fresh else None
        if plan is None:
            actions: list[str] = [role]
            declared = False
            rationale = ""
        else:
            actions = list(plan["actions"])
            declared = bool(plan["declared_solved"])
            rationale = plan["rationale"]
        if declared:
            actions = ["verifier"]
            _fresh_file("agent/stage-results.json")
            _fresh_file("verification/verifier-report.md")
        verifier_result = None
        for action in actions:
            if timeout is not None and spent >= timeout:
                break
            result = run_role(action, task_template if action == role else None)
            if declared and action == "verifier":
                verifier_result = result

        # The pi calls spent part of the budget; pass the remainder to
        # the in-process deterministic stages so their run subprocess
        # stays bounded by the same budget.
        remaining = None if timeout is None else max(timeout - spent, 0.1)
        stages, details = _deterministic_solver(case_path, timeout=remaining)
        stages = dict(stages)
        details = dict(details)

        file_result, file_detail = file_stage(case_path)
        first_bad = next((r for r in runs if r.timed_out or r.returncode != 0), None)
        if first_bad is not None:
            reason = (
                "timed out" if first_bad.timed_out else f"exit {first_bad.returncode}"
            )
            stages["agent"] = "error"
            detail = f"pi {first_bad.role} {reason}"
            extra = first_bad.stderr_tail or file_detail
            if extra:
                detail += f": {extra}"
            details["agent"] = detail[:MAX_DETAIL]
        else:
            stages["agent"] = file_result
            last = runs[-1] if runs else None
            tail = last.stderr_tail if last is not None else ""
            details["agent"] = (file_detail or tail)[:MAX_DETAIL]
        all_violations = [v for r in runs for v in r.violations]
        if all_violations:
            stages["agent"] = "error"
            audit = "violations: " + "; ".join(all_violations)
            current = details.get("agent", "")
            details["agent"] = (f"{current}; {audit}" if current else audit)[
                :MAX_DETAIL
            ]
        for stage_role, (token, token_detail) in stage_tokens.items():
            details[f"agent_stage:{stage_role}"] = f"{token}: {token_detail}"[
                :MAX_DETAIL
            ]
        details["planner"] = (
            f"actions={','.join(actions)} declared={declared} {rationale}"
        )[:MAX_DETAIL]
        verifier_fresh = (
            verifier_result is not None
            and "agent/stage-results.json" in verifier_result.changed_files
        )
        verifier_report_fresh = (
            verifier_result is not None
            and "verification/verifier-report.md" in verifier_result.changed_files
        )
        # A verifier "warn" (minor findings, all checks run) still
        # accepts the declaration when the deterministic gates pass;
        # "fail"/"error"/"skipped" never do.
        details["declared_solved"] = (
            "true"
            if declared
            and verdict_fresh
            and verifier_fresh
            and verifier_report_fresh
            and stages["agent"] in ("pass", "warn")
            and stages.get("validate") == "pass"
            and stages.get("quotes") == "pass"
            else "false"
        )
        return stages, details

    return solver


def _resolve_case(raw: str) -> Path | None:
    candidate = Path(raw)
    if candidate.is_dir():
        return candidate.resolve()
    named = ROOT / "cases" / raw
    if named.is_dir():
        return named.resolve()
    return None


def _solve_main(argv: list[str]) -> int:
    """``python -m src.agent_driver solve <case> --budget-seconds N``.

    Runs the persistent proactive loop with the planner-led pi solver.
    Disk-first: state lives in the case dir plus the ledger
    (default ``<case>/agent/ledger.jsonl``), so rerunning this command
    resumes a case wherever a previous run stopped. Exit codes mirror
    ``src.proactive``: 0 success (target or agent-declared + verifier
    pass), 1 stopped without success, 3 kill switch, 2 setup error.
    """
    from src.proactive import KILL_SWITCH, proactive_solve

    parser = argparse.ArgumentParser(
        prog="python -m src.agent_driver solve",
        description="Persistently solve one case with planner-led pi stages.",
    )
    parser.add_argument("case", help="case name under cases/ or a case path")
    parser.add_argument("--budget-seconds", type=float, required=True)
    parser.add_argument("--target-level", type=int, default=4)
    parser.add_argument("--max-iterations", type=int, default=10)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--thinking", default=DEFAULT_THINKING)
    parser.add_argument("--pi-binary", default="pi")
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--kill-switch", default=None)
    options = parser.parse_args(argv)

    case_dir = _resolve_case(options.case)
    if case_dir is None:
        print(f"error: unknown case: {options.case!r}", file=sys.stderr)
        return 2
    if shutil.which(options.pi_binary) is None:
        print(f"error: pi binary not found: {options.pi_binary}", file=sys.stderr)
        return 2
    try:
        validate_model_resolves(
            options.model, pi_binary=options.pi_binary, cwd=case_dir
        )
    except AgentDriverError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    result = proactive_solve(
        case_dir,
        options.budget_seconds,
        target_level=options.target_level,
        max_iterations=options.max_iterations,
        ledger_path=options.ledger or (case_dir / "agent" / "ledger.jsonl"),
        kill_switch_path=options.kill_switch or (ROOT / "STOP"),
        solver=make_pi_solver(
            model=options.model,
            thinking=options.thinking,
            pi_binary=options.pi_binary,
        ),
    )
    print(json.dumps(asdict(result), sort_keys=True))
    if result.stop_reason == KILL_SWITCH:
        return 3
    return 0 if result.success else 1


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:]) if argv is None else list(argv)
    # `solve` subcommand, unless this is a legacy stage invocation on
    # a case directory literally named "solve" (raw[1] == "--role").
    if raw[:1] == ["solve"] and (len(raw) == 1 or raw[1] != "--role"):
        return _solve_main(raw[1:])
    parser = argparse.ArgumentParser(
        prog="python -m src.agent_driver",
        description="Run one audited pi agent stage on a case directory.",
        epilog="Subcommand: solve <case> --budget-seconds N \n"
        "runs the persistent planner-led solve loop (see "
        "`python -m src.agent_driver solve --help`).",
    )
    parser.add_argument("case_dir", help="path to a case directory")
    parser.add_argument("--role", required=True, help=", ".join(sorted(ROLE_PROMPTS)))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--thinking", default=DEFAULT_THINKING)
    parser.add_argument(
        "--timeout-seconds", type=float, default=DEFAULT_TIMEOUT_SECONDS
    )
    parser.add_argument("--task", default=None, help="override the generated task text")
    options = parser.parse_args(argv)

    case_dir = _resolve_case(options.case_dir)
    if case_dir is None:
        print(
            f"error: not a case directory: {options.case_dir!r}",
            file=sys.stderr,
        )
        return 2
    if options.role not in ROLE_PROMPTS:
        print(
            f"error: unknown role: {options.role!r} "
            f"(choose from {', '.join(sorted(ROLE_PROMPTS))})",
            file=sys.stderr,
        )
        return 2
    try:
        task = (
            options.task
            if options.task is not None
            else build_task(case_dir, options.role)
        )
        result = run_pi_stage(
            case_dir,
            options.role,
            task,
            model=options.model,
            thinking=options.thinking,
            timeout_seconds=options.timeout_seconds,
        )
    except (AgentDriverError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if result.returncode != 0:
        config_line = _model_config_error_line(
            f"{result.stdout_tail}\n{result.stderr_tail}", options.model
        )
        if config_line is not None:
            print(
                f"error: pi model {options.model!r} does not resolve: {config_line}",
                file=sys.stderr,
            )
            return 2

    print(json.dumps(asdict(result), sort_keys=True))
    if result.returncode == 0 and not result.violations:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
