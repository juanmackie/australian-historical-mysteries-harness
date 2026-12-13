#!/usr/bin/env python3
"""Score cross-register identity resolution against a fixed answer key.

Run: python3 benchmark/linkage/score.py [--json]

The corpus (``benchmark/linkage/corpus.py``) is synthetic and carries its
own answer key, so this is a measurement, not a judgement on real
registers. The function under test is
:func:`src.identity_sweep.find_identity_pairs` at its default thresholds.

Output
------
Human-readable counts, then exactly one metric line (``--json`` prints the
whole report instead, with the same number at ``metric.value``):

    METRIC linkage_f1=<value>

``linkage_f1`` is the harmonic mean of pair precision and pair recall over
the answer key. A predicted pair counts as correct only when it is the
exact ``(AUCHD entry, STATE entry)`` pair the corpus designates. Exit
status is 0 when the measurement ran; it is not a pass/fail gate, because
the number is meant to be compared between candidate implementations, not
against an arbitrary target.

A known-positive control runs first: if the identical-name case is not
found, the harness reports a broken measurement instead of a low score.

This script and the corpus are the ruler. Do not edit either one to make
a matcher look better.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from src.identity_sweep import find_identity_pairs  # noqa: E402


def _load_corpus():
    """Load the sibling corpus module by path, without a package import."""
    spec = importlib.util.spec_from_file_location(
        "linkage_corpus", HERE / "corpus.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


corpus = _load_corpus()
CONTROL_PAIR = ("A01", "B01")


def _predicted_pairs(rows: list[dict]) -> set[tuple[str, str]]:
    """Run the sweep and return predicted ``(A entry, B entry)`` pairs.

    The sweep's canonical order is by ``(source, entry_id)``, so every
    pair must arrive as ``(AUCHD, STATE)``. Anything else is a schema
    change in the module under test, not a scoring detail, so it raises.
    """
    predicted: set[tuple[str, str]] = set()
    for pair in find_identity_pairs(rows):
        if pair.source_a == corpus.SOURCE_A and pair.source_b == corpus.SOURCE_B:
            key = (pair.entry_a, pair.entry_b)
        elif pair.source_a == corpus.SOURCE_B and pair.source_b == corpus.SOURCE_A:
            key = (pair.entry_b, pair.entry_a)
        else:
            raise SystemExit(
                "score: unexpected pair sources "
                f"{pair.source_a!r}/{pair.source_b!r}"
            )
        predicted.add(key)
    return predicted


def _prf(
    predicted: set[tuple[str, str]], truth: frozenset[tuple[str, str]]
) -> dict[str, float]:
    true_positive = len(predicted & truth)
    precision = true_positive / len(predicted) if predicted else 0.0
    recall = true_positive / len(truth) if truth else 0.0
    if precision + recall == 0.0:
        f1 = 0.0
    else:
        f1 = 2.0 * precision * recall / (precision + recall)
    return {
        "true_positive": true_positive,
        "predicted": len(predicted),
        "truth": len(truth),
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def _by_family(entry_ids: set[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry_id in entry_ids:
        family = corpus.family_of_a(entry_id) or "unknown"
        counts[family] = counts.get(family, 0) + 1
    return dict(sorted(counts.items()))


def build_report() -> dict:
    rows = corpus.rows()
    truth = corpus.truth()
    negatives = corpus.negative_pairs()

    predicted = _predicted_pairs(rows)
    if CONTROL_PAIR not in predicted:
        raise SystemExit(
            "score: known-positive control failed "
            f"({CONTROL_PAIR[0]}/{CONTROL_PAIR[1]} identical-name case not "
            "returned); the measurement is broken, not the matcher"
        )

    scores = _prf(predicted, truth)
    false_negatives = truth - predicted
    false_positives = predicted - truth
    return {
        "metric": {"name": "linkage_f1", "value": scores["f1"]},
        "corpus": {
            "cases": len(corpus.CASES),
            "rows": len(rows),
            "positive_pairs": len(truth),
            "negative_pairs": len(negatives),
        },
        "scores": scores,
        "missed_by_family": _by_family({a for a, _ in false_negatives}),
        "false_positives": sorted(false_positives),
        "false_positives_named_by_design": sorted(false_positives & negatives),
        "control_ok": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="benchmark/linkage/score.py",
        description=(
            "Measure cross-register identity resolution on the synthetic "
            "linkage corpus and print METRIC linkage_f1=<value>."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the full report as JSON instead of the summary",
    )
    options = parser.parse_args(argv)

    report = build_report()
    scores = report["scores"]

    if options.json:
        # JSON only: a machine reader gets one parseable document, and the
        # metric travels inside it as report["metric"].
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    else:
        corpus_info = report["corpus"]
        print(
            f"linkage corpus: {corpus_info['cases']} cases, "
            f"{corpus_info['rows']} rows, "
            f"{corpus_info['positive_pairs']} true pairs, "
            f"{corpus_info['negative_pairs']} lure pairs"
        )
        print(
            f"  precision={scores['precision']:.4f}  "
            f"recall={scores['recall']:.4f}  f1={scores['f1']:.4f}"
        )
        print(
            f"  true positive pairs={scores['true_positive']} "
            f"predicted={scores['predicted']} truth={scores['truth']}"
        )
        if report["missed_by_family"]:
            missed = ", ".join(
                f"{family}={count}"
                for family, count in report["missed_by_family"].items()
            )
            print(f"  missed true pairs by family: {missed}")
        if report["false_positives"]:
            named = report["false_positives_named_by_design"]
            print(
                f"  false pairs: {len(report['false_positives'])} "
                f"({len(named)} of them a lure pair)"
            )
    print(f"METRIC linkage_f1={scores['f1']:.6f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
