"""Tests for deterministic triage (src/triage.py)."""

import csv
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.triage import rank_cases, triage_case  # noqa: E402

SOURCE_HEADER = [
    "source_id",
    "observer_or_publication",
    "verbatim_quote",
    "locator",
    "url_or_reference",
    "file_hash_sha256",
]


def _row(source_id, quote="A verbatim quote.", locator="page 1", excerpt=True):
    row = {
        "source_id": source_id,
        "observer_or_publication": f"Observer {source_id}",
        "verbatim_quote": quote,
        "locator": locator,
        "url_or_reference": f"evidence/{source_id.lower()}.txt",
        "file_hash_sha256": "",
    }
    return row, excerpt


def write_sources(case_dir, rows):
    """Write sources.csv; materialise and hash excerpts unless excerpt=False."""
    case_dir.mkdir(parents=True, exist_ok=True)
    for row, excerpt in rows:
        if not excerpt:
            continue
        path = case_dir / row["url_or_reference"]
        path.parent.mkdir(parents=True, exist_ok=True)
        text = row["verbatim_quote"] + "\n"
        # LF on every platform: the hash below is taken over these bytes.
        path.write_text(text, encoding="utf-8", newline="\n")
        row["file_hash_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    with (case_dir / "sources.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=SOURCE_HEADER)
        writer.writeheader()
        for row, _ in rows:
            writer.writerow(row)


def make_case(
    root,
    case_id,
    *,
    config=None,
    claim="Can this loss be matched to one candidate?",
    hypotheses="Falsifier: a register date after the loss kills H-001.",
    rows=None,
    ranked=False,
    sceptic=False,
):
    case_dir = Path(root) / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "claim.md").write_text(f"# Claim\n\n{claim}\n", encoding="utf-8")
    (case_dir / "hypotheses.md").write_text(
        f"# Hypotheses\n\n## H-001\n\n{hypotheses}\n", encoding="utf-8"
    )
    if config is not None:
        (case_dir / "case-config.json").write_text(
            json.dumps(config), encoding="utf-8"
        )
    if rows is not None:
        write_sources(case_dir, rows)
    if ranked:
        results = case_dir / "results"
        results.mkdir(exist_ok=True)
        (results / "ranked.csv").write_text(
            "rank,candidate_id\n1,CAND-1\n", encoding="utf-8"
        )
    if sceptic:
        verification = case_dir / "verification"
        verification.mkdir(exist_ok=True)
        (verification / "sceptic-report.md").write_text(
            "Report.\n", encoding="utf-8"
        )
    return case_dir


class TriageAxesTest(unittest.TestCase):
    def test_all_axes_bounded_and_constant_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = make_case(
                tmp,
                "001-case",
                config={"type": "wreck-matching"},
                rows=[_row("SRC-1")],
            )
            result = triage_case(case_dir)
            self.assertEqual(result.case_id, "001-case")
            self.assertEqual(set(result.axes), {
                "boundedness",
                "data_availability",
                "falsifiability",
                "reconstructability",
                "ethics_risk",
                "expected_info_gain",
                "est_cost",
            })
            for name, value in result.axes.items():
                self.assertGreaterEqual(value, 0.0, name)
                self.assertLessEqual(value, 1.0, name)
            self.assertEqual(result.axes["est_cost"], 1.0)

    def test_data_availability_tiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = make_case(tmp, "000-missing")
            self.assertEqual(triage_case(missing).axes["data_availability"], 0.1)

            one_row = make_case(tmp, "001-one-row", rows=[_row("SRC-1")])
            self.assertEqual(triage_case(one_row).axes["data_availability"], 0.5)

            three_rows = make_case(
                tmp,
                "002-three-rows",
                rows=[_row("SRC-1"), _row("SRC-2"), _row("SRC-3")],
            )
            self.assertEqual(
                triage_case(three_rows).axes["data_availability"], 1.0
            )

            unverified = make_case(
                tmp,
                "003-unverified",
                rows=[
                    _row("SRC-1", excerpt=False),
                    _row("SRC-2", excerpt=False),
                    _row("SRC-3", excerpt=False),
                ],
            )
            self.assertEqual(
                triage_case(unverified).axes["data_availability"], 0.5
            )

    def test_known_and_unknown_type_axes(self):
        with tempfile.TemporaryDirectory() as tmp:
            known = make_case(
                tmp, "000-known", config={"type": "drift-reconstruction"}
            )
            known_result = triage_case(known)
            self.assertEqual(known_result.axes["boundedness"], 1.0)
            self.assertEqual(known_result.axes["reconstructability"], 0.5)

            ranked = make_case(
                tmp,
                "001-ranked",
                config={"type": "drift-reconstruction"},
                ranked=True,
            )
            self.assertEqual(
                triage_case(ranked).axes["reconstructability"], 1.0
            )

            unknown = make_case(tmp, "002-unknown", config={"type": "not-a-type"})
            unknown_result = triage_case(unknown)
            self.assertEqual(unknown_result.axes["boundedness"], 0.3)
            self.assertEqual(unknown_result.axes["reconstructability"], 0.2)

    def test_expected_info_gain_from_maturity_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            queued = make_case(tmp, "000-queued", claim="", hypotheses="")
            self.assertEqual(triage_case(queued).axes["expected_info_gain"], 1.0)

            capped = make_case(
                tmp,
                "001-capped",
                config={"type": "wreck-matching"},
                rows=[_row("SRC-1"), _row("SRC-2"), _row("SRC-3")],
                ranked=True,
                sceptic=True,
            )
            self.assertEqual(
                triage_case(capped).axes["expected_info_gain"], 0.2
            )


class TriageExclusionTest(unittest.TestCase):
    def test_consultation_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = make_case(
                tmp,
                "000-consult",
                claim="**CONSULTATION REQUIRED.** Human remains may be involved.",
            )
            result = triage_case(case_dir)
            self.assertTrue(result.excluded)
            self.assertEqual(result.exclusion_reasons, ("consultation_required",))
            self.assertEqual(result.priority, 0.0)
            self.assertEqual(result.axes["ethics_risk"], 1.0)

    def test_no_falsifier_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = make_case(
                tmp,
                "000-unfalsifiable",
                hypotheses="H-001 is probably true because it feels right.",
            )
            result = triage_case(case_dir)
            self.assertTrue(result.excluded)
            self.assertEqual(result.exclusion_reasons, ("no_falsifier",))
            self.assertEqual(result.priority, 0.0)
            self.assertEqual(result.axes["falsifiability"], 0.0)

    def test_negated_falsifier_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = make_case(
                tmp,
                "000-negated",
                hypotheses="This claim is unfalsifiable; no test could falsify it.",
            )
            result = triage_case(case_dir)
            self.assertTrue(result.excluded)
            self.assertEqual(result.exclusion_reasons, ("no_falsifier",))
            self.assertEqual(result.axes["falsifiability"], 0.0)

    def test_exclusion_reasons_are_all_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = make_case(
                tmp,
                "000-both",
                claim="**CONSULTATION REQUIRED.**",
                hypotheses="No testable statement here.",
            )
            result = triage_case(case_dir)
            self.assertEqual(
                result.exclusion_reasons,
                ("consultation_required", "no_falsifier"),
            )


class RankCasesTest(unittest.TestCase):
    def test_rank_is_deterministic_and_excluded_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_case(
                tmp,
                "010-mid",
                config={"type": "wreck-matching"},
                rows=[_row("SRC-1")],
            )
            make_case(
                tmp,
                "000-high",
                config={"type": "wreck-matching"},
                rows=[_row("SRC-1"), _row("SRC-2"), _row("SRC-3")],
                ranked=True,
            )
            make_case(
                tmp,
                "020-excluded",
                hypotheses="Untestable.",
                config={"type": "wreck-matching"},
            )
            first = rank_cases(tmp)
            second = rank_cases(tmp)
            # Level-first ordering: the L1 case advances before the L3
            # case even though its priority score is lower; excluded last.
            self.assertEqual(
                [item.case_id for item in first],
                ["010-mid", "000-high", "020-excluded"],
            )
            self.assertEqual(first, second)
            self.assertTrue(first[-1].excluded)
            self.assertEqual(first[-1].priority, 0.0)
            levels = [item.level for item in first if not item.excluded]
            self.assertEqual(levels, sorted(levels))

    def test_missing_cases_dir_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(rank_cases(Path(tmp) / "absent"), [])

    def test_not_a_directory_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "file.txt"
            path.write_text("x", encoding="utf-8")
            with self.assertRaises(ValueError):
                triage_case(path)


if __name__ == "__main__":
    unittest.main()
