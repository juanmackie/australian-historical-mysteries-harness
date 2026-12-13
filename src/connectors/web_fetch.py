"""Stdlib web-page connector: fetch, cache and extract readable text (P2).

This is the harness's own website ingestion lane for register, newspaper and
government pages that are plain HTML or text. It replaces the ad-hoc agent
web fetches with one auditable path: validate the URL, fetch with a size cap
and retries, cache the raw body, extract readable text, and hand an excerpt
file to the existing SHA-256 + quote-verification pipeline. Stdlib only
(``urllib``, ``html.parser``, ``ipaddress``) in this module.

Default lane
------------
The harness default web lane is now the vendored RustScrapling binary
(:mod:`src.connectors.rustscrapling`): this module's CLI defaults to
``--backend rustscrapling`` and :func:`ingest_to_excerpt` defaults to
``retrieve_page`` there. ``get_page`` with ``transport=None`` remains
the stdlib urllib transport seam (used directly in tests and by any
caller passing its own transport); ``--backend stdlib`` selects it
explicitly on the CLI. Both lanes share the cache code below, with
RustScrapling bodies namespaced under ``cache/web/rustscrapling/``.

Transport
---------
``transport`` is injectable as ``(url, headers) -> (status, headers, body)``
so tests never touch the network. The default urllib transport follows
redirects, re-validating every redirect target with the SSRF guard, and
reports the final URL. An injected transport has no final-URL channel, so
its requested URL is reported as the final URL.

SSRF guard
----------
:func:`_validate_url` accepts only ``http``/``https``, requires a hostname,
and rejects embedded credentials, literal IP hosts that are private,
loopback, link-local, reserved, multicast or unspecified, ``localhost``,
``*.localhost`` and ``*.local``. Numeric IPv4 shorthand (``127.1``,
``0x7f000001``) is rejected too, because the OS resolver would expand it.
Redirect targets are checked again. DNS rebinding between the check and the
connection (TOCTOU) is explicitly OUT OF SCOPE in v1, as is any policy
against a public hostname that resolves to a private address.

Retries and rate limit
----------------------
HTTP 429, 5xx and transport-level ``OSError`` are retried ``max_retries``
times with 1, 2, 4, ... s backoff through an injectable sleeper. Other 4xx
(for example 403 bot walls) fail at once with :class:`WebFetchError` and
the status. There is no token bucket in v1: this is an interactive,
one-request-at-a-time research tool, not a bulk API client, so polite
backoff is enough.

Cache
-----
The raw body is stored content-addressed as ``<sha256(body)>.body`` under
``cache/web`` (gitignored) with a per-URL index
``index/<sha256(canonical url)>.json`` holding ``url``, ``final_url``,
``status``, ``content_type``, ``body_sha256`` and ``fetched_at``. There is
NO expiry: unlike Trove metadata (NLA terms, 30 days), this is a local copy
of a public page with no licence limit, and ``refresh=True`` (CLI
``--refresh``) re-fetches on demand. A page can change while cached; use
refresh when currency matters. Only successful (2xx) bodies are cached.

Two hashes
----------
``FetchedPage.sha256`` is the SHA-256 of the RAW body. The hash written to
``sources.csv`` must instead be the SHA-256 of the EXCERPT file, because
:mod:`src.quote_verifier` checks the quote against that file.
:func:`ingest_to_excerpt` returns the excerpt hash (via
:func:`src.source_table.sha256_file`) and never the raw-body hash.

Naming
------
The public entry points are ``get_page`` and ``ingest_to_excerpt``, not
``fetch*``/``search*``/``download*``: :mod:`src.metrics` counts a top-level
public function with those substrings as a "live connector", and this
module must not turn that honest 0 into a false 1 just by its naming.
"""

from __future__ import annotations

import argparse
import codecs
import hashlib
import ipaddress
import json
import os
import re
import socket
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Mapping

from src.source_table import sha256_file

DEFAULT_CACHE_DIR = Path("cache/web")
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_BYTES = 2_000_000
DEFAULT_MAX_RETRIES = 2
DEFAULT_ALLOWED_SCHEMES = ("https", "http")
USER_AGENT = "mystery-harness-web/1.0 (+local research; contact via repo)"
ACCEPT_HEADER = "text/html,application/xhtml+xml,text/plain;q=0.9"

#: Base delay for exponential backoff between retries, in seconds.
RETRY_BACKOFF_SECONDS = 1.0

#: Read size for the streaming size cap.
READ_CHUNK_BYTES = 64 * 1024

Transport = Callable[
    [str, Mapping[str, str]], tuple[int, Mapping[str, str], bytes]
]


class WebFetchError(RuntimeError):
    """A web page could not be fetched.

    ``status`` is the HTTP status when one was received, else ``None``.
    The message never contains credentials (URLs with credentials are
    rejected before any request).
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class WebFetchConfig:
    """Settings for the web connector.

    ``cache_dir`` is relative to the current directory by default.
    ``max_bytes`` caps one response body. ``user_agent`` identifies the
    harness politely; it carries no contact secret.
    """

    cache_dir: Path = DEFAULT_CACHE_DIR
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_bytes: int = DEFAULT_MAX_BYTES
    max_retries: int = DEFAULT_MAX_RETRIES
    user_agent: str = USER_AGENT
    allowed_schemes: tuple[str, ...] = DEFAULT_ALLOWED_SCHEMES

    def __post_init__(self) -> None:
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        if self.max_retries < 0:
            raise ValueError("max_retries must be >= 0")


@dataclass(frozen=True)
class FetchedPage:
    """One fetched (or cached) page.

    ``url`` is the final URL after redirects where the transport reports
    it, else the requested URL. ``sha256`` is the RAW body hash; the
    excerpt-file hash for ``sources.csv`` comes from
    :func:`ingest_to_excerpt`. ``from_cache_path`` is the cached body file
    on a cache hit, else ``None``.
    """

    url: str
    requested_url: str
    status: int
    content_type: str
    text: str
    sha256: str
    cache_hit: bool = False
    from_cache_path: Path | None = None


# -- URL guard ---------------------------------------------------------

def _validate_url(
    url: str, allowed_schemes: tuple[str, ...] = DEFAULT_ALLOWED_SCHEMES
) -> None:
    """Reject a URL that must not be requested. See the module docstring.

    Raises :class:`WebFetchError`. This is a v1 guard: it stops literal
    private addresses, local names and credential URLs, not DNS resolving
    a public name to a private address.
    """
    parts = urllib.parse.urlsplit(str(url))
    scheme = parts.scheme.lower()
    if scheme not in {item.lower() for item in allowed_schemes}:
        raise WebFetchError(
            f"unsupported URL scheme: {scheme or '(none)'}"
        )
    if parts.username is not None or parts.password is not None:
        raise WebFetchError("URL with embedded credentials is not allowed")
    host = parts.hostname
    if not host:
        raise WebFetchError("URL has no hostname")
    host = host.rstrip(".").lower()
    if (
        host == "localhost"
        or host.endswith(".localhost")
        or host.endswith(".local")
    ):
        raise WebFetchError(f"URL host is not allowed: {host}")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # Numeric IPv4 spellings ipaddress rejects but glibc resolves
        # (127.1, 0x7f000001, 127.0x0.0.1, octal octets): inet_aton
        # parses numeric forms only (no DNS), so a host it accepts is
        # an IP literal in disguise and must pass the same checks.
        try:
            packed = socket.inet_aton(host)
        except (OSError, UnicodeError):
            return  # ordinary hostname
        address = ipaddress.ip_address(packed)
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    ):
        raise WebFetchError(f"URL host is not allowed: {host}")


# -- transport ---------------------------------------------------------


def _read_capped(stream, max_bytes: int) -> bytes:
    """Read ``stream`` in chunks, raising once it exceeds ``max_bytes``."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = stream.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise WebFetchError(
                f"response too large (limit {max_bytes} bytes)"
            )
        chunks.append(chunk)
    return b"".join(chunks)


class _GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to URLs that pass the SSRF guard."""

    def __init__(
        self,
        allowed_schemes: tuple[str, ...] = DEFAULT_ALLOWED_SCHEMES,
    ) -> None:
        self.allowed_schemes = tuple(allowed_schemes)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl, self.allowed_schemes)
        return super().redirect_request(
            req, fp, code, msg, headers, newurl
        )


def _urllib_transport(
    url: str,
    headers: Mapping[str, str],
    timeout: float,
    max_bytes: int,
    allowed_schemes: tuple[str, ...] = DEFAULT_ALLOWED_SCHEMES,
) -> tuple[int, Mapping[str, str], bytes, str]:
    """Default transport: one GET through urllib, capped while reading.

    Returns ``(status, headers, body, final_url)``. HTTP error responses
    come back as their status with an empty body; the caller raises.
    """
    request = urllib.request.Request(url, headers=dict(headers))
    opener = urllib.request.build_opener(
        _GuardedRedirectHandler(allowed_schemes)
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            body = _read_capped(response, max_bytes)
            return (
                int(response.status),
                response.headers,
                body,
                response.geturl() or url,
            )
    except urllib.error.HTTPError as error:
        return int(error.code), error.headers, b"", error.geturl() or url


# -- cache -------------------------------------------------------------


def _atomic_write(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` through a temporary file and replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.name}.", delete=False
    )
    try:
        with handle:
            handle.write(data)
        os.replace(handle.name, path)
    except BaseException:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


def _canonical_url(url: str) -> str:
    """Lower-case scheme and host, drop the fragment, keep path and query."""
    parts = urllib.parse.urlsplit(str(url))
    path = parts.path or "/"
    return urllib.parse.urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, parts.query, "")
    )


def _request_key(url: str) -> str:
    """Cache key: SHA-256 of the canonical URL string."""
    return hashlib.sha256(_canonical_url(url).encode("utf-8")).hexdigest()


def _index_path(cache_dir: Path, url: str) -> Path:
    return cache_dir / "index" / f"{_request_key(url)}.json"


def _cache_lookup(
    config: WebFetchConfig, url: str
) -> tuple[bytes, Mapping[str, object], Path] | None:
    """Cached ``(body, index, body_path)`` for ``url``, or ``None``.

    No expiry is applied; see the module docstring. A corrupt index or a
    missing body file is a miss, never an error.
    """
    index_path = _index_path(config.cache_dir, url)
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
        body_hash = str(index["body_sha256"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(index, dict):
        return None
    body_path = config.cache_dir / f"{body_hash}.body"
    try:
        body = body_path.read_bytes()
    except OSError:
        return None
    if hashlib.sha256(body).hexdigest() != body_hash:
        return None  # corrupt/tampered body: treat as a cache miss
    return body, index, body_path


def _cache_store(
    config: WebFetchConfig,
    requested_url: str,
    final_url: str,
    status: int,
    content_type: str,
    body: bytes,
) -> None:
    """Store a successful body and its per-URL index entry."""
    body_hash = hashlib.sha256(body).hexdigest()
    _atomic_write(config.cache_dir / f"{body_hash}.body", body)
    index = {
        "url": _canonical_url(requested_url),
        "final_url": final_url,
        "status": status,
        "content_type": content_type,
        "body_sha256": body_hash,
        "fetched_at": time.time(),
    }
    _atomic_write(
        _index_path(config.cache_dir, requested_url),
        json.dumps(index, sort_keys=True).encode("utf-8"),
    )


# -- extraction --------------------------------------------------------


def _header(headers: Mapping[str, str] | None, name: str) -> str:
    """Case-insensitive header lookup for both dicts and email.Message."""
    if headers is None:
        return ""
    value = headers.get(name)  # type: ignore[union-attr]
    if value is not None:
        return str(value)
    for key, item in headers.items():
        if str(key).lower() == name.lower():
            return str(item)
    return ""


def _charset(content_type: str) -> str | None:
    for part in str(content_type or "").split(";")[1:]:
        key, _, value = part.partition("=")
        if key.strip().lower() == "charset":
            charset = value.strip().strip("\"'")
            if charset:
                return charset
    return None


def _decode(body: bytes, content_type: str) -> str:
    # BOMs first (UTF-16 pages decode to mojibake otherwise), then the
    # content-type charset, then a <meta charset> declaration sniffed
    # from the head of the document.
    # UTF-16 only when the BOM is followed by a UTF-16-encoded '<':
    # a stray FF FE prefix on an otherwise UTF-8 body is garbage bytes,
    # not a UTF-16 document (and must not swallow the real text).
    if body[:4] in (codecs.BOM_UTF16_LE + b"<\x00", codecs.BOM_UTF16_BE + b"\x00<"):
        return body.decode("utf-16", errors="replace")
    if body.startswith(codecs.BOM_UTF8):
        return body.decode("utf-8-sig", errors="replace")
    charset = _charset(content_type)
    if charset is None:
        match = re.search(
            rb"<meta[^>]+charset\s*=\s*['\"]?([a-zA-Z0-9._-]+)",
            body[:4096],
            re.IGNORECASE,
        )
        if match:
            charset = match.group(1).decode("ascii", errors="replace")
    try:
        return body.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


_HARD_SKIP_TAGS = frozenset({"script", "style", "noscript", "template"})
# Nav/header/footer/aside are chrome when properly closed, but an
# unclosed one must not swallow the rest of the page: their text is
# buffered and flushed at EOF if the tag was never closed.
_SOFT_SKIP_TAGS = frozenset({"nav", "footer", "header", "aside"})
_SKIP_TAGS = _HARD_SKIP_TAGS | _SOFT_SKIP_TAGS
_BLOCK_TAGS = frozenset(
    {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "br",
     "section", "article", "table", "ul", "ol", "blockquote", "pre", "hr"}
)


class _TextExtractor(HTMLParser):
    """Collect text, skipping chrome and breaking lines at block tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self._skipping: list[str] = []
        self._soft_skipping: list[str] = []
        self._soft_buffer: list[str] = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _HARD_SKIP_TAGS:
            self._skipping.append(tag)
        elif tag in _SOFT_SKIP_TAGS:
            self._soft_skipping.append(tag)
        elif not self._skipping and not self._soft_skipping and tag in _BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._skipping:
            # Recover from malformed nesting: close through the named tag.
            if tag in self._skipping:
                while self._skipping:
                    if self._skipping.pop() == tag:
                        break
            return
        if self._soft_skipping:
            if tag in self._soft_skipping:
                while self._soft_skipping:
                    if self._soft_skipping.pop() == tag:
                        break
                if not self._soft_skipping:
                    self._soft_buffer = []  # properly closed chrome: drop it
            return
        if tag in _BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_data(self, data):
        if self._skipping:
            return
        if self._soft_skipping:
            self._soft_buffer.append(data)
            return
        self.chunks.append(data)


def _tidy(raw: str) -> str:
    """Collapse whitespace per line, drop empty lines, join with newlines."""
    lines = []
    for line in raw.splitlines():
        cleaned = " ".join(line.split())
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def _looks_like_html(text: str) -> bool:
    head = text.lstrip()[:200].lower()
    return head.startswith(
        ("<!doctype html", "<html", "<head", "<body", "<p", "<div")
    )


def _html_to_text(html: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # malformed markup: keep what was collected
        pass
    if parser._soft_skipping:
        # Unclosed soft-skip tag: its buffered text is page content the
        # malformed markup would otherwise swallow — recover it.
        parser.chunks.extend(parser._soft_buffer)
    return _tidy("".join(parser.chunks))


def html_to_text(body: bytes, content_type: str = "") -> str:
    """Extract readable text from a response body; never raises.

    An HTML content type (or an HTML-looking body of unknown type) is
    parsed: script/style/nav/footer/header/aside and similar chrome are
    dropped, entities are decoded, and block tags become line breaks.
    ``text/plain`` and other text types are decoded as-is with the
    content-type charset (UTF-8, replacement on error, by default).
    """
    text = _decode(body, content_type)
    mime = (content_type or "").split(";")[0].strip().lower()
    if "html" in mime:
        return _html_to_text(text)
    if mime.startswith("text/"):
        return text
    if _looks_like_html(text):
        return _html_to_text(text)
    return text


# -- public API --------------------------------------------------------


def _request_with_retries(
    config: WebFetchConfig,
    transport: Callable[..., tuple],
    url: str,
    headers: Mapping[str, str],
    sleeper: Callable[[float], None],
) -> tuple[int, Mapping[str, str], bytes, str]:
    """One request with backoff on 429/5xx/OSError; 4xx fails at once."""
    attempt = 0
    while True:
        try:
            result = transport(url, headers)
        except OSError as error:
            if attempt >= config.max_retries:
                raise WebFetchError(
                    "web request failed after "
                    f"{attempt + 1} attempts: {type(error).__name__}"
                ) from error
            sleeper(RETRY_BACKOFF_SECONDS * (2**attempt))
            attempt += 1
            continue
        if len(result) == 4:
            status, response_headers, body, final_url = result
        else:
            status, response_headers, body = result
            final_url = url
        status = int(status)
        if 200 <= status < 300:
            body = bytes(body)
            if len(body) > config.max_bytes:
                raise WebFetchError(
                    f"response too large: {len(body)} bytes "
                    f"(limit {config.max_bytes})"
                )
            return status, response_headers, body, str(final_url or url)
        if status == 429 or status >= 500:
            if attempt >= config.max_retries:
                raise WebFetchError(
                    f"web request failed with HTTP {status} after "
                    f"{attempt + 1} attempts",
                    status=status,
                )
            sleeper(RETRY_BACKOFF_SECONDS * (2**attempt))
            attempt += 1
            continue
        raise WebFetchError(
            f"web request failed with HTTP {status}", status=status
        )


def get_page(
    url: str,
    *,
    refresh: bool = False,
    config: WebFetchConfig | None = None,
    transport: Transport | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> FetchedPage:
    """Fetch ``url`` (or read it from cache) and extract readable text.

    ``refresh=True`` ignores an existing cache entry. ``transport`` is
    injectable for tests; ``sleeper`` too, so backoff never blocks a test.
    Raises :class:`WebFetchError` on a rejected URL, a non-2xx status, an
    oversize body or an exhausted retry budget.
    """
    cfg = config or WebFetchConfig()
    _validate_url(url, cfg.allowed_schemes)

    if not refresh:
        cached = _cache_lookup(cfg, url)
        if cached is not None:
            body, index, body_path = cached
            raw_status = index.get("status")
            status = (
                raw_status
                if isinstance(raw_status, int)
                and not isinstance(raw_status, bool)
                else 200
            )
            raw_type = index.get("content_type")
            content_type = raw_type if isinstance(raw_type, str) else ""
            final_url = index.get("final_url")
            return FetchedPage(
                url=str(final_url or url),
                requested_url=url,
                status=status,
                content_type=content_type,
                text=html_to_text(body, content_type),
                sha256=hashlib.sha256(body).hexdigest(),
                cache_hit=True,
                from_cache_path=body_path,
            )

    sleep = time.sleep if sleeper is None else sleeper
    if transport is None:

        def default_transport(
            target: str, request_headers: Mapping[str, str]
        ) -> tuple:
            return _urllib_transport(
                target,
                request_headers,
                cfg.timeout_seconds,
                cfg.max_bytes,
                cfg.allowed_schemes,
            )

        transport_impl: Callable[..., tuple] = default_transport
    else:
        transport_impl = transport

    headers = {"User-Agent": cfg.user_agent, "Accept": ACCEPT_HEADER}
    status, response_headers, body, final_url = _request_with_retries(
        cfg, transport_impl, url, headers, sleep
    )
    content_type = _header(response_headers, "Content-Type")
    _cache_store(cfg, url, final_url, status, content_type, body)
    return FetchedPage(
        url=final_url,
        requested_url=url,
        status=status,
        content_type=content_type,
        text=html_to_text(body, content_type),
        sha256=hashlib.sha256(body).hexdigest(),
        cache_hit=False,
        from_cache_path=None,
    )


def ingest_to_excerpt(
    url: str,
    case_dir: str | Path,
    excerpt_relpath: str | Path,
    *,
    fetcher: Callable[[str], FetchedPage] | None = None,
) -> dict:
    """Fetch ``url`` and write its text as an excerpt inside ``case_dir``.

    ``excerpt_relpath`` must resolve inside ``case_dir`` (``..``, absolute
    paths and symlinks escaping it raise ``ValueError``). ``fetcher`` is
    injectable and defaults to the harness default lane,
    :func:`src.connectors.rustscrapling.retrieve_page` (vendored
    binary). Pass ``fetcher=get_page`` for the stdlib transport.

    Returns ``{"url", "sha256", "chars", "cache_hit"}``: ``url`` is the
    final page URL, ``sha256`` is the hash of the WRITTEN excerpt file (the
    value a ``sources.csv`` row needs for
    :func:`src.quote_verifier.verify_case_quotes`), ``chars`` the character
    count of the text. The raw-body hash in :class:`FetchedPage` is a
    different value and must not be used in ``sources.csv``.
    """
    if not str(excerpt_relpath).strip():
        raise ValueError("excerpt_relpath must be non-empty")
    base = Path(case_dir).resolve()
    target = (base / Path(excerpt_relpath)).resolve()
    if not target.is_relative_to(base) or target == base:
        raise ValueError(
            f"excerpt path escapes the case directory: {excerpt_relpath}"
        )
    if fetcher is None:
        # Local import: rustscrapling imports this module.
        from src.connectors.rustscrapling import retrieve_page

        fetcher = retrieve_page
    page = fetcher(url)
    if not 200 <= page.status < 300:
        raise WebFetchError(
            f"refusing to ingest HTTP {page.status} response from {url}"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page.text, encoding="utf-8")
    return {
        "url": page.url,
        "sha256": sha256_file(target),
        "chars": len(page.text),
        "cache_hit": page.cache_hit,
    }


# -- CLI ---------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """``python -m src.connectors.web_fetch <url> [options]``."""
    parser = argparse.ArgumentParser(
        prog="python -m src.connectors.web_fetch",
        description="Fetch a web page, extract its text and print a JSON "
        "summary.",
    )
    parser.add_argument("url", help="http(s) page URL")
    parser.add_argument(
        "--out", metavar="TEXTFILE", help="write the extracted text here"
    )
    parser.add_argument(
        "--refresh", action="store_true", help="ignore the cache"
    )
    parser.add_argument(
        "--cache-dir", metavar="DIR", help="cache directory (default "
        f"{DEFAULT_CACHE_DIR})"
    )
    parser.add_argument(
        "--backend",
        choices=("stdlib", "rustscrapling"),
        default="rustscrapling",
        help="page retrieval backend (default rustscrapling, the "
        "vendored binary; stdlib for the stdlib urllib lane, see "
        "src.connectors.rustscrapling)",
    )
    parser.add_argument(
        "--binary",
        metavar="PATH",
        help="rustscrapling executable (rustscrapling backend only)",
    )
    parser.add_argument(
        "--tier",
        choices=("auto", "http"),
        default=None,
        help="rustscrapling acquisition tier (default auto; "
        "rustscrapling backend only)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=None,
        metavar="SECONDS",
        help="per-request timeout (default 30 stdlib, 60 rustscrapling)",
    )
    args = parser.parse_args(argv)

    if args.backend == "stdlib" and (args.binary or args.tier):
        print(
            "web_fetch: --binary/--tier require --backend rustscrapling",
            file=sys.stderr,
        )
        return 2
    if args.timeout is not None and args.timeout <= 0:
        print("web_fetch: --timeout must be positive", file=sys.stderr)
        return 2

    config_kwargs: dict = {}
    if args.cache_dir:
        config_kwargs["cache_dir"] = Path(args.cache_dir)
    if args.timeout is not None:
        config_kwargs["timeout_seconds"] = float(args.timeout)
    config = WebFetchConfig(**config_kwargs)
    transport = None
    # Under `python -m src.connectors.web_fetch` this module is
    # __main__, while the lane imports src.connectors.web_fetch as a
    # second copy: lane exceptions are instances of that copy's
    # classes, not __main__'s. Catch both copies explicitly.
    lane_error_types: tuple[type[BaseException], ...] = ()
    if args.backend == "rustscrapling":
        # Local import: rustscrapling imports this module, so a
        # top-level import here would be circular.
        from src.connectors.rustscrapling import (
            RustScraplingConfig,
            RustScraplingError,
            rustscrapling_transport,
        )
        from src.connectors.web_fetch import (
            WebFetchError as _LaneWebFetchError,
        )

        lane_error_types = (RustScraplingError, _LaneWebFetchError)
        transport = rustscrapling_transport(
            RustScraplingConfig(
                binary=args.binary,
                tier=args.tier or "auto",
                timeout_seconds=(
                    float(args.timeout) if args.timeout is not None else 60.0
                ),
                max_chars=config.max_bytes,
            )
        )
        # Same namespace rule as rustscrapling.retrieve_page: lane
        # bodies never stand in for stdlib bodies in the shared cache.
        config = replace(
            config, cache_dir=Path(config.cache_dir) / "rustscrapling"
        )
    try:
        page = get_page(
            args.url, refresh=args.refresh, config=config, transport=transport
        )
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(page.text, encoding="utf-8")
    except (WebFetchError, ValueError, OSError, *lane_error_types) as error:
        print(f"web_fetch: {error}", file=sys.stderr)
        return 2

    summary = {
        "url": page.url,
        "status": page.status,
        "sha256": page.sha256,
        "chars": len(page.text),
        "cache_hit": page.cache_hit,
        "content_type": page.content_type,
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
