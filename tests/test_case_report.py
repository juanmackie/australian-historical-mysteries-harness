"""Tests for the standalone HTML case report (``src.case_report``).

The report is a view of the case files. These tests guard the two properties
that make it safe to publish: every source row is reachable from its citation
anchor, and no case text can inject markup into the page.
"""

import contextlib
import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.case_report import (  # noqa: E402
    build_page,
    default_title,
    main,
    render_markdown,
)
from src.source_table import SOURCE_FIELDS  # noqa: E402

CASE_009 = ROOT / "cases" / "009-mahogany-ship"


def read_sources():
    with (CASE_009 / "sources.csv").open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_case(root, *, quote="A quoted record.", excerpt=None, config=None):
    case = Path(root) / "999-test-case"
    (case / "evidence").mkdir(parents=True, exist_ok=True)
    (case / "claim.md").write_text(
        "# Case 999 · Test case\n\nAsk one narrow question.\n", encoding="utf-8"
    )
    excerpt = quote if excerpt is None else excerpt
    (case / "evidence" / "note.txt").write_text(excerpt, encoding="utf-8", newline="\n")
    with (case / "sources.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=SOURCE_FIELDS)
        writer.writeheader()
        writer.writerow(
            {
                "source_id": "SRC-1",
                "case_id": "999-test-case",
                "date": "1900",
                "place": "Somewhere",
                "observer_or_publication": "An observer",
                "verbatim_quote": quote,
                "locator": "page 1",
                "archive_or_library": "An archive",
                "url_or_reference": "evidence/note.txt",
                "accessed_date": "2026-12-13",
                "file_hash_sha256": "",
                "reliability_notes": "test",
                "rights_or_access_notes": "test",
            }
        )
    if config is not None:
        (case / "case-config.json").write_text(config, encoding="utf-8")
    return case


class RealCaseReportTests(unittest.TestCase):
    def setUp(self):
        self.page = build_page(CASE_009)

    def test_every_source_row_has_an_anchor(self):
        rows = read_sources()
        self.assertGreaterEqual(len(rows), 3)
        for row in rows:
            source_id = row["source_id"]
            self.assertIn(f'id="src-{source_id}"', self.page)
            self.assertIn(f'href="#src-{source_id}"', self.page)

    def test_page_is_self_contained(self):
        for needle in ('src="http', "href=\"http", "<link rel=\"stylesheet\""):
            self.assertNotIn(needle, self.page)
        self.assertIn("<style>", self.page)

    def test_verbatim_quote_is_embedded_as_text(self):
        quote = read_sources()[0]["verbatim_quote"]
        self.assertIn(quote[:60], self.page)

    def test_rank_caveat_is_present(self):
        self.assertIn("not how strong the evidence is", self.page)

    def test_title_comes_from_the_claim_heading(self):
        self.assertEqual(default_title(CASE_009), "Case 009 · The Mahogany Ship")


class ControlSectionTests(unittest.TestCase):
    CONTROL = ROOT / "methodology" / "mahogany-locus-control.md"

    def test_control_is_rendered_and_labelled(self):
        page = build_page(CASE_009, controls=(self.CONTROL,))
        self.assertIn('id="control-mahogany-locus-control"', page)
        self.assertIn("It checks the method, and is not a case output.", page)
        self.assertIn("RESULT: both unit readings", page)

    def test_control_heading_is_not_duplicated_in_the_body(self):
        # The nav repeats the label by design; the section must carry the
        # heading once, as h2, and the file's own H1 must not render again.
        page = build_page(CASE_009, controls=(self.CONTROL,))
        self.assertEqual(page.count("<h2>Locus control: Case 009"), 1)
        self.assertNotIn("<h3>Locus control: Case 009", page)

    def test_missing_control_file_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = write_case(tmp)
            with contextlib.redirect_stderr(io.StringIO()):
                code = main([str(case), "--control", "no-such-control.md"])
        self.assertEqual(code, 2)


class EscapingTests(unittest.TestCase):
    def test_case_text_cannot_inject_markup(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = write_case(
                tmp,
                quote='Quote with <script>alert(1)</script> & "marks".',
            )
            page = build_page(case)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertIn("&amp;", page)

    def test_markdown_images_and_tags_are_escaped(self):
        rendered = render_markdown("A <img src=x onerror=alert(1)> line.")
        self.assertNotIn("<img", rendered)
        self.assertIn("&lt;img", rendered)


class MinimalCaseTests(unittest.TestCase):
    def test_case_without_optional_files_builds(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = write_case(tmp)  # no config, results, candidates or inputs
            page = build_page(case)
        self.assertIn("Sources (1)", page)
        self.assertIn("This case has no ranked output yet.", page)
        self.assertIn('id="src-SRC-1"', page)

    def test_cli_writes_the_default_output_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = write_case(tmp, config='{"type": "watching-briefs"}')
            with contextlib.redirect_stdout(io.StringIO()):
                code = main([str(case)])
            out = case / "results" / "case-report.html"
            self.assertEqual(code, 0)
            self.assertTrue(out.is_file())
            self.assertIn("Case 999", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
