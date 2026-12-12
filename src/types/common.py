"""Shared helpers for mystery-type plugins (``src/types``).

These helpers were moved verbatim from ``src/types/wreck_matching.py``
when the second type plugin (``drift-reconstruction``) was added, so
both plugins share one implementation and Case 000 outputs stay
byte-identical. ``wreck_matching`` re-imports ``figure_relpath`` (and
the other helpers) at module level for back-compatibility.
"""

from __future__ import annotations

from pathlib import Path

SYNTHETIC_LABEL_DEFAULT = "SYNTHETIC - NOT A REAL CLAIM"


def _optional_config_string(config: dict, key: str, default: str) -> str:
    if key not in config:
        return default
    value = config[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"case-config {key!r} must be a non-empty string")
    return value


def synthetic_label(config: dict) -> tuple[bool, str]:
    """Return ``(synthetic, label)`` from a case config.

    Semantics (exactly as previously inline in ``wreck_matching``):

    - ``synthetic`` is ``True`` only when ``config["synthetic"] is True``.
    - ``label`` is the stripped config ``label`` when configured;
      otherwise the synthetic banner default when synthetic, else ``""``.
    - A present non-string ``label`` raises ``ValueError``.
    """
    synthetic = config.get("synthetic") is True
    raw_label = config.get("label")
    if raw_label is not None and not isinstance(raw_label, str):
        raise ValueError("case-config 'label' must be a string")
    label = (raw_label or "").strip() or (
        SYNTHETIC_LABEL_DEFAULT if synthetic else ""
    )
    return synthetic, label


def _default_figure_stem(case_id: str) -> str:
    slug = "".join(char if char.isalnum() or char in "-_" else "_" for char in case_id)
    slug = slug.strip("_-") or "case"
    return f"{slug}_map"


default_figure_stem = _default_figure_stem


def figure_relpath(config: dict, case_dir: Path) -> str:
    """Expected figure path relative to the case/output root.

    Single source of truth for the figure filename, shared by the
    runners and ``methodology/verify.py`` byte comparison. Raises
    ``ValueError`` for a ``figure_stem`` containing a path separator
    or a non-string/empty optional value.
    """
    raw_case_id = config.get("case_id")
    case_id = str(raw_case_id) if raw_case_id else case_dir.name
    stem = _optional_config_string(config, "figure_stem", _default_figure_stem(case_id))
    if "/" in stem or "\\" in stem:
        raise ValueError("case-config 'figure_stem' must be a bare file stem, not a path")
    return f"figures/{stem}.svg"
