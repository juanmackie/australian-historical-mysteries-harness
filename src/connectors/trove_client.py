"""Trove API v3 client: rate-limited, cached metadata search (P2, WS-B).

This module is the live Trove connector behind the quote verifier. It is
transport-only: it returns raw record dictionaries. It does not write
excerpts, hashes or durable source rows. :mod:`src.quote_verifier` and
:mod:`src.source_table` own the excerpt + SHA-256 + persistent URL record,
so the cache here is disposable metadata, never evidence.

API key
-------
The key comes from ``TROVE_API_KEY`` (the environment, else a local
``.env``; ``.env.example`` shows the name). It is sent only in the
``X-API-KEY`` header, never in a URL or query string, and never logged,
cached or put in an exception message.

Endpoint and pagination
-----------------------
:mod:`src.connectors.trove_stub` documents the older v2 plan
(``https://api.trove.nla.gov.au/v2/result?zone=newspaper``). The 200x plan
moves to v3, so this client uses ``https://api.trove.nla.gov.au/v3`` and
``GET {base}/newspapers/search`` for the newspaper category (other
categories use ``{base}/{category}/search``). Requests send ``q``,
``n`` (page size), ``s`` (start offset) and ``encoding=json``.

Pagination is tolerant of the response shapes seen in Trove metadata:
records come from a top-level ``records`` list, or from
``category[*].records`` (``article``/``work``/first list); the total from
``total`` or ``category[*].total``; and the next offset from ``nextStart``,
an integer ``next``, or the ``s`` parameter of a ``next`` URL. The exact
v3 shape is UNVERIFIED against the live API until a key is supplied; the
parser accepts these documented variants instead of guessing one.

Rate limit
----------
The NLA standard quota is 200 calls per minute. :class:`TokenBucket` is a
continuous-refill bucket at that rate with an injectable monotonic clock
and sleeper, so tests never sleep. Every HTTP attempt (including retries)
takes one token; cache hits take none.

Retries
-------
HTTP 429 and 5xx responses, and transport-level ``OSError`` failures, are
retried ``max_retries`` times with exponential backoff (1, 2, 4, ... s)
through the injected sleeper. Other 4xx responses raise :class:`TroveError`
with the status and are not retried.

Cache
-----
Raw response bodies are cached under ``cache/trove`` (gitignored) for at
most 30 days, the NLA metadata-caching limit. A body is stored
content-addressed as ``<sha256(body)>.json`` and a small per-request index
``index/<sha256(request)>.json`` maps a request to its body hash. The
index holds no headers and therefore no key. An entry older than 30 days
(body file mtime against the injected clock) is fetched again.
``TroveClient.cache_hits`` and ``cache_misses`` count lookups. This cache
is metadata, not evidence: the durable record is the excerpt, its hash
and the persistent article URL.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Mapping

from src.connectors.trove_stub import read_env_value

TROVE_API_BASE = "https://api.trove.nla.gov.au/v3"
DEFAULT_CACHE_DIR = Path("cache/trove")
DEFAULT_MAX_REQUESTS_PER_MINUTE = 200
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_RETRIES = 3

#: NLA terms allow caching metadata for up to 30 days.
CACHE_MAX_AGE_SECONDS = 30 * 24 * 60 * 60

#: Base delay for exponential backoff between retries, in seconds.
RETRY_BACKOFF_SECONDS = 1.0

#: Trove's maximum page size for search requests.
MAX_PAGE_SIZE = 100

Transport = Callable[
    [str, str, Mapping[str, str], Mapping[str, str]], tuple[int, bytes]
]


class TroveError(RuntimeError):
    """A Trove request failed. Never contains the API key.

    ``status`` is the HTTP status when one was received, else ``None``.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class TroveConfig:
    """Settings for :class:`TroveClient`.

    ``api_key`` is hidden from ``repr`` so an accidental log of the config
    cannot leak it. A missing key is allowed at construction (an injected
    key may be used instead); :meth:`TroveClient.search` raises
    :class:`TroveError` when a live call is attempted without one.
    """

    api_key: str | None = field(default=None, repr=False)
    base_url: str = TROVE_API_BASE
    cache_dir: Path = DEFAULT_CACHE_DIR
    max_requests_per_minute: int = DEFAULT_MAX_REQUESTS_PER_MINUTE
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    max_pages: int = 1000

    @classmethod
    def from_env(
        cls, env_path: str | Path = ".env", **overrides: object
    ) -> "TroveConfig":
        """Build a config from ``TROVE_API_KEY`` without printing the key.

        The environment wins over ``env_path`` (see
        :func:`src.connectors.trove_stub.read_env_value`). A missing key
        leaves ``api_key`` as ``None``; the error comes only from a call.
        """
        key = read_env_value("TROVE_API_KEY", env_path)
        return cls(api_key=key, **overrides)  # type: ignore[arg-type]


class TokenBucket:
    """Continuous-refill token bucket, rate in tokens per minute.

    ``capacity`` defaults to one minute's burst (the rate). ``acquire``
    blocks through ``sleeper`` until a token is available. The sleeper
    must advance the clock: true for ``time.sleep`` with a monotonic
    clock, and for the fake clock/sleeper pairs used in tests. This class
    is not thread-safe; the harness writes one case at a time.
    """

    def __init__(
        self,
        rate_per_minute: float,
        *,
        capacity: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate_per_minute <= 0:
            raise ValueError("rate_per_minute must be positive")
        burst = float(rate_per_minute if capacity is None else capacity)
        if burst <= 0:
            raise ValueError("capacity must be positive")
        self.rate_per_second = float(rate_per_minute) / 60.0
        self.capacity = burst
        self._tokens = burst
        self._clock = clock
        self._sleeper = sleeper
        self._last = clock()

    def acquire(self, tokens: float = 1.0) -> None:
        """Take ``tokens`` from the bucket, sleeping until they exist."""
        if tokens <= 0 or tokens > self.capacity:
            raise ValueError("tokens must be in (0, capacity]")
        while True:
            now = self._clock()
            elapsed = max(now - self._last, 0.0)
            self._tokens = min(
                self.capacity, self._tokens + elapsed * self.rate_per_second
            )
            self._last = now
            if self._tokens >= tokens:
                self._tokens -= tokens
                return
            self._sleeper((tokens - self._tokens) / self.rate_per_second)


class _SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler that never forwards the API key cross-origin.

    urllib's default redirect handling copies request headers to the
    redirect target; strip ``X-API-KEY`` whenever the host changes.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        if urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(
            req.full_url
        ).netloc:
            for store in (new.headers, new.unredirected_hdrs):
                for key in [k for k in store if k.lower() == "x-api-key"]:
                    del store[key]
        return new


def _urllib_transport(
    method: str,
    url: str,
    headers: Mapping[str, str],
    params: Mapping[str, str],
    timeout: float,
) -> tuple[int, bytes]:
    """Default transport: one HTTP request through urllib.

    The API key travels only in ``headers``. Query parameters are encoded
    into the URL here, never the key.
    """
    if params:
        separator = "&" if urllib.parse.urlsplit(url).query else "?"
        url = f"{url}{separator}{urllib.parse.urlencode(sorted(params.items()))}"
    request = urllib.request.Request(url, headers=dict(headers), method=method)
    opener = urllib.request.build_opener(_SameOriginRedirectHandler())
    try:
        with opener.open(request, timeout=timeout) as response:
            return int(response.status), response.read()
    except urllib.error.HTTPError as error:
        return int(error.code), error.read()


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


def _extract_records(payload: Mapping[str, object]) -> list[dict]:
    """Records from a Trove search payload (see the module docstring)."""
    records: object = payload.get("records")
    if records is None:
        categories = payload.get("category")
        if isinstance(categories, list):
            for category in categories:
                if isinstance(category, dict) and category.get("records") is not None:
                    records = category.get("records")
                    break
    if isinstance(records, list):
        return [item for item in records if isinstance(item, dict)]
    if isinstance(records, dict):
        for key in ("article", "work", "result"):
            value = records.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        for value in records.values():
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []


def _extract_total(payload: Mapping[str, object]) -> int | None:
    total: object = payload.get("total")
    if total is None:
        categories = payload.get("category")
        if isinstance(categories, list):
            for category in categories:
                if isinstance(category, dict) and category.get("total") is not None:
                    total = category.get("total")
                    break
    try:
        return int(total)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_next_offset(payload: Mapping[str, object]) -> int | None:
    value: object = payload.get("nextStart")
    if value is None:
        value = payload.get("next")
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        if value.isdigit():
            return int(value)
        query = urllib.parse.parse_qsl(urllib.parse.urlsplit(value).query)
        for key, item in query:
            if key == "s" and item.isdigit():
                return int(item)
    return None


class TroveClient:
    """Search Trove metadata with a token bucket, retries and a 30-day cache.

    ``transport`` is injectable as ``(method, url, headers, params) ->
    (status, body)``; the default uses urllib. ``bucket``, ``clock`` and
    ``sleeper`` are injectable so tests are deterministic and never sleep.
    """

    def __init__(
        self,
        config: TroveConfig,
        transport: Transport | None = None,
        bucket: TokenBucket | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if int(config.max_pages) < 1:
            raise ValueError("max_pages must be >= 1")
        self.config = config
        self._clock = clock
        self._sleeper = sleeper
        if transport is None:
            timeout = config.timeout_seconds
            self._transport: Transport = (
                lambda method, url, headers, params: _urllib_transport(
                    method, url, headers, params, timeout
                )
            )
        else:
            self._transport = transport
        self._bucket = (
            bucket
            if bucket is not None
            else TokenBucket(
                config.max_requests_per_minute, clock=clock, sleeper=sleeper
            )
        )
        self.cache_hits = 0
        self.cache_misses = 0

    # -- public API -----------------------------------------------------

    def search(
        self,
        category: str,
        keyword: str,
        *,
        max_records: int | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[dict]:
        """Yield real Trove records for ``keyword`` in ``category``.

        ``category`` is the Trove zone path ("newspaper" maps to
        ``newspapers``). ``page_size`` is 1..100. ``max_records`` stops
        after that many records. A missing API key raises
        :class:`TroveError` immediately; no request is made.
        """
        if not str(self.config.api_key or "").strip():
            raise TroveError("TROVE_API_KEY not set")
        if not str(keyword).strip():
            raise ValueError("keyword is required")
        if not 1 <= int(page_size) <= MAX_PAGE_SIZE:
            raise ValueError(f"page_size must be 1..{MAX_PAGE_SIZE}")
        if max_records is not None and int(max_records) < 0:
            raise ValueError("max_records must be >= 0")
        return self._iterate(
            category,
            str(keyword),
            None if max_records is None else int(max_records),
            int(page_size),
        )

    # -- internals ------------------------------------------------------

    def _iterate(
        self,
        category: str,
        keyword: str,
        max_records: int | None,
        page_size: int,
    ) -> Iterator[dict]:
        if max_records == 0:
            return
        url = self._search_url(category)
        offset = 0
        yielded = 0
        pages = 0
        while True:
            if pages >= self.config.max_pages:
                raise TroveError(
                    f"Trove pagination exceeded max_pages={self.config.max_pages}"
                )
            pages += 1
            params = {
                "q": keyword,
                "n": str(page_size),
                "s": str(offset),
                "encoding": "json",
            }
            payload = self._request_json(url, params)
            records = _extract_records(payload)
            for record in records:
                if max_records is not None and yielded >= max_records:
                    return
                yield record
                yielded += 1
            if not records:
                return
            next_offset = _extract_next_offset(payload)
            if next_offset is not None:
                if next_offset <= offset:
                    return
                offset = next_offset
                continue
            offset += len(records)
            total = _extract_total(payload)
            if total is not None and offset >= total:
                return
            if len(records) < page_size:
                return

    def _search_url(self, category: str) -> str:
        zone = str(category).strip().lower() or "newspaper"
        if zone in ("newspaper", "newspapers"):
            zone = "newspapers"
        return f"{self.config.base_url.rstrip('/')}/{zone}/search"

    def _headers(self) -> dict[str, str]:
        return {
            "X-API-KEY": str(self.config.api_key or ""),
            "Accept": "application/json",
        }

    def _request_json(
        self, url: str, params: Mapping[str, str]
    ) -> Mapping[str, object]:
        # Parse before caching: an invalid 200 body must never be
        # stored (and a previously cached invalid body is evicted).
        body = self._fetch(url, params, store=False)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            self._cache_evict(url, params)
            raise TroveError("Trove API returned invalid JSON") from error
        if not isinstance(payload, dict):
            self._cache_evict(url, params)
            raise TroveError("Trove API returned an unexpected JSON value")
        self._cache_store(url, params, body)
        return payload

    def _fetch(
        self, url: str, params: Mapping[str, str], *, store: bool = True
    ) -> bytes:
        cached = self._cache_lookup(url, params)
        if cached is not None:
            self.cache_hits += 1
            return cached
        self.cache_misses += 1
        body = self._request_with_retries(url, params)
        if store:
            self._cache_store(url, params, body)
        return body

    def _request_with_retries(
        self, url: str, params: Mapping[str, str]
    ) -> bytes:
        attempt = 0
        while True:
            self._bucket.acquire()
            try:
                status, body = self._transport(
                    "GET", url, self._headers(), params
                )
            except OSError as error:
                if attempt >= self.config.max_retries:
                    raise TroveError(
                        "Trove request failed after "
                        f"{attempt + 1} attempts: {type(error).__name__}"
                    ) from error
                self._sleeper(RETRY_BACKOFF_SECONDS * (2**attempt))
                attempt += 1
                continue
            if status == 200:
                return body
            if status == 429 or status >= 500:
                if attempt >= self.config.max_retries:
                    raise TroveError(
                        "Trove API request failed with HTTP "
                        f"{status} after {attempt + 1} attempts",
                        status=status,
                    )
                self._sleeper(RETRY_BACKOFF_SECONDS * (2**attempt))
                attempt += 1
                continue
            raise TroveError(
                f"Trove API request failed with HTTP {status}", status=status
            )

    # -- cache ----------------------------------------------------------

    def _request_key(self, url: str, params: Mapping[str, str]) -> str:
        canonical = json.dumps(
            ["GET", url, sorted(params.items())],
            separators=(",", ":"),
            sort_keys=True,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _index_path(self, request_key: str) -> Path:
        return self.config.cache_dir / "index" / f"{request_key}.json"

    def _cache_lookup(
        self, url: str, params: Mapping[str, str]
    ) -> bytes | None:
        index_path = self._index_path(self._request_key(url, params))
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
            body_hash = str(index["body_sha256"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        body_path = self.config.cache_dir / f"{body_hash}.json"
        stored_at = index.get("stored_at")
        if isinstance(stored_at, bool) or not isinstance(stored_at, (int, float)):
            return None  # legacy index without stored_at: treat as expired
        if not math.isfinite(float(stored_at)):
            return None
        # stored_at comes from the same injected clock as the comparison,
        # so expiry works for monotonic and wall clocks alike (comparing
        # a monotonic clock against epoch file mtimes never expires).
        if self._clock() - float(stored_at) > CACHE_MAX_AGE_SECONDS:
            return None
        try:
            return body_path.read_bytes()
        except OSError:
            return None

    def _cache_store(
        self, url: str, params: Mapping[str, str], body: bytes
    ) -> None:
        body_hash = hashlib.sha256(body).hexdigest()
        _atomic_write(self.config.cache_dir / f"{body_hash}.json", body)
        index = {
            "body_sha256": body_hash,
            "url": url,
            "params": sorted(params.items()),
            "stored_at": self._clock(),
        }
        _atomic_write(
            self._index_path(self._request_key(url, params)),
            json.dumps(index, sort_keys=True).encode("utf-8"),
        )

    def _cache_evict(self, url: str, params: Mapping[str, str]) -> None:
        """Drop any cached entry for this request (best effort)."""
        index_path = self._index_path(self._request_key(url, params))
        body_hash = None
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
            body_hash = str(index.get("body_sha256") or "") or None
        except (OSError, ValueError, AttributeError):
            pass
        index_path.unlink(missing_ok=True)
        if body_hash:
            (self.config.cache_dir / f"{body_hash}.json").unlink(missing_ok=True)
