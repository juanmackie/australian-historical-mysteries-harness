"""Tests for the pi agent driver (src/agent_driver.py).

Every test injects a fake runner. No test invokes pi, starts a process for
it, or needs network. The integration tests run the real proactive solver
against a temporary COPY of a tracked case, never the tracked tree.
"""

import io
import json
import shutil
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
    build_pi_argv,
    build_task,
    main,
    make_pi_solver,
    run_pi_stage,
)
from src.proactive import TARGET_REACHED, proactive_solve  # noqa: E402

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
    (agent_dir / "stage-results.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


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
        return SimpleNamespace(
            returncode=returncode, stdout=stdout, stderr=stderr
        )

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
        self.assertNotIn("bash", tools.split(","))
        prompt = argv[argv.index("--append-system-prompt") + 1]
        self.assertEqual(
            prompt, (ROOT / "prompts" / "01-archivist.md").read_text(encoding="utf-8")
        )
        self.assertEqual(argv[-2], "--")
        self.assertEqual(argv[-1], task)
        self.assertNotIn("--api-key", argv)

    def test_model_without_provider_omits_provider_flag(self):
        argv = build_pi_argv(
            CASES / FIXTURE, "mapper", "task", model="local-model"
        )
        self.assertNotIn("--provider", argv)
        self.assertEqual(
            argv[argv.index("--model") + 1], "local-model:max"
        )

    def test_thinking_and_tools_are_forwarded(self):
        argv = build_pi_argv(
            CASES / FIXTURE,
            "sceptic",
            "task",
            thinking="high",
            tools=("read",),
        )
        self.assertEqual(
            argv[argv.index("--model") + 1], f"{DEFAULT_MODEL}:high"
        )
        self.assertEqual(argv[argv.index("--tools") + 1], "read")

    def test_role_prompt_mapping_covers_repo_files(self):
        for role, rel in ROLE_PROMPTS.items():
            with self.subTest(role=role):
                self.assertTrue((ROOT / rel).is_file())

    def test_unknown_role_raises_value_error(self):
        with self.assertRaises(ValueError):
            build_pi_argv(CASES / FIXTURE, "nobody", "task")
        with self.assertRaises(ValueError):
            run_pi_stage(
                CASES / FIXTURE, "nobody", "task", runner=fake_runner()
            )

    def test_missing_prompt_file_raises_driver_error(self):
        with mock.patch.dict(
            ROLE_PROMPTS, {"archivist": "prompts/does-not-exist.md"}
        ):
            with self.assertRaises(AgentDriverError):
                run_pi_stage(
                    CASES / FIXTURE, "archivist", "task", runner=fake_runner()
                )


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
    shutil.copytree(
        CASES / FIXTURE, copy, ignore=shutil.ignore_patterns("__pycache__")
    )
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
        self.assertEqual(
            result.changed_files, ("agent/stage-results.json",)
        )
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
        self.assertTrue(
            any("results/evil.json" in item for item in result.violations)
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


    def test_symlink_creation_is_flagged_by_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = _copy_case(tmp)
            outside = Path(tmp) / "outside.txt"
            outside.write_text("outside", encoding="utf-8")

            def fake_runner(argv, cwd, timeout):
                (Path(cwd) / "agent-link").symlink_to(outside)
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

            result = run_pi_stage(
                case_dir, "archivist", "task", runner=fake_runner
            )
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


class CliTests(unittest.TestCase):
    def _stderr(self):
        return io.StringIO()

    def test_missing_case_directory_exits_2(self):
        err = self._stderr()
        with redirect_stderr(err):
            code = main(
                ["/tmp/definitely-not-a-case-dir-xyz", "--role", "archivist"]
            )
        self.assertEqual(code, 2)
        self.assertIn("not a case directory", err.getvalue())

    def test_unknown_role_exits_2_before_running(self):
        err = self._stderr()
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stderr(err):
                code = main([tmp, "--role", "nobody"])
        self.assertEqual(code, 2)
        self.assertIn("unknown role", err.getvalue())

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
            with mock.patch(
                "src.agent_driver.run_pi_stage", return_value=result
            ):
                with redirect_stderr(self._stderr()), redirect_stdout(io.StringIO()):
                    code = main([tmp, "--role", "archivist"])
        self.assertEqual(code, 0)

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
            with mock.patch(
                "src.agent_driver.run_pi_stage", return_value=result
            ):
                with redirect_stderr(self._stderr()), redirect_stdout(io.StringIO()):
                    code = main([tmp, "--role", "archivist"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
