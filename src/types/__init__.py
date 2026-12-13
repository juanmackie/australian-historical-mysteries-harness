"""Mystery-type plugin registry.

Plugin contract: a case's ``case-config.json`` carries a non-empty
string ``"type"`` that selects a runner from :data:`RUNNERS`. A runner
is a callable ``fn(case_dir, output_dir) -> int`` that reads only the
case directory and writes only under the output directory, returning a
process-style exit code (0 on success). Malformed config inside a
runner raises ``KeyError``/``TypeError``/``ValueError``/``OSError``,
which ``src.run`` converts to exit 2; runners must not catch those
for config errors. Unknown or missing types also exit 2 in ``src.run``.

``src.run`` re-exports :data:`RUNNERS` so existing
``from src.run import RUNNERS`` consumers (GUI, verifier) keep working.
"""

from .aviation_loss import _run_aviation_loss
from .dating_provenance import _run_dating_provenance
from .drift_reconstruction import _run_drift_reconstruction
from .event_reconstruction import _run_event_reconstruction
from .identity_resolution import _run_identity_resolution
from .overland_expedition import _run_overland_expedition
from .wreck_matching import _run_wreck_matching

RUNNERS = {
    "wreck-matching": _run_wreck_matching,
    "drift-reconstruction": _run_drift_reconstruction,
    "aviation-loss": _run_aviation_loss,
    "identity-resolution": _run_identity_resolution,
    "dating-provenance": _run_dating_provenance,
    "overland-expedition": _run_overland_expedition,
    "event-reconstruction": _run_event_reconstruction,
}

#: Ranked output file per case type, relative to the case directory. The L3
#: maturity rule (``src.maturity``) and the wizard's next-step advice
#: (``src.wizard``) both read this map, so a new plugin adds its entry here.
RANKED_OUTPUT_BY_TYPE = {
    "wreck-matching": "results/ranked.csv",
    "drift-reconstruction": "results/sightings_ranked.csv",
    "aviation-loss": "results/ranked.csv",
    "identity-resolution": "results/identity_ranked.csv",
    "dating-provenance": "results/dating_ranked.csv",
    "overland-expedition": "results/ranked.csv",
    "event-reconstruction": "results/events_ranked.csv",
}
#: Ranked files accepted when a case declares no known type (legacy cases).
RANKED_OUTPUT_LEGACY = ("results/ranked.csv", "results/sightings_ranked.csv")

__all__ = ["RUNNERS", "RANKED_OUTPUT_BY_TYPE", "RANKED_OUTPUT_LEGACY"]
