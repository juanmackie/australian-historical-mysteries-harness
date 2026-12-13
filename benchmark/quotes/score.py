#!/usr/bin/env python3
"""Score quote verification against a fixed answer key.

Run: python3 benchmark/quotes/score.py [--json]

Each corpus case pairs an invented excerpt with an invented quote and a
verdict. The function under test is
:func:`src.quote_verifier.quote_matches`, the rule behind
``verify_quote`` and ``verify_case_quotes``.

Output ends with exactly one metric line (``--json`` prints the report
instead, with the same number at ``metric.value``):

    METRIC quote_f1=<value>

``quote_f1`` is the harmonic mean of precision and recall where the
positive class is "accepted". A ``reject`` case accepted is a false
positive, which is the dangerous direction: it lets a quote that changes
a digit, a negation or a name pass as provenance.

This script and the corpus are the ruler. Do not edit either one to make
a matcher look better. The policy boundary is documented in
``benchmark/quotes/README.md``.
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

from src.quote_verifier import quote_matches  # noqa: E402


def _load_corpus():
    spec = importlib.util.spec_from_file_location("quote_corpus", HERE / "corpus.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


corpus = _load_corpus()


def build_report() -> dict:
    rows = []
    true_positive = false_positive = false_negative = true_negative = 0
    for case in corpus.CASES:
        verdict = quote_matches(corpus.quote_text(case), corpus.excerpt_text(case))
        expected = case["verdict"] == "accept"
        if verdict and expected:
            true_positive += 1
            outcome = "correct"
        elif verdict and not expected:
            false_positive += 1
            outcome = "false_accept"
        elif not verdict and expected:
            false_negative += 1
            outcome = "false_reject"
        else:
            true_negative += 1
            outcome = "correct"
        rows.append(
            {
                "case_id": case["case_id"],
                "class": case["class"],
                "expected": case["verdict"],
                "verdict": "accept" if verdict else "reject",
                "outcome": outcome,
            }
        )

    precision = (
        true_positive / (true_positive + false_positive)
        if (true_positive + false_positive)
        else 0.0
    )
    recall = (
        true_positive / (true_positive + false_negative)
        if (true_positive + false_negative)
        else 0.0
    )
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "metric": {"name": "quote_f1", "value": f1},
        "scores": {
            "true_positive": true_positive,
            "true_negative": true_negative,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        },
        "cases": rows,
        "false_accepts": [
            row["case_id"] for row in rows if row["outcome"] == "false_accept"
        ],
        "false_rejects": [
            row["case_id"] for row in rows if row["outcome"] == "false_reject"
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="benchmark/quotes/score.py",
        description="Measure quote verification and print METRIC quote_f1=<value>.",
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
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0

    print(
        f"quote corpus: {len(report['cases'])} cases "
        f"({scores['true_positive'] + scores['false_negative']} accept, "
        f"{scores['true_negative'] + scores['false_positive']} reject)"
    )
    print(
        f"  precision={scores['precision']:.4f}  recall={scores['recall']:.4f}  "
        f"f1={scores['f1']:.4f}"
    )
    if report["false_accepts"]:
        print(f"  false accepts (dangerous): {', '.join(report['false_accepts'])}")
    if report["false_rejects"]:
        print(f"  false rejects: {', '.join(report['false_rejects'])}")
    print(f"METRIC quote_f1={scores['f1']:.6f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
