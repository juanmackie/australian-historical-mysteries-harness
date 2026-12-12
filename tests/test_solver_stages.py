"""Tests for the advisory solver stages (src/solver_stages.py).

Synthetic sources, registers and prose only. The integration tests run the
real proactive solver against a temporary COPY of a tracked case, never
the tracked tree.
"""

import csv
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.proactive import TARGET_REACHED, proactive_solve  # noqa: E402
from src.solver_stages import (  # noqa: E402
    ADVISORY_STAGES,
    DEFAULT_ADVISORY_STAGES,
    file_stage,
    identity_stage,
    reprint_stage,
    sceptic_stage,
)
from src.source_table import SOURCE_FIELDS  # noqa: E402

CASES = ROOT / "cases"
FIXTURE = "002-synthetic-drift-reconstruction"
STAGE_RESULTS = {"pass", "warn", "fail", "skipped"}

QUOTE_A = (
    "the harbour master reported that the barque marrabool sailed from "
    "port invention on wednesday morning bound for sydney with a cargo "
    "of wool and copper and general stores for the voyage"
)
QUOTE_B = QUOTE_A.replace("wednesday", "thursday")


def base_row(**overrides):
    row = {name: "" for name in SOURCE_FIELDS}
    row.update(
        {
            "source_id": "SRC-1",
            "case_id": "999-test-case",
            "date": "1911-06-15",
            "place": "Cape Fictitious (fictional)",
            "observer_or_publication": "SYNTHETIC observer",
            "verbatim_quote": QUOTE_A,
            "locator": "SYNTHETIC box 1, page 2",
            "url_or_reference": "evidence/note.txt",
            "accessed_date": "2026-12-12",
            "reliability_notes": "SYNTHETIC; invented for a stage test.",
            "rights_or_access_notes": "SYNTHETIC; no real rights apply.",
        }
    )
    row.update(overrides)
    return row


def write_sources(case_dir, rows):
    path = Path(case_dir) / "sources.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=SOURCE_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_register(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=("vessel_name", "type_or_rig", "year_lost", "tons")
        )
        writer.writeheader()
        writer.writerows(rows)


def write_config(case_dir, config):
    (Path(case_dir) / "case-config.json").write_text(
        json.dumps(config), encoding="utf-8"
    )


def write_agent_results(case_dir, payload):
    path = Path(case_dir) / "agent" / "stage-results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class ReprintStageTests(unittest.TestCase):
    def test_duplicate_quotes_warn_with_group_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_sources(
                tmp,
                [
                    base_row(source_id="SRC-A"),
                    base_row(source_id="SRC-B"),
                ],
            )
            result, detail = reprint_stage(tmp)

        self.assertEqual(result, "warn")
        self.assertIn("1 reprint group(s)", detail)
        self.assertIn("SRC-A", detail)
        self.assertIn("SRC-B", detail)

    def test_unrelated_quotes_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_sources(
                tmp,
                [
                    base_row(source_id="SRC-A", verbatim_quote=QUOTE_A),
                    base_row(
                        source_id="SRC-B",
                        verbatim_quote=(
                            "alpha bravo charlie delta echo foxtrot golf hotel "
                            "india juliet kilo lima mike november oscar papa"
                        ),
                    ),
                ],
            )
            result, detail = reprint_stage(tmp)

        self.assertEqual(result, "pass")
        self.assertEqual(detail, "no reprint groups")

    def test_threshold_is_honoured(self):
        # One changed word gives ~0.6875 similarity: below 0.8, above 0.6.
        with tempfile.TemporaryDirectory() as tmp:
            write_sources(
                tmp,
                [
                    base_row(source_id="SRC-A", verbatim_quote=QUOTE_A),
                    base_row(source_id="SRC-B", verbatim_quote=QUOTE_B),
                ],
            )
            self.assertEqual(reprint_stage(tmp)[0], "pass")
            self.assertEqual(reprint_stage(tmp, threshold=0.6)[0], "warn")

    def test_missing_sources_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(reprint_stage(tmp), ("skipped", "no sources.csv"))

    def test_unreadable_sources_is_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sources.csv").write_bytes(b"\xff\xfe\x00broken")
            result, detail = reprint_stage(tmp)

        self.assertEqual(result, "fail")
        self.assertIn("cannot read sources.csv", detail)


class ScepticStageTests(unittest.TestCase):
    def test_claim_violation_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "claim.md").write_text(
                "The team identified the wreck in 2020.\n", encoding="utf-8"
            )
            result, detail = sceptic_stage(tmp)

        self.assertEqual(result, "warn")
        self.assertIn("1 claim-language finding(s)", detail)
        self.assertIn("identified-the-object", detail)

    def test_clean_prose_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "claim.md").write_text(
                "# Notes\n\nThe record is held by a library catalogue.\n",
                encoding="utf-8",
            )
            self.assertEqual(sceptic_stage(tmp), ("pass", "no claim-language findings"))

    def test_no_markdown_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(sceptic_stage(tmp), ("pass", "no claim-language findings"))


class IdentityStageTests(unittest.TestCase):
    def _write_registers(self, tmp):
        write_register(
            Path(tmp) / "inputs" / "register-alpha.csv",
            [{"vessel_name": "SS Iron Crown", "type_or_rig": "steamer", "year_lost": 1905, "tons": 900}],
        )
        write_register(
            Path(tmp) / "inputs" / "register-bravo.csv",
            [{"vessel_name": "Iron Crown", "type_or_rig": "steamer", "year_lost": 1911, "tons": 1500}],
        )

    def test_no_config_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(identity_stage(tmp), ("skipped", "no case-config.json"))

    def test_config_without_registers_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_config(tmp, {"type": "drift-reconstruction"})
            self.assertEqual(identity_stage(tmp), ("skipped", "no registers configured"))

    def test_cross_register_pair_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_registers(tmp)
            write_config(
                tmp,
                {
                    "registers": [
                        {"path": "inputs/register-alpha.csv", "source": "REG-ALPHA", "id_prefix": "A-"},
                        {"path": "inputs/register-bravo.csv", "source": "REG-BRAVO", "id_prefix": "B-"},
                    ]
                },
            )
            result, detail = identity_stage(tmp)

        self.assertEqual(result, "warn")
        self.assertEqual(detail, "1 candidate pair(s), 1 with contradictions")

    def test_register_inputs_override_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_registers(tmp)
            result, detail = identity_stage(
                tmp,
                register_inputs=[
                    {"path": "inputs/register-alpha.csv", "source": "REG-ALPHA", "id_prefix": "A-"},
                    {"path": "inputs/register-bravo.csv", "source": "REG-BRAVO", "id_prefix": "B-"},
                ],
            )

        self.assertEqual(result, "warn")
        self.assertIn("1 candidate pair(s)", detail)

    def test_missing_configured_register_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_config(
                tmp,
                {"registers": [{"path": "inputs/no-such-register.csv", "source": "REG-X"}]},
            )
            result, detail = identity_stage(tmp)

        self.assertEqual(result, "fail")
        self.assertIn("no-such-register.csv", detail)

    def test_no_pairs_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_register(
                Path(tmp) / "inputs" / "alpha.csv",
                [{"vessel_name": "Iron Crown", "type_or_rig": "steamer", "year_lost": 1905, "tons": 900}],
            )
            write_register(
                Path(tmp) / "inputs" / "bravo.csv",
                [{"vessel_name": "Lady Fictitious", "type_or_rig": "schooner", "year_lost": 1870, "tons": 120}],
            )
            write_config(
                tmp,
                {
                    "registers": [
                        {"path": "inputs/alpha.csv", "source": "REG-A"},
                        {"path": "inputs/bravo.csv", "source": "REG-B"},
                    ]
                },
            )
            result, detail = identity_stage(tmp)

        self.assertEqual(result, "pass")
        self.assertIn("no identity pairs across 2 record(s)", detail)


class FileStageTests(unittest.TestCase):
    def test_absent_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                file_stage(tmp), ("skipped", "no agent stage-results.json")
            )

    def test_all_pass_passes_with_summary_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(
                tmp,
                {
                    "agent": "sceptic-role",
                    "summary": "two stages checked",
                    "stages": {
                        "source-audit": {"result": "pass"},
                        "quote-check": {"result": "skipped"},
                    },
                },
            )
            result, detail = file_stage(tmp)

        self.assertEqual(result, "pass")
        self.assertIn("two stages checked", detail)

    def test_warn_dominates_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(
                tmp,
                {
                    "stages": {
                        "source-audit": {"result": "pass"},
                        "hypothesis-attack": {
                            "result": "warn",
                            "detail": "alternative fits",
                        },
                    }
                },
            )
            result, detail = file_stage(tmp)

        self.assertEqual(result, "warn")
        self.assertIn("hypothesis-attack=warn", detail)

    def test_fail_dominates_warn(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(
                tmp,
                {
                    "stages": {
                        "source-audit": {"result": "warn"},
                        "quote-check": {"result": "fail"},
                    }
                },
            )
            self.assertEqual(file_stage(tmp)[0], "fail")

    def test_malformed_json_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(tmp, "{not json")
            result, detail = file_stage(tmp)

        self.assertEqual(result, "fail")
        self.assertIn("cannot read agent stage-results.json", detail)

    def test_unknown_result_token_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(
                tmp, {"stages": {"source-audit": {"result": "maybe"}}}
            )
            result, detail = file_stage(tmp)

        self.assertEqual(result, "fail")
        self.assertIn("unknown result", detail)

    def test_missing_stages_object_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(tmp, {"agent": "sceptic-role"})
            result, detail = file_stage(tmp)

        self.assertEqual(result, "fail")
        self.assertIn("no stages object", detail)

    def test_empty_stages_object_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(tmp, {"stages": {}})
            self.assertEqual(file_stage(tmp)[0], "fail")

    def test_non_object_stage_entry_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(tmp, {"stages": {"source-audit": "pass"}})
            self.assertEqual(file_stage(tmp)[0], "fail")

    def test_non_string_summary_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(
                tmp,
                {"summary": 3, "stages": {"source-audit": {"result": "pass"}}},
            )
            self.assertEqual(file_stage(tmp)[0], "fail")


    def test_directory_at_file_path_fails_not_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent_dir = Path(tmp) / "agent" / "stage-results.json"
            agent_dir.mkdir(parents=True)
            result, _detail = file_stage(tmp)
            self.assertEqual(result, "fail")

    def test_all_skipped_stages_aggregate_to_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(
                tmp,
                {"stages": {"a": {"result": "skipped"}, "b": {"result": "skipped"}}},
            )
            result, _detail = file_stage(tmp)
            self.assertEqual(result, "skipped")

    def test_null_summary_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(
                tmp,
                {"summary": None, "stages": {"a": {"result": "pass"}}},
            )
            result, _detail = file_stage(tmp)
            self.assertEqual(result, "fail")

    def test_first_non_pass_detail_is_surfaced_without_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_agent_results(
                tmp,
                {
                    "stages": {
                        "a": {"result": "pass"},
                        "b": {"result": "warn", "detail": "two findings"},
                    }
                },
            )
            result, detail = file_stage(tmp)
            self.assertEqual(result, "warn")
            self.assertIn("two findings", detail)

    def test_oversize_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent_dir = Path(tmp) / "agent"
            agent_dir.mkdir(parents=True)
            (agent_dir / "stage-results.json").write_bytes(b" " * 1_000_001)
            result, _detail = file_stage(tmp)
            self.assertEqual(result, "fail")


class AdvisoryRegistryTests(unittest.TestCase):
    def test_default_stages_are_registered(self):
        self.assertEqual(
            DEFAULT_ADVISORY_STAGES, ("reprints", "sceptic", "agent")
        )
        for name in DEFAULT_ADVISORY_STAGES:
            self.assertIn(name, ADVISORY_STAGES)
        self.assertIn("identity", ADVISORY_STAGES)


class ProactiveAdvisoryIntegrationTest(unittest.TestCase):
    def _copy_fixture(self, tmp):
        copy = Path(tmp) / FIXTURE
        shutil.copytree(
            CASES / FIXTURE, copy, ignore=shutil.ignore_patterns("__pycache__")
        )
        return copy

    @staticmethod
    def _events(ledger):
        return [
            json.loads(line)
            for line in ledger.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def test_default_solver_ledgers_advisory_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            ledger = Path(tmp) / "proactive.jsonl"
            result = proactive_solve(copy, 120, target_level=4, ledger_path=ledger)
            events = self._events(ledger)

        self.assertTrue(result.success)
        self.assertEqual(result.stop_reason, TARGET_REACHED)
        stages = events[0]["stages"]
        self.assertEqual(stages["validate"], "pass")
        self.assertEqual(stages["quotes"], "pass")
        for name in DEFAULT_ADVISORY_STAGES:
            self.assertIn(name, stages)
            self.assertIn(stages[name], STAGE_RESULTS | {"error"})

    def test_default_solver_ledgers_agent_warn_without_blocking_success(self):
        summary = "sceptic pass: one weak finding"
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            write_agent_results(
                copy,
                {
                    "agent": "sceptic-role",
                    "summary": summary,
                    "stages": {
                        "source-audit": {"result": "pass"},
                        "hypothesis-attack": {"result": "warn"},
                    },
                },
            )
            ledger = Path(tmp) / "proactive.jsonl"
            result = proactive_solve(copy, 120, target_level=4, ledger_path=ledger)
            events = self._events(ledger)

        self.assertTrue(result.success)
        self.assertEqual(result.stop_reason, TARGET_REACHED)
        self.assertEqual(events[0]["stages"]["agent"], "warn")
        self.assertIn(summary, events[0]["stage_details"]["agent"])

    def test_agent_fail_is_ledgered_but_does_not_block_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            write_agent_results(
                copy, {"stages": {"quote-check": {"result": "fail"}}}
            )
            ledger = Path(tmp) / "proactive.jsonl"
            result = proactive_solve(copy, 120, target_level=4, ledger_path=ledger)
            events = self._events(ledger)

        self.assertTrue(result.success)
        self.assertEqual(events[0]["stages"]["agent"], "fail")

    def test_advisory_exception_is_ledgered_as_error_not_raised(self):
        def boom(case_dir):
            raise RuntimeError("advisory boom")

        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            ledger = Path(tmp) / "proactive.jsonl"
            with mock.patch.dict(ADVISORY_STAGES, {"reprints": boom}):
                result = proactive_solve(
                    copy, 120, target_level=4, ledger_path=ledger
                )
            events = self._events(ledger)

        self.assertTrue(result.success)
        self.assertEqual(result.stop_reason, TARGET_REACHED)
        self.assertEqual(events[0]["stages"]["reprints"], "error")


if __name__ == "__main__":
    unittest.main()
