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

1. Snapshot ``case_dir`` (relative path to SHA-256, ``__pycache__`` and
   symlinks skipped).
2. Run ``pi`` with :func:`build_pi_argv`.
3. Snapshot again. Added, modified and deleted paths are the audit.

The result is an :class:`AgentRunResult`, never an exception, for a stage
failure (non-zero exit, timeout, changed files). Setup errors raise
:class:`AgentDriverError` (or ``ValueError`` for an unknown role): missing
pi binary, missing role prompt file. The CLI maps those to exit 2.

Allowed writes
--------------
An agent may change only case inputs and its own output::

    agent/  evidence/  inputs/
    sources.csv  hypotheses.md  claim.md  assumptions-log.md
    research-trail.md  candidates.csv

Everything else (``results/``, ``case-config.json``, markdown not listed,
any deletion anywhere) is a violation. Violations are recorded, not
prevented: pi's tool allowlist is the first guard, this audit is the
backstop. v1 gives pi no bash tool.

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
}

DEFAULT_MODEL = "subq/subq-savant-1.4"
DEFAULT_THINKING = "max"
DEFAULT_TOOLS = ("read", "write", "edit")
DEFAULT_TIMEOUT_SECONDS = 600.0

# Files and directory prefixes an agent stage may change. Anything else,
# and any deletion, is a violation.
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
ALLOWED_PREFIXES = ("agent/", "evidence/", "inputs/")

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
- Use only evidence that already exists in this case. Do not invent a
  source, page, date or quotation.
- Every quotation must be a verbatim excerpt from an existing source row or
  evidence file, with its locator.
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
                snapshot[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                try:
                    stat = path.stat()
                    marker = f"<unreadable:{stat.st_mtime_ns}:{stat.st_size}>"
                except OSError:
                    marker = "<unreadable>"
                snapshot[rel] = marker
    return snapshot


def _is_allowed(rel: str) -> bool:
    return rel in ALLOWED_FILES or any(
        rel.startswith(prefix) for prefix in ALLOWED_PREFIXES
    )


def _audit(
    before: dict[str, str], after: dict[str, str]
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
        elif not _is_allowed(rel):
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
    changed, violations = _audit(before, after)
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
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "(no claim.md)"
    except (OSError, UnicodeDecodeError) as error:
        return f"(claim.md unreadable: {error})"
    return text[:MAX_CLAIM_CHARS]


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


def build_task(
    case_dir: str | Path, role: str, task_template: str | None = None
) -> str:
    """Fill the task template with bounded case context.

    Available placeholders: ``{role}``, ``{case_dir}``, ``{claim_excerpt}``,
    ``{source_ids}`` and ``{claim_limit}``. The claim excerpt is capped at
    2000 characters and the source id list at 200 ids.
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
        )
    except (KeyError, IndexError) as error:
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
):
    """Return a solver ``solver(case_dir, timeout=None)`` for proactive_solve.

    One call runs the pi stage (timeout ``min(cap, timeout or cap)``), then
    the deterministic stages via :func:`src.proactive._deterministic_solver`,
    then re-reads the file seam with
    :func:`src.solver_stages.file_stage` so ``stages["agent"]`` reflects
    what pi wrote. The return value is the ``(stages, details)`` tuple the
    proactive loop unpacks.

    ``agent`` is ``error`` when pi timed out, exited non-zero, or changed a
    path outside the allowed set, whatever the file says. Otherwise it is
    the file stage's own token (``pass``/``warn``/``fail``/``skipped``).

    ``runner`` is forwarded to :func:`run_pi_stage` (tests inject a fake;
    production leaves it ``None``).
    """
    def solver(case_dir, timeout=None):
        # Lazy imports: src.proactive imports src.solver_stages, and the
        # driver must stay importable from either side without a cycle.
        from src.proactive import _deterministic_solver
        from src.solver_stages import file_stage

        case_path = Path(case_dir)
        stage_timeout = (
            timeout_cap_seconds
            if timeout is None
            else min(timeout_cap_seconds, max(timeout, 0.1))
        )
        task = build_task(case_path, role, task_template)
        result = run_pi_stage(
            case_path,
            role,
            task,
            model=model,
            thinking=thinking,
            timeout_seconds=stage_timeout,
            runner=runner,
        )
        # The pi call spent part of the budget; pass the remainder to the
        # in-process deterministic stages so their run subprocess stays
        # bounded by the same budget.
        remaining = (
            None
            if timeout is None
            else max(timeout - result.duration_seconds, 0.1)
        )
        stages, details = _deterministic_solver(case_path, timeout=remaining)
        stages = dict(stages)
        details = dict(details)

        file_result, file_detail = file_stage(case_path)
        if result.timed_out or result.returncode != 0:
            reason = "timed out" if result.timed_out else f"exit {result.returncode}"
            stages["agent"] = "error"
            detail = f"pi {role} {reason}"
            extra = result.stderr_tail or file_detail
            if extra:
                detail += f": {extra}"
            details["agent"] = detail[:MAX_DETAIL]
        else:
            stages["agent"] = file_result
            details["agent"] = (file_detail or result.stderr_tail)[:MAX_DETAIL]
        if result.violations:
            stages["agent"] = "error"
            audit = "violations: " + "; ".join(result.violations)
            current = details.get("agent", "")
            details["agent"] = (
                f"{current}; {audit}" if current else audit
            )[:MAX_DETAIL]
        return stages, details

    return solver


def _resolve_case(raw: str) -> Path | None:
    candidate = Path(raw)
    if candidate.is_dir():
        return candidate.resolve()
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m src.agent_driver",
        description="Run one audited pi agent stage on a case directory.",
    )
    parser.add_argument("case_dir", help="path to a case directory")
    parser.add_argument("--role", required=True, help=", ".join(sorted(ROLE_PROMPTS)))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--thinking", default=DEFAULT_THINKING)
    parser.add_argument(
        "--timeout-seconds", type=float, default=DEFAULT_TIMEOUT_SECONDS
    )
    parser.add_argument(
        "--task", default=None, help="override the generated task text"
    )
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

    print(json.dumps(asdict(result), sort_keys=True))
    if result.returncode == 0 and not result.violations:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
