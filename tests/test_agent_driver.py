"""Tests for the pi agent driver (src/agent_driver.py).

Every test injects a fake runner. No test invokes pi, starts a process for
it, or needs network. The integration tests run the real proactive solver
against a temporary COPY of a tracked case, never the tracked tree.
"""

import io
import json
import shutil
import itertools
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agent_driver import (  # noqa: E402
    DEFAULT_MODEL,
    DEFAULT_TOOLS,
    ROLE_PROMPTS,
    AgentDriverError,
    MAX_PLAN_BYTES,
    MODEL_PROBE_TIMEOUT_SECONDS,
    _read_plan,
    _state_summary,
    build_pi_argv,
    build_task,
    main,
    make_pi_solver,
    run_pi_stage,
    validate_model_resolves,
)
from src.proactive import AGENT_SOLVED, TARGET_REACHED, proactive_solve  # noqa: E402

CASES = ROOT / "cases"
FIXTURE = "002-synthetic-drift-reconstruction"

STAGE_RESULTS_OK = {
    "agent": "fake-archivist",
    "summary": "fake agent pass",
    "stages": {"source-audit": {"result": "pass", "detail": "3 rows checked"}},
}


def write_stage_results(case_dir, payload):
    agent_dir = Path(case_dir) / "agent"
    agent_dir.mkdir(parents=True, exist_ok=True)
    (agent_dir / "stage-results.json").write_text(json.dumps(payload), encoding="utf-8")


def fake_runner(
    *,
    returncode=0,
    stdout="",
    stderr="",
    on_run=None,
    timeout=False,
    timeout_output=None,
):
    """Runner stub with the real signature ``(argv, cwd, timeout)``."""

    def runner(argv, cwd, timeout_seconds):
        runner.calls.append((argv, cwd, timeout_seconds))
        if on_run is not None:
            on_run(Path(cwd))
        if timeout:
            raise subprocess.TimeoutExpired(
                argv, timeout_seconds, output=timeout_output, stderr="killed"
            )
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    runner.calls = []
    return runner


class ArgvTests(unittest.TestCase):
    def test_default_argv_shape(self):
        task = "read the case and report"
        argv = build_pi_argv(CASES / FIXTURE, "archivist", task)

        self.assertEqual(argv[0], "pi")
        self.assertIn("-p", argv)
        self.assertIn("--no-session", argv)
        provider = argv[argv.index("--provider") + 1]
        self.assertEqual(provider, "subq")
        model = argv[argv.index("--model") + 1]
        self.assertEqual(model, f"{DEFAULT_MODEL}:max")
        tools = argv[argv.index("--tools") + 1]
        self.assertEqual(tools, ",".join(DEFAULT_TOOLS))
        self.assertIn("bash", tools.split(","))  # full bash, owner choice
        prompt = argv[argv.index("--append-system-prompt") + 1]
        self.assertEqual(
            prompt, (ROOT / "prompts" / "01-archivist.md").read_text(encoding="utf-8")
        )
        self.assertEqual(argv[-2], "--")
        self.assertEqual(argv[-1], task)
        self.assertNotIn("--api-key", argv)

    def test_model_without_provider_omits_provider_flag(self):
        argv = build_pi_argv(CASES / FIXTURE, "mapper", "task", model="local-model")
        self.assertNotIn("--provider", argv)
        self.assertEqual(argv[argv.index("--model") + 1], "local-model:max")

    def test_thinking_and_tools_are_forwarded(self):
        argv = build_pi_argv(
            CASES / FIXTURE,
            "sceptic",
            "task",
            thinking="high",
            tools=("read",),
        )
        self.assertEqual(argv[argv.index("--model") + 1], f"{DEFAULT_MODEL}:high")
        self.assertEqual(argv[argv.index("--tools") + 1], "read")

    def test_role_prompt_mapping_covers_repo_files(self):
        for role, rel in ROLE_PROMPTS.items():
            with self.subTest(role=role):
                self.assertTrue((ROOT / rel).is_file())

    def test_unknown_role_raises_value_error(self):
        with self.assertRaises(ValueError):
            build_pi_argv(CASES / FIXTURE, "nobody", "task")
        with self.assertRaises(ValueError):
            run_pi_stage(CASES / FIXTURE, "nobody", "task", runner=fake_runner())

    def test_missing_prompt_file_raises_driver_error(self):
        with mock.patch.dict(ROLE_PROMPTS, {"archivist": "prompts/does-not-exist.md"}):
            with self.assertRaises(AgentDriverError):
                run_pi_stage(CASES / FIXTURE, "archivist", "task", runner=fake_runner())


class TaskTests(unittest.TestCase):
    def test_task_has_bounded_case_context(self):
        task = build_task(CASES / FIXTURE, "archivist")
        claim = (CASES / FIXTURE / "claim.md").read_text(encoding="utf-8")
        self.assertIn(str((CASES / FIXTURE).resolve()), task)
        self.assertIn(claim[:200], task)
        self.assertIn("SRC-D001", task)
        self.assertIn("agent/stage-results.json", task)

    def test_claim_excerpt_is_capped_at_2000_characters(self):
        with tempfile.TemporaryDirectory() as tmp:
            long_claim = "A" * 1500 + "B" * 1500
            (Path(tmp) / "claim.md").write_text(long_claim, encoding="utf-8")
            task = build_task(tmp, "archivist")
        self.assertIn("A" * 1500 + "B" * 500, task)
        self.assertNotIn("B" * 600, task)

    def test_default_task_includes_research_tools_and_repo_root(self):
        task = build_task(CASES / FIXTURE, "archivist")
        self.assertIn("Research actively with bash", task)
        self.assertIn("rustscrapling research", task)
        self.assertIn(str(ROOT), task)
        self.assertIn("agent/verdict.md", task)

    def test_task_states_raw_leads_evidence_tier(self):
        task = build_task(CASES / FIXTURE, "archivist")
        self.assertIn("raw/ is leads only", task)
        self.assertIn("never backs a sources.csv row", task)
        self.assertIn("url_or_reference at evidence/", task)
        self.assertIn("/raw/research-leads.md", task)

    def test_state_summary_placeholder(self):
        task = build_task(
            CASES / FIXTURE,
            "planner",
            "{state_summary}",
            state_summary="L2; unmet none",
        )
        self.assertEqual(task, "L2; unmet none")

    def test_state_summary_reports_level_and_source_count(self):
        summary = _state_summary(CASES / FIXTURE)
        self.assertIn("Maturity L4", summary)
        self.assertIn("sources listed: 3", summary)

    def test_custom_template_placeholders(self):
        task = build_task(
            CASES / FIXTURE,
            "verifier",
            "{role} @ {case_dir} ids={source_ids}",
        )
        self.assertTrue(task.startswith("verifier @ "))
        self.assertIn("SRC-D001", task)

    def test_unknown_placeholder_raises_value_error(self):
        with self.assertRaises(ValueError):
            build_task(CASES / FIXTURE, "archivist", "{nope}")


def _copy_case(tmp):
    copy = Path(tmp) / FIXTURE
    shutil.copytree(CASES / FIXTURE, copy, ignore=shutil.ignore_patterns("__pycache__"))
    return copy


class RunStageTests(unittest.TestCase):
    def test_fake_runner_writes_agent_file_no_violation(self):
        runner = fake_runner(
            on_run=lambda cwd: write_stage_results(cwd, STAGE_RESULTS_OK)
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = run_pi_stage(tmp, "archivist", "task", runner=runner)

        self.assertEqual(result.returncode, 0)
        self.assertFalse(result.timed_out)
        self.assertEqual(result.changed_files, ("agent/stage-results.json",))
        self.assertEqual(result.violations, ())
        argv, cwd, timeout = runner.calls[0]
        self.assertEqual(Path(cwd), Path(tmp))
        self.assertEqual(timeout, 600.0)
        self.assertEqual(argv[-1], "task")

    def test_write_outside_allowed_paths_is_a_violation(self):
        def write_outside(cwd):
            target = cwd / "results"
            target.mkdir()
            (target / "evil.json").write_text("{}", encoding="utf-8")

        runner = fake_runner(on_run=write_outside)
        with tempfile.TemporaryDirectory() as tmp:
            result = run_pi_stage(tmp, "archivist", "task", runner=runner)

        self.assertIn("results/evil.json", result.changed_files)
        self.assertTrue(any("results/evil.json" in item for item in result.violations))

    def test_raw_leads_write_is_not_a_violation(self):
        # raw/ is the leads tier (raw downloads, scratch HTML): writing
        # or modifying it inside the case is allowed, even though a
        # raw/ file can never back a sources.csv row (see TaskTests).
        def write_raw(cwd):
            (cwd / "raw" / "api-tmp.html").write_text(
                "<html>lead</html>", encoding="utf-8"
            )
            with (cwd / "raw" / "seed.txt").open("a", encoding="utf-8") as handle:
                handle.write("more lead\n")

        runner = fake_runner(on_run=write_raw)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "raw").mkdir()
            (Path(tmp) / "raw" / "seed.txt").write_text(
                "seed\n", encoding="utf-8"
            )
            result = run_pi_stage(tmp, "archivist", "task", runner=runner)

        self.assertEqual(
            result.changed_files, ("raw/api-tmp.html", "raw/seed.txt")
        )
        self.assertEqual(result.violations, ())

    def test_src_and_other_case_writes_are_still_violations(self):
        def write_disallowed(cwd):
            (cwd / "src").mkdir()
            (cwd / "src" / "evil.py").write_text("x = 1\n", encoding="utf-8")
            (cwd / "other-case").mkdir()
            (cwd / "other-case" / "claim.md").write_text(
                "not this case", encoding="utf-8"
            )

        runner = fake_runner(on_run=write_disallowed)
        with tempfile.TemporaryDirectory() as tmp:
            result = run_pi_stage(tmp, "archivist", "task", runner=runner)

        self.assertTrue(
            any("src/evil.py" in item for item in result.violations),
            result.violations,
        )
        self.assertTrue(
            any("other-case/claim.md" in item for item in result.violations),
            result.violations,
        )

    def test_deletion_of_allowed_file_is_a_violation(self):
        def delete_evidence(cwd):
            (cwd / "evidence" / "note.txt").unlink()

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "evidence").mkdir()
            (Path(tmp) / "evidence" / "note.txt").write_text(
                "evidence", encoding="utf-8"
            )
            result = run_pi_stage(
                tmp, "archivist", "task", runner=fake_runner(on_run=delete_evidence)
            )

        self.assertIn("evidence/note.txt", result.changed_files)
        self.assertEqual(len(result.violations), 1)
        self.assertIn("deleted", result.violations[0])

    def test_modification_of_allowed_file_is_not_a_violation(self):
        def append_claim(cwd):
            with (cwd / "claim.md").open("a", encoding="utf-8") as handle:
                handle.write("\nmore\n")

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "claim.md").write_text("claim", encoding="utf-8")
            result = run_pi_stage(
                tmp, "archivist", "task", runner=fake_runner(on_run=append_claim)
            )

        self.assertEqual(result.changed_files, ("claim.md",))
        self.assertEqual(result.violations, ())

    def test_nonzero_exit_is_a_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_pi_stage(
                tmp,
                "archivist",
                "task",
                runner=fake_runner(returncode=1, stderr="boom"),
            )
        self.assertEqual(result.returncode, 1)
        self.assertFalse(result.timed_out)
        self.assertEqual(result.stderr_tail, "boom")

    def test_timeout_is_a_result_and_still_audits(self):
        def write_then_timeout(cwd):
            (cwd / "agent").mkdir()
            (cwd / "agent" / "partial.txt").write_text("x", encoding="utf-8")

        runner = fake_runner(on_run=write_then_timeout, timeout=True)
        with tempfile.TemporaryDirectory() as tmp:
            result = run_pi_stage(tmp, "archivist", "task", runner=runner)

        self.assertTrue(result.timed_out)
        self.assertIsNone(result.returncode)
        self.assertEqual(result.changed_files, ("agent/partial.txt",))
        self.assertEqual(result.violations, ())

    def test_tails_are_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_pi_stage(
                tmp,
                "archivist",
                "task",
                runner=fake_runner(stdout="s" * 10000, stderr="e" * 10000),
            )
        self.assertEqual(len(result.stdout_tail), 4000)
        self.assertEqual(len(result.stderr_tail), 4000)

    def test_missing_pi_binary_raises_before_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(AgentDriverError):
                run_pi_stage(
                    tmp,
                    "archivist",
                    "task",
                    pi_binary="/nonexistent/pi-xyz",
                    runner=None,
                )
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_verifier_report_path_is_allowed(self):
        # prompts/05-verifier.md writes a verification report; that
        # path must be inside the audit allowlist or a live verifier
        # pass could never be accepted (found in a live loop run).
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_case(tmp)

            def fake_runner(argv, cwd, timeout):
                report = Path(cwd) / "verification" / "verifier-report.md"
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("PASS", encoding="utf-8")
                write_stage_results(cwd, STAGE_RESULTS_OK)
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

            result = run_pi_stage(case_dir, "verifier", "task", runner=fake_runner)
            self.assertEqual(result.violations, ())
            self.assertIn("verification/verifier-report.md", result.changed_files)

    def test_sceptic_can_write_its_own_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_case(tmp)

            def fake_runner(argv, cwd, timeout):
                report = Path(cwd) / "verification" / "sceptic-report.md"
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("findings", encoding="utf-8")
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

            result = run_pi_stage(case_dir, "sceptic", "task", runner=fake_runner)
            self.assertEqual(result.violations, ())

    def test_archivist_cannot_write_sceptic_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_case(tmp)

            def fake_runner(argv, cwd, timeout):
                report = Path(cwd) / "verification" / "sceptic-report.md"
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("fabricated", encoding="utf-8")
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

            result = run_pi_stage(case_dir, "archivist", "task", runner=fake_runner)
            self.assertTrue(
                any("sceptic-report" in v for v in result.violations),
                result.violations,
            )

    def test_symlink_creation_is_flagged_by_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_case(tmp)
            outside = Path(tmp) / "outside.txt"
            outside.write_text("outside", encoding="utf-8")

            def fake_runner(argv, cwd, timeout):
                (Path(cwd) / "agent-link").symlink_to(outside)
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

            result = run_pi_stage(case_dir, "archivist", "task", runner=fake_runner)
            self.assertTrue(
                any("agent-link" in v for v in result.violations),
                result.violations,
            )

    def test_solver_timeout_zero_is_clamped_positive(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_case(tmp)
            seen = {}

            def fake_runner(argv, cwd, timeout):
                seen["timeout"] = timeout
                agent_dir = Path(cwd) / "agent"
                agent_dir.mkdir(exist_ok=True)
                (agent_dir / "stage-results.json").write_text(
                    json.dumps(
                        {
                            "agent": "fake",
                            "stages": {"a": {"result": "pass"}},
                        }
                    ),
                    encoding="utf-8",
                )
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

            solver = make_pi_solver("archivist", runner=fake_runner)
            stages, _details = solver(case_dir, timeout=0)
            self.assertGreaterEqual(seen["timeout"], 0.1)
            self.assertEqual(stages["agent"], "pass")


class PlanTests(unittest.TestCase):
    def test_read_plan_clamps_actions_and_requires_bool_declared(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp)
            (case_dir / "agent").mkdir()
            plan_path = case_dir / "agent" / "plan.json"
            self.assertIsNone(_read_plan(case_dir))  # absent -> no plan
            plan_path.write_text("not json", encoding="utf-8")
            self.assertIsNone(_read_plan(case_dir))  # invalid -> no plan
            plan_path.write_text(
                json.dumps(
                    {
                        "next_actions": [
                            "archivist",
                            "planner",
                            "bogus",
                            "archivist",
                            "mapper",
                            "sceptic",
                            "verifier",
                        ],
                        "declared_solved": "yes",
                        "rationale": "  keep   going  ",
                    }
                ),
                encoding="utf-8",
            )
            plan = _read_plan(case_dir)
            self.assertEqual(plan["actions"], ["archivist", "mapper", "sceptic"])
            self.assertFalse(plan["declared_solved"])
            self.assertEqual(plan["rationale"], "keep going")
            plan_path.write_text(
                json.dumps({"next_actions": [], "declared_solved": True}),
                encoding="utf-8",
            )
            self.assertTrue(_read_plan(case_dir)["declared_solved"])
            plan_path.write_text("x" * (MAX_PLAN_BYTES + 1), encoding="utf-8")
            self.assertIsNone(_read_plan(case_dir))  # over the size cap


class SolverIntegrationTests(unittest.TestCase):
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

    def test_solver_merges_agent_pass_into_target_reached(self):
        runner = fake_runner(
            on_run=lambda cwd: write_stage_results(cwd, STAGE_RESULTS_OK)
        )
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            ledger = Path(tmp) / "proactive.jsonl"
            result = proactive_solve(
                copy,
                120,
                target_level=4,
                ledger_path=ledger,
                solver=make_pi_solver("archivist", runner=runner),
            )
            events = self._events(ledger)

        self.assertTrue(result.success)
        self.assertEqual(result.stop_reason, TARGET_REACHED)
        stages = events[0]["stages"]
        self.assertEqual(stages["agent"], "pass")
        self.assertEqual(stages["validate"], "pass")
        self.assertEqual(stages["quotes"], "pass")
        self.assertIn("fake agent pass", events[0]["stage_details"]["agent"])

    @staticmethod
    def _planner_runner(
        *,
        declared=False,
        verifier_result="pass",
        actions=("archivist",),
        write_verdict=True,
        verifier_report=True,
    ):
        calls = []

        def runner(argv, cwd, timeout):
            prompt = argv[argv.index("--append-system-prompt") + 1]
            if prompt.startswith("# Role 07"):
                role = "planner"
            elif prompt.startswith("# Role 05"):
                role = "verifier"
            elif prompt.startswith("# Role 02"):
                role = "mapper"
            elif prompt.startswith("# Role 04"):
                role = "sceptic"
            else:
                role = "archivist"
            calls.append(role)
            case_dir = Path(cwd)
            if role == "planner":
                agent_dir = case_dir / "agent"
                agent_dir.mkdir(parents=True, exist_ok=True)
                (agent_dir / "plan.json").write_text(
                    json.dumps(
                        {
                            "next_actions": list(actions),
                            "declared_solved": declared,
                            "rationale": "test plan",
                        }
                    ),
                    encoding="utf-8",
                )
                if declared and write_verdict:
                    (agent_dir / "verdict.md").write_text("verdict", encoding="utf-8")
            if role == "verifier" and declared:
                if verifier_report:
                    report = case_dir / "verification" / "verifier-report.md"
                    report.parent.mkdir(parents=True, exist_ok=True)
                    report.write_text("PASS", encoding="utf-8")
                payload = {
                    "agent": "fake-verifier",
                    "summary": "verdict check",
                    "stages": {
                        "verdict": {"result": verifier_result, "detail": "checked"}
                    },
                }
            else:
                payload = STAGE_RESULTS_OK
            write_stage_results(case_dir, payload)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        runner.calls = calls
        return runner

    def test_planner_led_solver_runs_planned_role(self):
        runner = self._planner_runner()
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertEqual(runner.calls, ["planner", "archivist"])
        self.assertEqual(stages["agent"], "pass")
        self.assertIn("actions=archivist", details["planner"])
        self.assertEqual(details["declared_solved"], "false")

    def test_declared_solved_runs_verifier_and_stops_loop(self):
        runner = self._planner_runner(declared=True, verifier_result="pass")
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            result = proactive_solve(
                copy,
                120,
                target_level=99,
                solver=make_pi_solver(runner=runner),
                monotonic=lambda: 0.0,
            )
        self.assertEqual(runner.calls, ["planner", "verifier"])
        self.assertTrue(result.success)
        self.assertEqual(result.stop_reason, AGENT_SOLVED)
        self.assertEqual(result.iterations, 1)

    def test_declared_solved_verifier_fail_is_not_accepted(self):
        runner = self._planner_runner(declared=True, verifier_result="fail")
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertEqual(runner.calls, ["planner", "verifier"])
        self.assertEqual(stages["agent"], "fail")
        self.assertEqual(details["declared_solved"], "false")

    def test_declared_solved_verifier_warn_is_accepted_with_gates(self):
        # Live-loop finding: a verifier that passes every check but
        # warns on minor items must still accept the declaration when
        # deterministic validate/quotes pass.
        runner = self._planner_runner(declared=True, verifier_result="warn")
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertEqual(runner.calls, ["planner", "verifier"])
        self.assertEqual(stages["agent"], "warn")
        self.assertEqual(details["declared_solved"], "true")

    def test_valid_empty_plan_runs_no_role(self):
        runner = self._planner_runner(actions=())
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            _stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertEqual(runner.calls, ["planner"])
        self.assertTrue(details["planner"].startswith("actions= declared=False"))
        self.assertEqual(details["declared_solved"], "false")

    def test_stale_plan_is_not_reused(self):
        calls = []

        def runner(argv, cwd, timeout):
            prompt = argv[argv.index("--append-system-prompt") + 1]
            role = "planner" if prompt.startswith("# Role 07") else "archivist"
            calls.append(role)
            write_stage_results(Path(cwd), STAGE_RESULTS_OK)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            agent_dir = copy / "agent"
            agent_dir.mkdir(parents=True, exist_ok=True)
            (agent_dir / "plan.json").write_text(
                json.dumps({"next_actions": ["verifier"], "declared_solved": True}),
                encoding="utf-8",
            )
            _stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertEqual(calls, ["planner", "archivist"])
        self.assertEqual(details["declared_solved"], "false")

    def test_declared_requires_fresh_verifier_stage_results(self):
        calls = []

        def runner(argv, cwd, timeout):
            prompt = argv[argv.index("--append-system-prompt") + 1]
            role = "planner" if prompt.startswith("# Role 07") else "verifier"
            calls.append(role)
            case_dir = Path(cwd)
            if role == "planner":
                agent_dir = case_dir / "agent"
                agent_dir.mkdir(parents=True, exist_ok=True)
                (agent_dir / "plan.json").write_text(
                    json.dumps({"next_actions": [], "declared_solved": True}),
                    encoding="utf-8",
                )
                (agent_dir / "verdict.md").write_text("v", encoding="utf-8")
            else:
                report = case_dir / "verification" / "verifier-report.md"
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("PASS", encoding="utf-8")
            write_stage_results(case_dir, STAGE_RESULTS_OK)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        # Verifier branch above still writes stage-results via the
        # shared tail; remove it there to simulate a report-only run.
        base_runner = runner

        def report_only_runner(argv, cwd, timeout):
            prompt = argv[argv.index("--append-system-prompt") + 1]
            if prompt.startswith("# Role 05"):
                calls.append("verifier")
                report = Path(cwd) / "verification" / "verifier-report.md"
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("PASS", encoding="utf-8")
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
            return base_runner(argv, cwd, timeout)

        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            stages, details = make_pi_solver(runner=report_only_runner)(
                copy, timeout=60
            )
        self.assertEqual(calls, ["planner", "verifier"])
        self.assertEqual(stages["agent"], "skipped")
        self.assertEqual(details["declared_solved"], "false")

    def test_declared_accepts_identical_fresh_verifier_report(self):
        # The report is unlinked before the verifier, so rewriting
        # byte-identical content still counts as fresh.
        runner = self._planner_runner(declared=True, verifier_result="pass")
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            report = copy / "verification" / "verifier-report.md"
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text("PASS", encoding="utf-8")
            _stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertEqual(details["declared_solved"], "true")

    def test_per_stage_tokens_are_ledgered(self):
        def runner(argv, cwd, timeout):
            prompt = argv[argv.index("--append-system-prompt") + 1]
            case_dir = Path(cwd)
            if prompt.startswith("# Role 07"):
                agent_dir = case_dir / "agent"
                agent_dir.mkdir(parents=True, exist_ok=True)
                (agent_dir / "plan.json").write_text(
                    json.dumps({"next_actions": ["archivist", "mapper"]}),
                    encoding="utf-8",
                )
                write_stage_results(case_dir, STAGE_RESULTS_OK)
            elif prompt.startswith("# Role 01"):
                write_stage_results(
                    case_dir,
                    {
                        "agent": "fake-archivist",
                        "stages": {"a": {"result": "fail", "detail": "bad evidence"}},
                    },
                )
            else:
                write_stage_results(case_dir, STAGE_RESULTS_OK)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertTrue(details["agent_stage:archivist"].startswith("fail"))
        self.assertEqual(stages["agent"], "pass")  # last stage (mapper) token

    def test_budget_split_skips_later_actions(self):
        # Injected durations (each pi run "takes" 10s of clock) instead
        # of wall-clock sleeps, so the split cannot flake on a slow host.
        from src import agent_driver as driver_module

        runner = self._planner_runner(actions=("archivist", "mapper"))
        clock = itertools.count(0, 10)
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            with mock.patch.object(
                driver_module.time, "monotonic", lambda: next(clock)
            ):
                make_pi_solver(runner=runner)(copy, timeout=15)
        self.assertEqual(runner.calls, ["planner", "archivist"])

    def test_timeout_none_runs_every_planned_action(self):
        runner = self._planner_runner(actions=("archivist", "mapper"))
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            make_pi_solver(runner=runner)(copy, timeout=None)
        self.assertEqual(runner.calls, ["planner", "archivist", "mapper"])

    def test_invalid_plan_falls_back_to_default_role(self):
        calls = []

        def runner(argv, cwd, timeout):
            prompt = argv[argv.index("--append-system-prompt") + 1]
            role = "planner" if prompt.startswith("# Role 07") else "archivist"
            calls.append(role)
            if role == "planner":
                agent_dir = Path(cwd) / "agent"
                agent_dir.mkdir(parents=True, exist_ok=True)
                (agent_dir / "plan.json").write_text("not json", encoding="utf-8")
            write_stage_results(Path(cwd), STAGE_RESULTS_OK)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            _stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertEqual(calls, ["planner", "archivist"])
        self.assertEqual(details["declared_solved"], "false")

    def test_declared_requires_fresh_verdict_and_verifier_report(self):
        for label, kwargs in (
            ("no verdict", {"write_verdict": False}),
            ("no verifier report", {"verifier_report": False}),
        ):
            with self.subTest(label=label):
                runner = self._planner_runner(declared=True, **kwargs)
                with tempfile.TemporaryDirectory() as tmp:
                    copy = self._copy_fixture(tmp)
                    _stages, details = make_pi_solver(runner=runner)(copy, timeout=60)
                self.assertEqual(details["declared_solved"], "false")

    def test_last_role_writing_no_stage_results_yields_skipped(self):
        def runner(argv, cwd, timeout):
            prompt = argv[argv.index("--append-system-prompt") + 1]
            case_dir = Path(cwd)
            if prompt.startswith("# Role 07"):
                agent_dir = case_dir / "agent"
                agent_dir.mkdir(parents=True, exist_ok=True)
                (agent_dir / "plan.json").write_text(
                    json.dumps({"next_actions": ["archivist", "mapper"]}),
                    encoding="utf-8",
                )
                write_stage_results(case_dir, STAGE_RESULTS_OK)
            elif prompt.startswith("# Role 01"):
                write_stage_results(case_dir, STAGE_RESULTS_OK)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            stages, _details = make_pi_solver(runner=runner)(copy, timeout=60)
        self.assertEqual(stages["agent"], "skipped")

    def test_solver_marks_violations_as_agent_error(self):
        def write_outside(cwd):
            (cwd / "results").mkdir(exist_ok=True)
            (cwd / "results" / "evil.txt").write_text("x", encoding="utf-8")
            write_stage_results(cwd, STAGE_RESULTS_OK)

        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            solver = make_pi_solver(
                "archivist", runner=fake_runner(on_run=write_outside)
            )
            stages, details = solver(copy, timeout=60)

        self.assertEqual(stages["agent"], "error")
        self.assertIn("violations", details["agent"])
        self.assertIn("results/evil.txt", details["agent"])

    def test_solver_marks_nonzero_exit_as_agent_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = self._copy_fixture(tmp)
            solver = make_pi_solver(
                "archivist", runner=fake_runner(returncode=2, stderr="bad key")
            )
            stages, details = solver(copy, timeout=60)

        self.assertEqual(stages["agent"], "error")
        self.assertIn("exit 2", details["agent"])
        self.assertIn("bad key", details["agent"])


class ModelValidationTests(unittest.TestCase):
    """Fail-fast model probe: fake runners only, never real pi."""

    MODEL = "nosuchprovider-xyz/no-such-model-xyz"
    AMBIENT = 'Warning: No models match pattern "opencode-go/hy4-flash-free"'
    ROWS = "provider model context\nsubq subq-savant-1.4 4M\n"

    def test_probe_success_ignores_ambient_other_pattern_warning(self):
        probe = fake_runner(returncode=0, stdout=self.ROWS, stderr=self.AMBIENT)
        validate_model_resolves(DEFAULT_MODEL, runner=probe)
        argv, _cwd, timeout = probe.calls[0]
        self.assertEqual(argv, ["pi", "--list-models", DEFAULT_MODEL])
        self.assertEqual(timeout, MODEL_PROBE_TIMEOUT_SECONDS)
        self.assertLessEqual(timeout, 5.0)

    def test_probe_unknown_provider_exits_nonzero_and_names_line(self):
        line = 'Error: Unknown provider "command-code". Use --list-models.'
        probe = fake_runner(returncode=1, stderr=f"{self.AMBIENT}\n{line}")
        with self.assertRaises(AgentDriverError) as caught:
            validate_model_resolves("command-code/claude-haiku-4-5-20251001", runner=probe)
        self.assertIn("command-code/claude-haiku-4-5-20251001", str(caught.exception))
        self.assertIn(line, str(caught.exception))

    def test_probe_no_models_matching_is_failure_despite_exit_0(self):
        line = f'No models matching "{self.MODEL}"'
        probe = fake_runner(returncode=0, stdout=line + "\n", stderr=self.AMBIENT)
        with self.assertRaises(AgentDriverError) as caught:
            validate_model_resolves(self.MODEL, runner=probe)
        self.assertIn(self.MODEL, str(caught.exception))
        self.assertIn(line, str(caught.exception))

    def test_probe_header_only_and_empty_output_are_failures(self):
        for stdout in ("provider model context\n", ""):
            with self.subTest(stdout=stdout):
                probe = fake_runner(returncode=0, stdout=stdout)
                with self.assertRaises(AgentDriverError):
                    validate_model_resolves(self.MODEL, runner=probe)

    def test_probe_timeout_and_oserror_are_config_errors(self):
        with self.assertRaises(AgentDriverError) as caught:
            validate_model_resolves(self.MODEL, runner=fake_runner(timeout=True))
        self.assertIn(self.MODEL, str(caught.exception))
        self.assertIn("timed out", str(caught.exception))

        def missing(argv, cwd, timeout):
            raise OSError("no such file")

        with self.assertRaises(AgentDriverError) as caught:
            validate_model_resolves(self.MODEL, runner=missing)
        self.assertIn(self.MODEL, str(caught.exception))

    def test_real_probe_success_is_cached_per_process(self):
        from src import agent_driver as driver_module

        model = "cacheprobe/model-xyz"
        key = ("pi", model)
        driver_module._MODEL_PROBE_CACHE.discard(key)
        self.addCleanup(driver_module._MODEL_PROBE_CACHE.discard, key)
        completed = SimpleNamespace(returncode=0, stdout=self.ROWS, stderr="")
        with mock.patch.object(
            driver_module.subprocess, "run", return_value=completed
        ) as run_mock:
            validate_model_resolves(model)
            validate_model_resolves(model)
        self.assertEqual(run_mock.call_count, 1)
        self.assertEqual(run_mock.call_args[0][0], ["pi", "--list-models", model])
        self.assertEqual(run_mock.call_args[1]["timeout"], MODEL_PROBE_TIMEOUT_SECONDS)

    def test_solver_probe_failure_runs_zero_stages(self):
        stage_runner = fake_runner(returncode=0)
        probe_runner = fake_runner(
            returncode=1, stderr='Error: Unknown provider "nosuchprovider-xyz".'
        )
        solver = make_pi_solver(
            model=self.MODEL, runner=stage_runner, probe_runner=probe_runner
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(AgentDriverError) as caught:
                solver(_copy_case(tmp), timeout=60)
        self.assertEqual(stage_runner.calls, [])
        self.assertEqual(len(probe_runner.calls), 1)
        self.assertIn(self.MODEL, str(caught.exception))
        self.assertIn('Unknown provider "nosuchprovider-xyz"', str(caught.exception))

    def test_solver_probe_success_then_stages_run(self):
        stage_runner = fake_runner(
            on_run=lambda cwd: write_stage_results(cwd, STAGE_RESULTS_OK)
        )
        probe_runner = fake_runner(returncode=0, stdout=self.ROWS, stderr=self.AMBIENT)
        solver = make_pi_solver(runner=stage_runner, probe_runner=probe_runner)
        with tempfile.TemporaryDirectory() as tmp:
            stages, _details = solver(_copy_case(tmp), timeout=60)
        self.assertEqual(len(probe_runner.calls), 1)
        self.assertEqual(len(stage_runner.calls), 2)  # planner + archivist
        self.assertEqual(stages["agent"], "pass")

    def test_stage_unknown_provider_is_config_error_after_one_attempt(self):
        stderr = (
            f"{self.AMBIENT}\n"
            'Error: Unknown provider "command-code". Use --list-models to see.'
        )
        stage_runner = fake_runner(returncode=1, stderr=stderr)
        solver = make_pi_solver(
            model="command-code/claude-haiku-4-5-20251001", runner=stage_runner
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(AgentDriverError) as caught:
                solver(_copy_case(tmp), timeout=60)
        self.assertEqual(len(stage_runner.calls), 1)  # planner only, no fallback
        self.assertIn('Unknown provider "command-code"', str(caught.exception))

    def test_stage_ambient_other_pattern_warning_is_not_config_error(self):
        stage_runner = fake_runner(
            returncode=1, stderr=f"{self.AMBIENT}\nboom"
        )
        solver = make_pi_solver(model=self.MODEL, runner=stage_runner)
        with tempfile.TemporaryDirectory() as tmp:
            stages, details = solver(_copy_case(tmp), timeout=60)
        self.assertEqual(stages["agent"], "error")
        self.assertEqual(len(stage_runner.calls), 2)  # planner + archivist fallback
        self.assertIn("boom", details["agent"])


class CliTests(unittest.TestCase):
    def _stderr(self):
        return io.StringIO()

    def test_missing_case_directory_exits_2(self):
        err = self._stderr()
        with redirect_stderr(err):
            code = main(["/tmp/definitely-not-a-case-dir-xyz", "--role", "archivist"])
        self.assertEqual(code, 2)
        self.assertIn("not a case directory", err.getvalue())

    def test_unknown_role_exits_2_before_running(self):
        err = self._stderr()
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stderr(err):
                code = main([tmp, "--role", "nobody"])
        self.assertEqual(code, 2)
        self.assertIn("unknown role", err.getvalue())

    def test_solve_dispatch_uses_sys_argv_when_argv_is_none(self):
        # `python -m` calls main() with argv=None; dispatch must look
        # at sys.argv or `solve` falls into the legacy stage parser.
        err = io.StringIO()
        argv = ["src.agent_driver", "solve", "/nope-xyz-case", "--budget-seconds", "60"]
        with mock.patch.object(sys, "argv", argv), redirect_stderr(err):
            code = main()
        self.assertEqual(code, 2)
        self.assertIn("unknown case", err.getvalue())

    def test_solve_unknown_case_exits_2(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["solve", "/nope-xyz-case", "--budget-seconds", "60"])
        self.assertEqual(code, 2)
        self.assertIn("unknown case", err.getvalue())

    def test_solve_missing_pi_exits_2(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stderr(err):
                code = main(
                    [
                        "solve",
                        tmp,
                        "--budget-seconds",
                        "60",
                        "--pi-binary",
                        "definitely-missing-pi-xyz",
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("pi binary not found", err.getvalue())

    def test_solve_exit_codes_follow_result(self):
        from src import agent_driver as driver_module
        from src.proactive import KILL_SWITCH, ProactiveResult

        def fake_result(stop_reason, success):
            return ProactiveResult(
                case_id="case",
                success=success,
                stop_reason=stop_reason,
                iterations=1,
                final_level=4,
                target_level=4,
                budget_seconds=60.0,
                elapsed_seconds=0.1,
            )

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(
                    driver_module.shutil, "which", return_value="/usr/bin/pi"
                ),
                mock.patch.object(
                    driver_module, "validate_model_resolves", return_value=None
                ),
                mock.patch("src.proactive.proactive_solve") as mocked,
                redirect_stdout(io.StringIO()),
            ):
                mocked.return_value = fake_result(AGENT_SOLVED, True)
                self.assertEqual(main(["solve", tmp, "--budget-seconds", "60"]), 0)
                mocked.return_value = fake_result(KILL_SWITCH, False)
                self.assertEqual(main(["solve", tmp, "--budget-seconds", "60"]), 3)

    def test_stage_success_prints_json_and_exits_0(self):
        from src.agent_driver import AgentRunResult

        result = AgentRunResult(
            role="archivist",
            returncode=0,
            timed_out=False,
            duration_seconds=0.1,
            changed_files=(),
            violations=(),
            stdout_tail="",
            stderr_tail="",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("src.agent_driver.run_pi_stage", return_value=result):
                with redirect_stderr(self._stderr()), redirect_stdout(io.StringIO()):
                    code = main([tmp, "--role", "archivist"])
        self.assertEqual(code, 0)

    def test_solve_unresolvable_model_exits_2_before_any_stage(self):
        from src import agent_driver as driver_module

        err = io.StringIO()
        message = (
            "pi model 'nosuchprovider-xyz/no-such-model-xyz' does not resolve "
            '(pi --list-models): No models matching "nosuchprovider-xyz/no-such-model-xyz"'
        )
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(
                    driver_module.shutil, "which", return_value="/usr/bin/pi"
                ),
                mock.patch.object(
                    driver_module,
                    "validate_model_resolves",
                    side_effect=AgentDriverError(message),
                ) as validated,
                mock.patch("src.proactive.proactive_solve") as mocked,
                redirect_stderr(err),
            ):
                code = main(
                    [
                        "solve",
                        tmp,
                        "--budget-seconds",
                        "60",
                        "--model",
                        "nosuchprovider-xyz/no-such-model-xyz",
                    ]
                )
        self.assertEqual(code, 2)
        validated.assert_called_once()
        mocked.assert_not_called()  # zero stages: the loop never starts
        self.assertIn("nosuchprovider-xyz/no-such-model-xyz", err.getvalue())
        self.assertIn("No models matching", err.getvalue())

    def test_stage_config_error_exits_2(self):
        from src.agent_driver import AgentRunResult

        result = AgentRunResult(
            role="archivist",
            returncode=1,
            timed_out=False,
            duration_seconds=0.1,
            changed_files=(),
            violations=(),
            stdout_tail="",
            stderr_tail='Error: Unknown provider "command-code".',
        )
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("src.agent_driver.run_pi_stage", return_value=result):
                with redirect_stderr(err), redirect_stdout(io.StringIO()):
                    code = main(
                        [
                            tmp,
                            "--role",
                            "archivist",
                            "--model",
                            "command-code/claude-haiku-4-5-20251001",
                        ]
                    )
        self.assertEqual(code, 2)
        self.assertIn('Unknown provider "command-code"', err.getvalue())

    def test_stage_failure_exits_1(self):
        from src.agent_driver import AgentRunResult

        result = AgentRunResult(
            role="archivist",
            returncode=1,
            timed_out=False,
            duration_seconds=0.1,
            changed_files=(),
            violations=(),
            stdout_tail="",
            stderr_tail="",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("src.agent_driver.run_pi_stage", return_value=result):
                with redirect_stderr(self._stderr()), redirect_stdout(io.StringIO()):
                    code = main([tmp, "--role", "archivist"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
