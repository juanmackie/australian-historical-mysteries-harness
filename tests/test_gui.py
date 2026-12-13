"""Tests for the lightweight local web GUI."""

import json
import sys
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.gui import (  # noqa: E402
    DEFAULT_CASE,
    INDEX_HTML,
    _factory_fields,
    list_cases,
    load_results,
    make_server,
    map_file,
    resolve_case,
    run_action,
)
from src.triage import TriageResult  # noqa: E402


class CaseResolutionTests(unittest.TestCase):
    def test_valid_case_resolves(self):
        self.assertEqual(resolve_case(DEFAULT_CASE).name, DEFAULT_CASE)

    def test_traversal_and_unknown_names_are_rejected(self):
        for name in ("", ".", "..", ".git", "../README.md", "000-synthetic-test-case/../001-pilot-template", "nope"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    resolve_case(name)

    def test_case_list_flags_types_and_runnable(self):
        cases = {item["name"]: item for item in list_cases()}
        self.assertIn(DEFAULT_CASE, cases)
        self.assertIn("001-pilot-template", cases)
        self.assertEqual(cases[DEFAULT_CASE]["type"], "wreck-matching")
        self.assertTrue(cases[DEFAULT_CASE]["runnable"])
        self.assertEqual(cases["001-pilot-template"]["type"], "")
        self.assertFalse(cases["001-pilot-template"]["runnable"])
        self.assertTrue(cases[DEFAULT_CASE]["synthetic"])
        self.assertFalse(cases["001-pilot-template"]["synthetic"])


class FactoryBoardTests(unittest.TestCase):
    """The case list exposes read-only factory queue fields."""

    def test_factory_fields_excluded_synthetic_needs_human(self):
        # Exclusion wins over the synthetic-L4 exemption: an excluded
        # case needs a human decision whatever its synthetic flag.
        result = TriageResult(
            case_id="x-synth",
            priority=0.0,
            excluded=True,
            exclusion_reasons=("no_falsifier",),
            axes={"ethics_risk": 0.0},
            level=4,
        )
        fields = _factory_fields("x-synth", True, {"x-synth": result})
        self.assertTrue(fields["needs_human"])
        result = TriageResult(
            case_id="y-synth",
            priority=0.123456789,
            excluded=False,
            exclusion_reasons=(),
            axes={"ethics_risk": 0.0},
            level=4,
        )
        fields = _factory_fields("y-synth", True, {"y-synth": result})
        self.assertFalse(fields["needs_human"])
        self.assertEqual(fields["priority"], 0.123457)

    def test_factory_fields_for_representative_cases(self):
        cases = {item["name"]: item for item in list_cases()}
        # 000 is the finished synthetic fixture: L4 but no human needed.
        synthetic = cases[DEFAULT_CASE]
        self.assertEqual(synthetic["level"], 4)
        self.assertIsInstance(synthetic["priority"], float)
        self.assertFalse(synthetic["excluded"])
        self.assertFalse(synthetic["needs_human"])
        for name in ("001-pilot-template", "004-bass-strait-wreck-matching"):
            with self.subTest(name=name):
                item = cases[name]
                self.assertIsInstance(item["level"], int)
                self.assertIsInstance(item["priority"], float)
                self.assertIsInstance(item["excluded"], bool)
                self.assertIsInstance(item["needs_human"], bool)
                self.assertGreater(item["priority"], 0.0)
                self.assertFalse(item["excluded"])
                self.assertFalse(item["needs_human"])

    def test_unranked_case_gets_neutral_defaults(self):
        fields = _factory_fields("no-such-case", synthetic=False, ranked={})
        self.assertEqual(
            fields,
            {"priority": None, "excluded": False, "level": None, "needs_human": False},
        )


class ResultsTests(unittest.TestCase):
    def test_results_are_public_summaries(self):
        data = load_results(DEFAULT_CASE)
        self.assertEqual(len(data["ranked"]), 5)
        self.assertEqual(data["reconstruction"]["true_bearing_deg"], 253.5)
        self.assertIn("/api/map", data["map"])
        self.assertEqual(data["sources"], 6)
        self.assertTrue(data["synthetic"])
        self.assertNotIn("position_lat", json.dumps(data))

    def test_map_file_is_resolved_by_name(self):
        path = map_file(DEFAULT_CASE, "case000_map.svg")
        self.assertEqual(path.suffix, ".svg")
        with self.assertRaises(ValueError):
            map_file(DEFAULT_CASE, "../sources.csv")


class ActionTests(unittest.TestCase):
    def test_unknown_action_is_rejected(self):
        with self.assertRaises(ValueError):
            run_action("rm -rf", DEFAULT_CASE)

    def test_source_validation_runs(self):
        output, ok = run_action("validate-sources", DEFAULT_CASE)
        self.assertTrue(ok, output)
        self.assertIn("PASS", output)

    def test_case_without_type_reports_clearly(self):
        output, ok = run_action("run-case", "001-pilot-template")
        self.assertFalse(ok)
        self.assertIn("no runnable type", output)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.server = make_server(port=0)
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.05},  # fast shutdown() in tearDown
            daemon=True,
        )
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def test_index_is_served(self):
        with urlopen(self.base + "/", timeout=5) as response:
            body = response.read().decode("utf-8")
        self.assertEqual(response.status, 200)
        self.assertIn("Mystery Harness", body)
        self.assertIn("/api/run", body)

    def test_cases_and_results_endpoints(self):
        with urlopen(self.base + "/api/cases", timeout=5) as response:
            cases = json.loads(response.read())["cases"]
        self.assertTrue(any(item["name"] == DEFAULT_CASE for item in cases))
        with urlopen(self.base + "/api/results?case=" + DEFAULT_CASE, timeout=5) as response:
            results = json.loads(response.read())
        self.assertEqual(len(results["ranked"]), 5)

    def test_cases_endpoint_includes_factory_fields(self):
        with urlopen(self.base + "/api/cases", timeout=5) as response:
            cases = {item["name"]: item for item in json.loads(response.read())["cases"]}
        self.assertEqual(cases[DEFAULT_CASE]["level"], 4)
        self.assertIn("priority", cases[DEFAULT_CASE])
        self.assertIn("needs_human", cases[DEFAULT_CASE])

    def test_map_endpoint_serves_svg(self):
        with urlopen(
            self.base + f"/api/map?case={DEFAULT_CASE}&file=case000_map.svg", timeout=5
        ) as response:
            body = response.read().decode("utf-8")
            content_type = response.headers.get_content_type()
        self.assertEqual(content_type, "image/svg+xml")
        self.assertIn("<svg", body)

    def test_invalid_case_returns_400(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/results?case=../README.md", timeout=5)
        self.assertEqual(caught.exception.code, 400)


class TemplateTests(unittest.TestCase):
    def test_html_has_no_external_resources(self):
        self.assertNotIn("http://", INDEX_HTML)
        self.assertNotIn("https://", INDEX_HTML)
        self.assertIn("<!doctype html>", INDEX_HTML)

    def test_redesign_has_one_system_and_motion_guard(self):
        self.assertIn("The harness ledger", INDEX_HTML)
        self.assertIn("Why this score", INDEX_HTML)
        self.assertIn("prefers-reduced-motion", INDEX_HTML)
        self.assertIn(":focus-visible", INDEX_HTML)
        self.assertIn("skip", INDEX_HTML)
        self.assertIn("role=\"status\"", INDEX_HTML)
        self.assertNotIn("violet", INDEX_HTML.lower())

    def test_every_referenced_element_id_exists(self):
        import re
        referenced = set(re.findall(r"\$\('([a-z0-9-]+)'\)", INDEX_HTML))
        declared = set(re.findall(r'id="([a-z0-9-]+)"', INDEX_HTML))
        self.assertTrue(referenced)
        self.assertEqual(referenced - declared, set())


if __name__ == "__main__":
    unittest.main()
