"""Tests for the optional RustScrapling connector (fake runner; no network)."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.connectors import rustscrapling as rscr  # noqa: E402
from src.connectors.rustscrapling import (  # noqa: E402
    BINARY_ENV_VAR,
    RustScraplingConfig,
    RustScraplingError,
    doctor_status,
    find_binary,
    gather_leads,
    main,
    retrieve_page,
    retrieve_to_excerpt,
    rustscrapling_transport,
)
from src.connectors.web_fetch import WebFetchConfig, WebFetchError  # noqa: E402
from src.quote_verifier import quote_matches  # noqa: E402
from src.source_table import sha256_file  # noqa: E402

URL = "https://example.test/register"
TEXT = "Wreck register entry: the barque was last seen heading south east."


def page_json(
    text=TEXT,
    *,
    url=URL,
    status=200,
    truncated=False,
    content_key="text",
    schema_version=1,
) -> str:
    return json.dumps(
        {
            "schema_version": schema_version,
            "url": url,
            "status": status,
            "content": {content_key: text},
            "truncated": truncated,
        }
    )


def typed_error(
    kind: str, message: str, hint: str = "", status: int | None = None
) -> str:
    detail = {"kind": kind, "message": message, "hint": hint}
    if status is not None:
        detail["status"] = status
    return json.dumps({"schema_version": 1, "error": detail})


class FakeRunner:
    """Return scripted (rc, stdout, stderr) triples; record each call."""

    def __init__(self, responses) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[list[str], float]] = []

    def __call__(self, argv, timeout):
        self.calls.append((list(argv), timeout))
        if not self.responses:
            raise AssertionError(f"unexpected invocation: {argv}")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def fake_binary(directory: Path) -> Path:
    path = directory / "rustscrapling"
    path.write_text("", encoding="utf-8")
    return path


class BinaryResolutionTests(unittest.TestCase):
    def test_explicit_file_and_env_file_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            self.assertEqual(find_binary(binary), binary)
            self.assertEqual(find_binary(env={BINARY_ENV_VAR: str(binary)}), binary)

    def test_missing_explicit_file_resolves_to_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no-such-binary"
            self.assertIsNone(find_binary(missing))
            self.assertIsNone(find_binary("definitely-not-a-real-binary-xyz"))

    def test_relative_explicit_path_never_falls_back_to_path(self):
        # `./rscr` names a location, not a PATH entry (regression:
        # Path strips `./`, which used to resolve via PATH instead).
        with mock.patch.object(rscr.shutil, "which", return_value="/usr/bin/rscr"):
            self.assertIsNone(find_binary("./rscr", env={}))
            self.assertIsNone(find_binary("bin/rscr", env={}))

    def test_path_fallback_prefers_rustscrapling_then_rscr(self):
        def fake_which(name):
            return "/usr/bin/rustscrapling" if name == "rustscrapling" else None

        with mock.patch.object(rscr.shutil, "which", side_effect=fake_which):
            self.assertEqual(find_binary(env={}), Path("/usr/bin/rustscrapling"))

        def fake_which_rscr(name):
            return "/usr/bin/rscr" if name == "rscr" else None

        with mock.patch.object(rscr.shutil, "which", side_effect=fake_which_rscr):
            self.assertEqual(find_binary(env={}), Path("/usr/bin/rscr"))


class ConfigTests(unittest.TestCase):
    def test_invalid_config_values_raise(self):
        for kwargs in (
            {"tier": "stealth"},
            {"timeout_seconds": 0},
            {"max_chars": 0},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    RustScraplingConfig(**kwargs)

    def test_error_is_a_web_fetch_error_with_kind(self):
        error = RustScraplingError("boom", kind="blocked")
        self.assertIsInstance(error, WebFetchError)
        self.assertEqual(error.kind, "blocked")


class PageTransportTests(unittest.TestCase):
    def test_success_argv_and_result_tuple(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, page_json(), "")])
            transport = rustscrapling_transport(
                RustScraplingConfig(binary=binary, timeout_seconds=60),
                runner=runner,
            )
            status, headers, body, final_url = transport(URL, {})
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], "text/plain; charset=utf-8")
            self.assertEqual(body.decode("utf-8"), TEXT)
            self.assertEqual(final_url, URL)
            argv, timeout = runner.calls[0]
            self.assertEqual(argv[0], str(binary))
            self.assertEqual(argv[1:4], ["--no-input", "auto", URL])
            self.assertIn("json", argv)
            self.assertEqual(timeout, 75.0)
            for forbidden in (
                "--limitbreak",
                "--profile",
                "--proxy",
                "auth",
                "vault",
                "mcp",
            ):
                self.assertNotIn(forbidden, argv)

    def test_http_tier_maps_to_get_subcommand(self):
        # Upstream page commands are `auto` and `get`; there is no
        # `http` subcommand (regression: tier token was passed raw).
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, page_json(), "")])
            transport = rustscrapling_transport(
                RustScraplingConfig(binary=binary, tier="http"), runner=runner
            )
            transport(URL, {})
            self.assertEqual(runner.calls[0][0][2], "get")

    def test_private_urls_rejected_before_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([])
            transport = rustscrapling_transport(
                RustScraplingConfig(binary=binary), runner=runner
            )
            for url in (
                "http://127.0.0.1/x",
                "http://localhost/x",
                "http://printer.local/x",
            ):
                with self.subTest(url=url):
                    with self.assertRaises(WebFetchError):
                        transport(url, {})
            self.assertEqual(runner.calls, [])

    def test_markdown_and_html_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner(
                [
                    (0, page_json("# Heading\nBody", content_key="markdown"), ""),
                    (0, page_json("<p>Body</p>", content_key="html"), ""),
                ]
            )
            transport = rustscrapling_transport(
                RustScraplingConfig(binary=binary), runner=runner
            )
            _, headers_md, body_md, _ = transport(URL, {})
            _, headers_html, body_html, _ = transport(URL, {})
            self.assertIn("text/plain", headers_md["Content-Type"])
            self.assertEqual(body_md.decode(), "# Heading\nBody")
            self.assertIn("text/html", headers_html["Content-Type"])
            self.assertEqual(body_html.decode(), "<p>Body</p>")

    def test_typed_stderr_error_preserves_kind_without_stdout_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner(
                [
                    (
                        4,
                        "SECRET-PAGE-TEXT",
                        typed_error(
                            "blocked", "bot wall secret", "hint secret", status=403
                        ),
                    )
                ]
            )
            transport = rustscrapling_transport(
                RustScraplingConfig(binary=binary), runner=runner
            )
            with self.assertRaises(RustScraplingError) as caught:
                transport(URL, {})
            self.assertEqual(caught.exception.kind, "blocked")
            self.assertEqual(caught.exception.status, 403)
            self.assertIn("site refused automated retrieval", str(caught.exception))
            self.assertNotIn("bot wall secret", str(caught.exception))
            self.assertNotIn("hint secret", str(caught.exception))
            self.assertNotIn("SECRET-PAGE-TEXT", str(caught.exception))

    def test_non_json_failure_is_generic_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(1, "", "something exploded")])
            transport = rustscrapling_transport(
                RustScraplingConfig(binary=binary), runner=runner
            )
            with self.assertRaises(RustScraplingError) as caught:
                transport(URL, {})
            self.assertEqual(caught.exception.kind, "error")
            self.assertNotIn("something exploded", str(caught.exception))

    def test_bad_payloads_are_refused(self):
        cases = [
            ("not json", "unparseable"),
            (page_json(schema_version=2), "unparseable"),
            (
                json.dumps({"url": URL, "status": 200, "content": {"text": TEXT}}),
                "unparseable",  # missing schema_version
            ),
            (
                json.dumps(
                    {"schema_version": 1, "url": URL, "content": {"text": TEXT}}
                ),
                "unparseable",  # missing integer status
            ),
            (
                json.dumps(
                    {"schema_version": 1, "status": 200, "content": {"text": TEXT}}
                ),
                "unparseable",  # missing final URL
            ),
            (page_json("   "), "empty"),
            (page_json(truncated=True), "truncated"),
            (page_json(url="http://127.0.0.1/x"), "refused_url"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            for payload, kind in cases:
                with self.subTest(kind=kind):
                    runner = FakeRunner([(0, payload, "")])
                    transport = rustscrapling_transport(
                        RustScraplingConfig(binary=binary), runner=runner
                    )
                    with self.assertRaises(RustScraplingError) as caught:
                        transport(URL, {})
                    self.assertEqual(caught.exception.kind, kind)

    def test_oversize_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, page_json(TEXT), "")])
            transport = rustscrapling_transport(
                RustScraplingConfig(binary=binary, max_chars=5), runner=runner
            )
            with self.assertRaises(RustScraplingError) as caught:
                transport(URL, {})
            self.assertEqual(caught.exception.kind, "too_large")

            runner = FakeRunner([subprocess.TimeoutExpired("rustscrapling", 5)])
            transport = rustscrapling_transport(
                RustScraplingConfig(binary=binary), runner=runner
            )
            with self.assertRaises(RustScraplingError) as caught:
                transport(URL, {})
            self.assertEqual(caught.exception.kind, "timeout")


class RetrieveIntegrationTests(unittest.TestCase):
    def test_retrieve_page_uses_cache_and_second_call_is_hit(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, page_json(), "")])
            web_config = WebFetchConfig(cache_dir=Path(tmp) / "cache")
            config = RustScraplingConfig(binary=binary)
            first = retrieve_page(
                URL, config=config, web_config=web_config, runner=runner
            )
            second = retrieve_page(
                URL, config=config, web_config=web_config, runner=runner
            )
            self.assertFalse(first.cache_hit)
            self.assertTrue(second.cache_hit)
            self.assertEqual(first.text, TEXT)
            self.assertEqual(second.text, TEXT)
            self.assertEqual(len(runner.calls), 1)

    def test_retrieve_page_http_403_payload_raises_with_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, page_json(status=403), "")])
            web_config = WebFetchConfig(cache_dir=Path(tmp) / "cache")
            with self.assertRaises(WebFetchError) as caught:
                retrieve_page(
                    URL,
                    config=RustScraplingConfig(binary=binary),
                    web_config=web_config,
                    runner=runner,
                )
            self.assertEqual(caught.exception.status, 403)

    def test_retrieve_to_excerpt_hash_matches_quote_verifier(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "case"
            case_dir.mkdir()
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, page_json(), "")])
            result = retrieve_to_excerpt(
                URL,
                case_dir,
                "evidence/register.txt",
                config=RustScraplingConfig(binary=binary),
                web_config=WebFetchConfig(cache_dir=Path(tmp) / "cache"),
                runner=runner,
            )
            excerpt = case_dir / "evidence" / "register.txt"
            self.assertTrue(excerpt.is_file())
            self.assertEqual(result["sha256"], sha256_file(excerpt))
            self.assertTrue(
                quote_matches(
                    "last seen heading south east", excerpt.read_text(encoding="utf-8")
                )
            )

    def test_missing_binary_fails_clearly_before_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner([])
            config = RustScraplingConfig(binary=Path(tmp) / "missing")
            web_config = WebFetchConfig(cache_dir=Path(tmp) / "cache")
            with self.assertRaises(RustScraplingError) as caught:
                retrieve_page(URL, config=config, web_config=web_config, runner=runner)
            self.assertEqual(caught.exception.kind, "not_found")
            self.assertIn(BINARY_ENV_VAR, str(caught.exception))
            self.assertIn("web_fetch", str(caught.exception))
            self.assertEqual(runner.calls, [])

    def test_rust_lane_cache_is_namespaced_from_stdlib(self):
        from src.connectors.web_fetch import get_page

        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, page_json("rust lane text"), "")])
            web_config = WebFetchConfig(cache_dir=Path(tmp) / "cache")
            config = RustScraplingConfig(binary=binary)
            page = retrieve_page(
                URL, config=config, web_config=web_config, runner=runner
            )
            self.assertEqual(page.text, "rust lane text")
            self.assertTrue(
                list((Path(tmp) / "cache" / "rustscrapling" / "index").glob("*.json"))
            )
            # Stdlib lane for the same URL must not read the rust body.
            stdlib_page = get_page(
                URL,
                config=web_config,
                transport=lambda url, headers: (200, {}, b"stdlib text"),
            )
            self.assertEqual(stdlib_page.text, "stdlib text")
            self.assertFalse(stdlib_page.cache_hit)
            # ...and the rust lane still hits its own namespace entry.
            again = retrieve_page(
                URL, config=config, web_config=web_config, runner=runner
            )
            self.assertTrue(again.cache_hit)
            self.assertEqual(again.text, "rust lane text")
            self.assertEqual(len(runner.calls), 1)

    @unittest.skipUnless(os.name == "posix", "fake executable needs a posix shell")
    def test_real_subprocess_runner_with_fake_executable(self):
        # dir=ROOT: /tmp is mounted noexec on some systems (TrueNAS).
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            script = Path(tmp) / "rustscrapling"
            script.write_text(
                "#!" + sys.executable + "\n"
                "import json, sys\n"
                "print(json.dumps({'schema_version': 1, 'url': sys.argv[3], "
                "'status': 200, 'content': {'text': 'real subprocess text'}, "
                "'truncated': False}))\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
            page = retrieve_page(
                URL,
                config=RustScraplingConfig(binary=script),
                web_config=WebFetchConfig(cache_dir=Path(tmp) / "cache"),
            )
            self.assertEqual(page.text, "real subprocess text")
            self.assertEqual(page.url, URL)


class SubprocessRunnerTests(unittest.TestCase):
    def test_child_env_drops_secrets_and_isolates_state(self):
        parent = {
            "PATH": "/usr/bin",
            "LANG": "C",
            "TROVE_API_KEY": "secret-key",
            "RUSTSCRAPLING_VAULT_PASSPHRASE": "secret-pass",
            "RUSTSCRAPLING_SEARCH_PROVIDER_CMD": "evil-cmd",
            "RUSTSCRAPLING_AUTH_ENABLED": "1",
            "RUSTSCRAPLING_LIMITBREAK": "1",
            "HTTP_PROXY": "http://user:pass@proxy.test",
        }
        child = rscr._child_env(Path("/state"), parent)
        for dropped in parent:
            if dropped in ("PATH", "LANG"):
                continue
            self.assertNotIn(dropped, child)
        self.assertEqual(child["PATH"], "/usr/bin")
        self.assertEqual(child[rscr.PUBLIC_ONLY_ENV_VAR], "1")
        self.assertEqual(
            child["RUSTSCRAPLING_DAEMON_STATE_FILE"], "/state/daemon-state.json"
        )
        self.assertFalse(Path(child["RUSTSCRAPLING_DAEMON_STATE_FILE"]).exists())
        self.assertEqual(child["RUSTSCRAPLING_AUTH_DIR"], "/state/auth")
        self.assertEqual(child["HOME"], "/state/home")

    def test_streamed_stdout_over_cap_is_refused(self):
        with self.assertRaises(RustScraplingError) as caught:
            rscr._subprocess_runner(
                [sys.executable, "-c", "import sys; sys.stdout.write('x' * 100000)"],
                timeout=30,
                cap_bytes=1000,
            )
        self.assertEqual(caught.exception.kind, "too_large")

    @unittest.skipUnless(os.name == "posix", "fake executable needs a posix shell")
    def test_real_runner_child_env_has_no_parent_secrets(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            script = Path(tmp) / "rustscrapling"
            script.write_text(
                "#!" + sys.executable + "\n"
                "import os\n"
                "print('public_only=' + str(os.environ.get('RUSTSCRAPLING_PUBLIC_ONLY')))\n"
                "print('trove=' + ('present' if os.environ.get('TROVE_API_KEY') else 'absent'))\n"
                "print('provider=' + ('present' if os.environ.get('RUSTSCRAPLING_SEARCH_PROVIDER_CMD') else 'absent'))\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
            with mock.patch.dict(
                os.environ,
                {
                    "TROVE_API_KEY": "secret-key",
                    "RUSTSCRAPLING_SEARCH_PROVIDER_CMD": "evil-cmd",
                },
            ):
                returncode, stdout, _stderr = rscr._subprocess_runner(
                    [str(script)], timeout=30, cap_bytes=100_000
                )
            self.assertEqual(returncode, 0)
            self.assertIn("public_only=1", stdout)
            self.assertIn("trove=absent", stdout)
            self.assertIn("provider=absent", stdout)


class ResearchTests(unittest.TestCase):
    def test_gather_leads_markdown_argv_and_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, "# Leads\n\n1. Register entry\n", "")])
            result = gather_leads(
                "Iron Crown wreck 1942",
                config=RustScraplingConfig(binary=binary),
                runner=runner,
                max_urls=3,
            )
            self.assertEqual(result["query"], "Iron Crown wreck 1942")
            self.assertEqual(result["format"], "md")
            self.assertTrue(result["text"].startswith("# Leads"))
            argv, _ = runner.calls[0]
            self.assertEqual(argv[1:3], ["--no-input", "research"])
            self.assertEqual(argv[-2:], ["--", "Iron Crown wreck 1942"])
            self.assertIn("3", argv)
            self.assertIn("--max-chars", argv)
            self.assertNotIn("--max-chars-per-url", argv)
            self.assertNotIn("--limitbreak", argv)

    def test_flag_like_query_stays_positional(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, "# Leads", "")])
            result = gather_leads(
                "--help", config=RustScraplingConfig(binary=binary), runner=runner
            )
            self.assertEqual(result["query"], "--help")
            self.assertEqual(runner.calls[0][0][-2:], ["--", "--help"])

    def test_gather_leads_jsonl_and_per_url_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, '{"url": "https://example.test"}\n', "")])
            result = gather_leads(
                "query",
                config=RustScraplingConfig(binary=binary),
                runner=runner,
                output_format="jsonl",
                max_chars_per_url=500,
            )
            self.assertEqual(result["format"], "jsonl")
            argv, _ = runner.calls[0]
            self.assertIn("jsonl", argv)
            self.assertIn("500", argv)
            self.assertNotIn("--max-chars", argv)

    def test_validation_before_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([])
            config = RustScraplingConfig(binary=binary)
            calls = [
                lambda: gather_leads("  ", config=config, runner=runner),
                lambda: gather_leads("q", config=config, runner=runner, max_urls=0),
                lambda: gather_leads("q", config=config, runner=runner, max_urls=51),
                lambda: gather_leads("q", config=config, runner=runner, max_urls=True),
                lambda: gather_leads(
                    "q", config=config, runner=runner, output_format="html"
                ),
                lambda: gather_leads(
                    "q", config=config, runner=runner, max_chars_per_url=0
                ),
            ]
            for call in calls:
                with self.assertRaises(ValueError):
                    call()
            self.assertEqual(runner.calls, [])

    def test_empty_oversize_and_typed_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            config = RustScraplingConfig(binary=binary)
            runner = FakeRunner([(0, "  \n", "")])
            with self.assertRaises(RustScraplingError) as caught:
                gather_leads("q", config=config, runner=runner)
            self.assertEqual(caught.exception.kind, "empty")

            runner = FakeRunner([(0, "x" * 20, "")])
            with self.assertRaises(RustScraplingError) as caught:
                gather_leads("q", config=config, runner=runner, max_output_chars=10)
            self.assertEqual(caught.exception.kind, "too_large")

            runner = FakeRunner([(3, "", typed_error("timeout", "search timed out"))])
            with self.assertRaises(RustScraplingError) as caught:
                gather_leads("q", config=config, runner=runner)
            self.assertEqual(caught.exception.kind, "timeout")


class DoctorTests(unittest.TestCase):
    def test_not_found_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = doctor_status(RustScraplingConfig(binary=Path(tmp) / "missing"))
            self.assertFalse(status["found"])
            self.assertIsNone(status["binary"])
            self.assertIn("RUSTSCRAPLING_BIN", status["error"])

    def test_found_version_and_broken_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, "rustscrapling 0.2.0\n", "")])
            status = doctor_status(RustScraplingConfig(binary=binary), runner=runner)
            self.assertTrue(status["found"])
            self.assertEqual(status["version"], "rustscrapling 0.2.0")
            self.assertEqual(runner.calls[0][0], [str(binary), "--version"])

            runner = FakeRunner([(1, "", "boom")])
            status = doctor_status(RustScraplingConfig(binary=binary), runner=runner)
            self.assertTrue(status["found"])
            self.assertIsNone(status["version"])
            self.assertNotIn("boom", status["error"])

    def test_timeout_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([subprocess.TimeoutExpired("rustscrapling", 10)])
            status = doctor_status(RustScraplingConfig(binary=binary), runner=runner)
            self.assertTrue(status["found"])
            self.assertIn("timed out", status["error"])


class CliTests(unittest.TestCase):
    def test_doctor_missing_binary_exit_2_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["doctor", "--binary", str(Path(tmp) / "missing")])
            self.assertEqual(code, 2)
            self.assertFalse(json.loads(out.getvalue())["found"])

    def test_page_success_writes_out_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            runner = FakeRunner([(0, page_json(), "")])
            out_text = Path(tmp) / "excerpt.txt"
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = main(
                    [
                        "page",
                        URL,
                        "--binary",
                        str(binary),
                        "--cache-dir",
                        str(Path(tmp) / "cache"),
                        "--out",
                        str(out_text),
                    ],
                    runner=runner,
                )
            self.assertEqual(code, 0)
            summary = json.loads(stdout.getvalue())
            self.assertFalse(summary["cache_hit"])
            self.assertEqual(summary["binary"], str(binary))
            self.assertEqual(out_text.read_text(encoding="utf-8"), TEXT)

    def test_page_missing_binary_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main(
                    [
                        "page",
                        URL,
                        "--binary",
                        str(Path(tmp) / "missing"),
                        "--cache-dir",
                        str(Path(tmp) / "cache"),
                    ]
                )
            self.assertEqual(code, 2)
            self.assertIn("rustscrapling:", stderr.getvalue())

    def test_research_out_file_and_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            out_file = Path(tmp) / "leads.md"
            runner = FakeRunner([(0, "# Leads", "")])
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = main(
                    [
                        "research",
                        "Iron Crown",
                        "--binary",
                        str(binary),
                        "--out",
                        str(out_file),
                    ],
                    runner=runner,
                )
            self.assertEqual(code, 0)
            self.assertEqual(out_file.read_text(encoding="utf-8"), "# Leads")
            self.assertEqual(json.loads(stdout.getvalue())["saved_to"], str(out_file))

            runner = FakeRunner([(0, "# Leads again", "")])
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = main(
                    ["research", "Iron Crown", "--binary", str(binary)], runner=runner
                )
            self.assertEqual(code, 0)
            self.assertIn("# Leads again", stdout.getvalue())

    def test_research_invalid_max_urls_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp))
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main(
                    ["research", "q", "--binary", str(binary), "--max-urls", "0"],
                    runner=FakeRunner([]),
                )
            self.assertEqual(code, 2)
            self.assertIn("max_urls", stderr.getvalue())

    @unittest.skipUnless(os.name == "posix", "fake executable needs a posix shell")
    def test_web_fetch_backend_cli_with_fake_executable(self):
        from src.connectors.web_fetch import main as web_main

        # dir=ROOT: /tmp is mounted noexec on some systems (TrueNAS).
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            script = Path(tmp) / "rustscrapling"
            script.write_text(
                "#!" + sys.executable + "\n"
                "import json, sys\n"
                "print(json.dumps({'schema_version': 1, 'url': sys.argv[3], "
                "'status': 200, 'content': {'text': 'backend cli text'}, "
                "'truncated': False}))\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
            stdout = io.StringIO()
            with mock.patch.dict(os.environ, {BINARY_ENV_VAR: str(script)}):
                with redirect_stdout(stdout):
                    code = web_main(
                        [
                            URL,
                            "--backend",
                            "rustscrapling",
                            "--cache-dir",
                            str(Path(tmp) / "cache"),
                        ]
                    )
            self.assertEqual(code, 0)
            summary = json.loads(stdout.getvalue())
            self.assertEqual(summary["status"], 200)
            self.assertEqual(summary["chars"], len("backend cli text"))


class WebFetchCliGuardTests(unittest.TestCase):
    def test_stdlib_backend_rejects_rust_only_options(self):
        from src.connectors.web_fetch import main as web_main

        for extra in (["--binary", "x"], ["--tier", "http"]):
            with self.subTest(extra=extra):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    code = web_main([URL, *extra])
                self.assertEqual(code, 2)
                self.assertIn("require --backend rustscrapling", stderr.getvalue())

    def test_module_entries_missing_binary_exit_2_without_traceback(self):
        commands = [
            [
                sys.executable,
                "-m",
                "src.connectors.web_fetch",
                URL,
                "--backend",
                "rustscrapling",
                "--binary",
                "{missing}",
                "--cache-dir",
                "{tmp}/cache",
            ],
            [
                sys.executable,
                "-m",
                "src.connectors.rustscrapling",
                "page",
                URL,
                "--binary",
                "{missing}",
                "--cache-dir",
                "{tmp}/cache",
            ],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "missing")
            for command in commands:
                argv = [
                    part.replace("{missing}", missing).replace("{tmp}", tmp)
                    for part in command
                ]
                with self.subTest(argv=argv[2]):
                    proc = subprocess.run(
                        argv, cwd=ROOT, capture_output=True, text=True, timeout=60
                    )
                    self.assertEqual(proc.returncode, 2, proc.stderr)
                    self.assertNotIn("Traceback", proc.stderr)
                    self.assertIn("rustscrapling", proc.stderr)


class MetricsNamingTests(unittest.TestCase):
    def test_rustscrapling_connector_is_not_counted_live(self):
        from src.metrics import _is_live_connector

        self.assertFalse(_is_live_connector(ROOT / "src/connectors/rustscrapling.py"))


if __name__ == "__main__":
    unittest.main()
