"""Tests for the stdlib web-fetch connector (fake transport; no network)."""

import io
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.connectors.web_fetch import (  # noqa: E402
    FetchedPage,
    WebFetchConfig,
    WebFetchError,
    _GuardedRedirectHandler,
    _read_capped,
    _validate_url,
    get_page,
    html_to_text,
    ingest_to_excerpt,
)
from src.quote_verifier import quote_matches  # noqa: E402
from src.source_table import sha256_file  # noqa: E402

HTML = (
    b"<!doctype html><html><head><style>.x{color:red}</style>"
    b"<script>var secret=1;</script></head><body>"
    b"<nav><a href='/'>Home</a></nav><header>Site head</header>"
    b"<p>Caf&#233; &amp; welcome</p>"
    b"<div>Second <b>bold</b> line</div>"
    b"<footer>Foot</footer><aside>Side</aside></body></html>"
)


class ScriptedTransport:
    """Return scripted responses and record each transport call."""

    def __init__(self, responses) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        if not self.responses:
            raise AssertionError(f"unexpected request to {url}")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class HtmlExtractionTests(unittest.TestCase):
    def test_html_extraction_strips_chrome_and_keeps_text(self):
        text = html_to_text(HTML, "text/html; charset=utf-8")
        self.assertIn("Café & welcome", text)
        self.assertIn("Second bold line", text)
        for dropped in (
            "secret",
            "color:red",
            "Home",
            "Site head",
            "Foot",
            "Side",
        ):
            self.assertNotIn(dropped, text)
        self.assertNotIn("<p>", text)
        self.assertNotIn("\n\n", text)

    def test_plain_text_is_decoded_not_parsed(self):
        self.assertEqual(
            html_to_text(b"a &amp; b", "text/plain; charset=utf-8"),
            "a &amp; b",
        )

    def test_unknown_type_that_looks_like_html_is_parsed(self):
        self.assertEqual(
            html_to_text(b"<html><body><p>Hello</p></body></html>", ""),
            "Hello",
        )

    def test_unclosed_nav_does_not_swallow_body(self):
        text = html_to_text(b"<html><body><nav>menu<p>Body text</p>", "text/html")
        self.assertIn("Body text", text)

    def test_meta_charset_and_utf16_bom_decode(self):
        latin = (
            b'<html><head><meta charset="windows-1252"></head>'
            b"<body><p>caf\xe9</p></body></html>"
        )
        self.assertIn("caf\u00e9", html_to_text(latin, ""))
        utf16 = "<html><body><p>ok</p></body></html>".encode("utf-16")
        self.assertIn("ok", html_to_text(utf16, "text/html"))

    def test_bad_bytes_never_raise(self):
        text = html_to_text(b"\xff\xfe<p>ok</p>", "text/html")
        self.assertIn("ok", text)

    def test_malformed_skip_nesting_does_not_hide_later_text(self):
        text = html_to_text(
            b"<nav><aside></nav></aside><p>After</p>", "text/html"
        )
        self.assertIn("After", text)


class CacheTests(unittest.TestCase):
    def test_cache_hit_avoids_transport_and_refresh_bypasses(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = WebFetchConfig(cache_dir=Path(tmp) / "cache")
            transport = ScriptedTransport(
                [(200, {"Content-Type": "text/html"}, HTML)]
            )
            url = "https://example.test/register"
            first = get_page(url, config=config, transport=transport)
            self.assertFalse(first.cache_hit)
            second = get_page(url, config=config, transport=transport)
            self.assertTrue(second.cache_hit)
            self.assertEqual(len(transport.calls), 1)
            self.assertEqual(first.sha256, second.sha256)
            self.assertEqual(first.text, second.text)
            self.assertIsNotNone(second.from_cache_path)
            self.assertTrue(second.from_cache_path.is_file())
            self.assertTrue(
                list((config.cache_dir / "index").glob("*.json"))
            )

            refresh_transport = ScriptedTransport(
                [(200, {"Content-Type": "text/html"}, HTML)]
            )
            third = get_page(
                url,
                refresh=True,
                config=config,
                transport=refresh_transport,
            )
            self.assertFalse(third.cache_hit)
            self.assertEqual(len(refresh_transport.calls), 1)

    def test_index_is_keyed_by_canonical_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = WebFetchConfig(cache_dir=Path(tmp) / "cache")
            transport = ScriptedTransport(
                [(200, {"Content-Type": "text/plain"}, b"one")]
            )
            get_page(
                "https://Example.test/page#section",
                config=config,
                transport=transport,
            )
            cached = get_page(
                "https://example.test/page",
                config=config,
                transport=transport,
            )
            self.assertTrue(cached.cache_hit)
            self.assertEqual(len(transport.calls), 1)


class SsrfGuardTests(unittest.TestCase):
    def test_private_and_local_targets_are_rejected_before_transport(self):
        bad = [
            "http://127.0.0.1/x",
            "http://10.0.0.5/",
            "http://192.168.0.1/",
            "http://169.254.1.1/",
            "http://0.0.0.0/",
            "http://[::1]/",
            "http://localhost/x",
            "http://foo.localhost/x",
            "http://printer.local/x",
            "http://127.1/",
            "http://0x7f000001/",
            "http://127.0x0.0.1/",
            "http://10.0x0.0.1/",
            "http://0177.0.0.1/",
            "ftp://example.test/x",
            "http://user:pass@example.test/x",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            config = WebFetchConfig(cache_dir=Path(tmp) / "cache")
            for url in bad:
                transport = ScriptedTransport([])
                with self.subTest(url=url):
                    with self.assertRaises(WebFetchError):
                        get_page(url, config=config, transport=transport)
                    self.assertEqual(transport.calls, [])

    def test_public_urls_pass_the_guard(self):
        for url in ("https://example.test/a", "http://example.test/a?b=1"):
            _validate_url(url)


class SizeLimitTests(unittest.TestCase):
    def test_oversize_body_is_rejected_and_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = WebFetchConfig(
                cache_dir=Path(tmp) / "cache", max_bytes=10
            )
            transport = ScriptedTransport(
                [(200, {}, b"x" * 11), (200, {}, b"ok")]
            )
            url = "https://example.test/big"
            with self.assertRaises(WebFetchError):
                get_page(url, config=config, transport=transport)
            page = get_page(url, config=config, transport=transport)
            self.assertEqual(page.text, "ok")
            self.assertEqual(len(transport.calls), 2)

    def test_streaming_cap_stops_oversize_read(self):
        with self.assertRaises(WebFetchError):
            _read_capped(io.BytesIO(b"x" * 20), 10)
        self.assertEqual(_read_capped(io.BytesIO(b"x" * 10), 10), b"x" * 10)


class StatusAndRetryTests(unittest.TestCase):
    def test_403_raises_with_status_and_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = WebFetchConfig(cache_dir=Path(tmp) / "cache")
            transport = ScriptedTransport(
                [(403, {}, b"denied"), (200, {}, b"ok")]
            )
            url = "https://example.test/wall"
            with self.assertRaises(WebFetchError) as caught:
                get_page(url, config=config, transport=transport)
            self.assertEqual(caught.exception.status, 403)
            page = get_page(url, config=config, transport=transport)
            self.assertFalse(page.cache_hit)
            self.assertEqual(len(transport.calls), 2)

    def test_5xx_retries_with_exponential_backoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = WebFetchConfig(
                cache_dir=Path(tmp) / "cache", max_retries=2
            )
            transport = ScriptedTransport(
                [(500, {}, b""), (429, {}, b""), (200, {}, b"ok")]
            )
            delays: list[float] = []
            page = get_page(
                "https://example.test/flaky",
                config=config,
                transport=transport,
                sleeper=delays.append,
            )
            self.assertEqual(page.text, "ok")
            self.assertEqual(delays, [1.0, 2.0])
            self.assertEqual(len(transport.calls), 3)

    def test_3xx_from_transport_is_an_error(self):
        transport = ScriptedTransport([(302, {"Location": "/elsewhere"}, b"")])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(WebFetchError) as caught:
                get_page(
                    "https://example.test/moved",
                    config=WebFetchConfig(cache_dir=Path(tmp) / "cache"),
                    transport=transport,
                )
        self.assertEqual(caught.exception.status, 302)


class RedirectHandlerTests(unittest.TestCase):
    def test_redirect_target_is_revalidated(self):
        handler = _GuardedRedirectHandler()
        request = urllib.request.Request("https://example.test/start")
        for target in (
            "http://127.0.0.1/x",
            "http://10.0.0.5/",
            "http://localhost/x",
            "file:///etc/passwd",
        ):
            with self.subTest(target=target):
                with self.assertRaises(WebFetchError):
                    handler.redirect_request(
                        request, None, 302, "Found", {}, target
                    )

    def test_public_redirect_target_is_allowed(self):
        handler = _GuardedRedirectHandler()
        request = urllib.request.Request("https://example.test/start")
        new = handler.redirect_request(
            request, None, 302, "Found", {}, "https://example.org/next"
        )
        self.assertEqual(new.full_url, "https://example.org/next")


class IngestTests(unittest.TestCase):
    def test_ingest_writes_excerpt_matching_quote_verifier(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "case"
            case_dir.mkdir()
            transport = ScriptedTransport(
                [(200, {"Content-Type": "text/html"}, HTML)]
            )
            page = get_page(
                "https://example.test/register",
                config=WebFetchConfig(cache_dir=Path(tmp) / "cache"),
                transport=transport,
            )
            result = ingest_to_excerpt(
                "https://example.test/register",
                case_dir,
                "evidence/register.txt",
                fetcher=lambda url: page,
            )
            excerpt = case_dir / "evidence" / "register.txt"
            self.assertTrue(excerpt.is_file())
            self.assertEqual(result["sha256"], sha256_file(excerpt))
            # The row hash is the excerpt hash, not the raw-body hash.
            self.assertNotEqual(result["sha256"], page.sha256)
            self.assertEqual(result["chars"], len(page.text))
            self.assertEqual(result["url"], page.url)
            self.assertTrue(
                quote_matches(
                    "Café & welcome",
                    excerpt.read_text(encoding="utf-8"),
                )
            )

    def test_ingest_rejects_non_2xx_fetcher_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            case.mkdir()
            page = FetchedPage(
                url="https://example.test/x",
                requested_url="https://example.test/x",
                status=404,
                content_type="text/html",
                text="not found",
                sha256="0" * 64,
            )
            with self.assertRaises(WebFetchError):
                ingest_to_excerpt(
                    "https://example.test/x", case, "evidence/x.txt",
                    fetcher=lambda url: page,
                )
            self.assertFalse((case / "evidence" / "x.txt").exists())

    def test_ingest_rejects_empty_excerpt_relpath(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            case.mkdir()
            with self.assertRaises(ValueError):
                ingest_to_excerpt(
                    "https://example.test/x", case, "",
                    fetcher=lambda url: (_ for _ in ()).throw(AssertionError("must not fetch")),
                )

    def test_ingest_rejects_excerpt_outside_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "case"
            case_dir.mkdir()

            def must_not_fetch(url):
                raise AssertionError("fetcher called for an escaped path")

            for rel in ("../evil.txt", str(Path(tmp) / "evil.txt")):
                with self.subTest(rel=rel):
                    with self.assertRaises(ValueError):
                        ingest_to_excerpt(
                            "https://example.test/",
                            case_dir,
                            rel,
                            fetcher=must_not_fetch,
                        )
            self.assertFalse((Path(tmp) / "evil.txt").exists())


if __name__ == "__main__":
    unittest.main()
