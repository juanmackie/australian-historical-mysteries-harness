"""Tests for the event-reconstruction type plugin (P4, sixth type).

The synthetic fixture ``cases/008-synthetic-event-reconstruction`` records
six invented events from three fictional accounts. Two asserted orders are
contradicted by the recorded times (E2 before E1, E5 before E3), and the
assertions E3 -> E4 -> E5 -> E3 form a 3-event cycle. Events are ranked
chronologically; the date-only deposition sorts last and the UTC+11
despatch is converted to UTC. An unknown event id in a relation, an
unknown relation kind and a duplicate event id must exit 2.
"""

import csv
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.geo_output import assert_public_safe  # noqa: E402
from src.run import main as run_main  # noqa: E402

CASE_NAME = "008-synthetic-event-reconstruction"
CASE_DIR = ROOT / "cases" / CASE_NAME
EXPECTED_OUTPUTS = (
    "results/events_ranked.csv",
    "results/timeline.md",
    "results/timeline_report.json",
)


def _read_ranked(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _copy_fixture(tmp: str) -> Path:
    case_dir = Path(tmp) / CASE_NAME
    shutil.copytree(CASE_DIR, case_dir)
    return case_dir


def _rewrite_csv(path: Path, mutate) -> None:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        rows = list(reader)
    mutate(rows)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class EventFixtureRunTests(unittest.TestCase):
    def test_fixture_runs_and_ranks_events_chronologically(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                code = run_main([CASE_NAME, "--output-dir", tmp])
            self.assertEqual(code, 0, out.getvalue())
            for relative in EXPECTED_OUTPUTS:
                self.assertTrue(
                    (Path(tmp) / relative).is_file(), f"missing {relative}"
                )
            ranked = _read_ranked(Path(tmp) / "results" / "events_ranked.csv")
            self.assertEqual(len(ranked), 7)
            self.assertEqual([row["rank"] for row in ranked], [str(n) for n in range(1, 8)])
            self.assertEqual(ranked[0]["event_id"], "E1")
            self.assertEqual(ranked[-1]["event_id"], "E5")
            # Date-only deposition sorts at midnight on the next day.
            self.assertEqual(ranked[-1]["datetime"], "1889-03-05T00:00:00")
            # UTC+11 despatch is published on the UTC clock.
            despatch = next(row for row in ranked if row["event_id"] == "E6")
            self.assertEqual(despatch["datetime"], "1889-03-04T12:00:00")
            self.assertLess(
                int(ranked[0]["rank"]),
                int(next(r for r in ranked if r["event_id"] == "E2")["rank"]),
            )

    def test_violated_relations_are_counted_and_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_main([CASE_NAME, "--output-dir", tmp]), 0)
            report = json.loads(
                (Path(tmp) / "results" / "timeline_report.json").read_text(
                    encoding="utf-8"
                )
            )
            assert_public_safe(report, max_decimals=2)
            self.assertTrue(report["synthetic"])
            self.assertEqual(report["case_id"], CASE_NAME)
            self.assertEqual(
                report["totals"],
                {
                    "events": 7,
                    "relations": 7,
                    "violated": 2,
                    "cycles": 1,
                    "cycle_groups": 1,
                },
            )
            same_time = [
                row for row in report["relations"] if row["kind"] == "same_time"
            ]
            self.assertEqual(len(same_time), 1)
            self.assertTrue(same_time[0]["satisfied"])
            violated = [
                f"{row['from_event']}->{row['to_event']}"
                for row in report["relations"]
                if not row["satisfied"]
            ]
            self.assertEqual(violated, ["E2->E1", "E5->E3"])
            by_id = {row["event_id"]: row for row in report["events"]}
            self.assertEqual(by_id["E1"]["violation_count"], 1)
            self.assertEqual(by_id["E2"]["violation_count"], 1)
            self.assertEqual(by_id["E3"]["violation_count"], 1)
            self.assertEqual(by_id["E4"]["violation_count"], 0)
            self.assertEqual(by_id["E5"]["violation_count"], 1)

    def test_three_event_cycle_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_main([CASE_NAME, "--output-dir", tmp]), 0)
            report = json.loads(
                (Path(tmp) / "results" / "timeline_report.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(len(report["cycles"]), 1)
            self.assertEqual(sorted(report["cycles"][0]), ["E3", "E4", "E5"])
            ranked = _read_ranked(Path(tmp) / "results" / "events_ranked.csv")
            members = {
                row["event_id"]
                for row in ranked
                if row["cycle_member"] == "true"
            }
            self.assertEqual(members, {"E3", "E4", "E5"})
            timeline = (Path(tmp) / "results" / "timeline.md").read_text(
                encoding="utf-8"
            )
            self.assertTrue(
                timeline.startswith("# Event timeline · "), timeline[:80]
            )
            self.assertIn("Cycle: E3 -> E4 -> E5 -> E3", timeline)
            self.assertIn(
                "A violated relation means the recorded times contradict "
                "the asserted order; it does not decide which record is wrong.",
                timeline,
            )


class EventConfigRejectionTests(unittest.TestCase):
    def test_unknown_event_in_relation_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)

            def mutate(rows):
                rows[0]["to_event"] = "E99"

            _rewrite_csv(case_dir / "inputs" / "relations.csv", mutate)
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("unknown event_id", err.getvalue())

    def test_unknown_relation_kind_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)

            def mutate(rows):
                rows[0]["kind"] = "immediately_before"

            _rewrite_csv(case_dir / "inputs" / "relations.csv", mutate)
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("unknown relation kind", err.getvalue())

    def test_duplicate_event_id_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)

            def mutate(rows):
                rows[1]["event_id"] = rows[0]["event_id"]

            _rewrite_csv(case_dir / "inputs" / "events.csv", mutate)
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("duplicate event_id", err.getvalue())

    def test_unknown_source_id_in_event_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)

            def mutate(rows):
                rows[0]["source_ids"] = "SRC-UNKNOWN"

            _rewrite_csv(case_dir / "inputs" / "events.csv", mutate)
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("SRC-UNKNOWN", err.getvalue())

    def test_events_path_outside_case_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_fixture(tmp)
            config_path = case_dir / "case-config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["events_csv"] = "../outside.csv"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = run_main(
                    [str(case_dir), "--output-dir", str(Path(tmp) / "out")]
                )
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("inside the case directory", err.getvalue())


class VerifyRegistryTests(unittest.TestCase):
    def test_event_type_is_compared_but_has_no_figure(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "harness_verify", ROOT / "methodology" / "verify.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertLessEqual(set(module.FIGURE_BY_TYPE), set(module.COMPARE_BY_TYPE))
        self.assertIn("event-reconstruction", module.COMPARE_BY_TYPE)
        self.assertNotIn("event-reconstruction", module.FIGURE_BY_TYPE)
        self.assertEqual(
            module.COMPARE_BY_TYPE["event-reconstruction"],
            (
                "results/events_ranked.csv",
                "results/timeline.md",
                "results/timeline_report.json",
            ),
        )


if __name__ == "__main__":
    unittest.main()
