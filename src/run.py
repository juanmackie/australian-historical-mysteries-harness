"""Generic case runner: ``python -m src.run <case>``.

Dispatch is driven only by ``case-config.json``: the required non-empty
string ``type`` selects a runner from :data:`RUNNERS`. The registry lives
in ``src.types`` and is re-exported here so existing
``from src.run import RUNNERS`` consumers (GUI, verifier) keep working.
Unknown or missing types (and a missing or unreadable config) exit 2.
There are two type plugins today (``wreck-matching`` and
``drift-reconstruction``, in ``src/types/``); add the next type
plugin there.

Usage
-----
    python -m src.run 000-synthetic-test-case
    python -m src.run cases/000-synthetic-test-case --output-dir /tmp/case000

With no ``--output-dir`` results are written into the case directory,
exactly as the former per-case runner did. With ``--output-dir`` the
``results/`` and ``figures/`` trees are written under that root.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.types import RUNNERS

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "cases"


def _resolve_case(raw: str) -> Path | None:
    candidate = Path(raw)
    if candidate.is_dir():
        return candidate.resolve()
    named = CASES_DIR / raw
    if named.is_dir():
        return named.resolve()
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", help="case name under cases/ or a path to a case directory")
    parser.add_argument("--output-dir", default=None)
    options = parser.parse_args(argv)

    case_dir = _resolve_case(options.case)
    if case_dir is None:
        print(f"error: unknown case: {options.case!r}", file=sys.stderr)
        return 2

    config_path = case_dir / "case-config.json"
    if not config_path.is_file():
        print(f"error: missing case-config.json in {case_dir}", file=sys.stderr)
        return 2
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"error: cannot read {config_path}: {error}", file=sys.stderr)
        return 2
    case_type = config.get("type") if isinstance(config, dict) else None
    if not isinstance(case_type, str) or not case_type.strip():
        print(
            'error: case-config.json must carry a non-empty string "type"',
            file=sys.stderr,
        )
        return 2
    runner = RUNNERS.get(case_type.strip())
    if runner is None:
        print(
            f"error: unknown case type {case_type!r} "
            f"(known: {', '.join(sorted(RUNNERS))})",
            file=sys.stderr,
        )
        return 2

    output_dir = Path(options.output_dir) if options.output_dir else case_dir
    try:
        return runner(case_dir, output_dir)
    except (KeyError, TypeError, ValueError, OSError) as error:
        print(
            f"error: malformed case-config for type {case_type.strip()!r}: {error}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
