"""Tests for the Trove API v3 client (mock transport; no live network)."""

import json
import os
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.connectors.trove_client import (  # noqa: E402
    CACHE_MAX_AGE_SECONDS,
    _SameOriginRedirectHandler,
    TokenBucket,
    TroveClient,
    TroveConfig,
    TroveError,
)

KEY = "test-key-never-logged"


class FakeClock:
    """A monotonic clock the tests move by hand."""

    def __init__(self, now: float = 1_000.0) -> None:
        self.now = float(now)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += float(seconds)


class FakeSleeper:
    """Record sleeps and advance the fake clock instead of blocking."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.delays: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.delays.append(float(seconds))
        self.clock.advance(seconds)


class ScriptedTransport:
    """Return scripted ``(status, body)`` responses and record each call."""

    def __init__(self, responses) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, method, url, headers, params):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "params": dict(params),
            }
        )
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def json_body(payload) -> bytes:
    return json.dumps(payload).encode("utf-8")


def make_client(tmp, transport, *, clock=None, sleeper=None, key=KEY, retries=3):
    clock = clock if clock is not None else FakeClock()
    sleeper = sleeper if sleeper is not None else FakeSleeper(clock)
    config = TroveConfig(
        api_key=key,
        cache_dir=Path(tmp) / "cache",
        max_retries=retries,
    )
    return TroveClient(
        config,
        transport=transport,
        bucket=TokenBucket(60_000, clock=clock, sleeper=sleeper),
        clock=clock,
        sleeper=sleeper,
    )


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        config = TroveConfig()
        self.assertEqual(config.base_url, "https://api.trove.nla.gov.au/v3")
        self.assertEqual(config.cache_dir, Path("cache/trove"))
        self.assertEqual(config.max_requests_per_minute, 200)
        self.assertEqual(config.timeout_seconds, 30.0)
        self.assertEqual(config.max_retries, 3)

    def test_from_env_reads_key_without_repr_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("TROVE_API_KEY=secret-in-file\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"TROVE_API_KEY": ""}):
                config = TroveConfig.from_env(env_path=env)
            self.assertEqual(config.api_key, "secret-in-file")
            self.assertNotIn("secret-in-file", repr(config))


class SearchTests(unittest.TestCase):
    def test_search_returns_records_and_sends_key_in_header_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = json_body(
                {"total": 2, "records": [{"id": "a1"}, {"id": "a2"}]}
            )
            transport = ScriptedTransport([(200, body)])
            client = make_client(tmp, transport)

            records = list(client.search("newspaper", "Marrabool wreck"))

            self.assertEqual(records, [{"id": "a1"}, {"id": "a2"}])
            self.assertEqual(len(transport.calls), 1)
            call = transport.calls[0]
            self.assertEqual(call["method"], "GET")
            self.assertEqual(call["headers"]["X-API-KEY"], KEY)
            self.assertTrue(call["url"].endswith("/v3/newspapers/search"))
            self.assertNotIn(KEY, call["url"])
            self.assertNotIn(KEY, json.dumps(call["params"]))
            self.assertEqual(call["params"]["q"], "Marrabool wreck")
            self.assertEqual(client.cache_hits, 0)
            self.assertEqual(client.cache_misses, 1)

    def test_pagination_across_two_pages_concatenates(self):
        with tempfile.TemporaryDirectory() as tmp:
            page_one = {
                "total": 3,
                "records": [{"id": "a"}, {"id": "b"}],
                "nextStart": 2,
            }
            page_two = {"total": 3, "records": [{"id": "c"}]}
            transport = ScriptedTransport(
                [(200, json_body(page_one)), (200, json_body(page_two))]
            )
            client = make_client(tmp, transport)

            records = list(client.search("newspaper", "wreck", page_size=2))

            self.assertEqual([item["id"] for item in records], ["a", "b", "c"])
            self.assertEqual(len(transport.calls), 2)
            self.assertEqual(transport.calls[1]["params"]["s"], "2")

    def test_pagination_accepts_next_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            page_one = {
                "records": [{"id": "a"}],
                "next": "https://api.trove.nla.gov.au/v3/newspapers/search"
                "?q=wreck&s=1",
            }
            page_two = {"total": 2, "records": [{"id": "b"}]}
            transport = ScriptedTransport(
                [(200, json_body(page_one)), (200, json_body(page_two))]
            )
            client = make_client(tmp, transport)

            records = list(client.search("newspaper", "wreck", page_size=1))

            self.assertEqual([item["id"] for item in records], ["a", "b"])
            self.assertEqual(transport.calls[1]["params"]["s"], "1")

    def test_max_records_truncates(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = json_body(
                {"total": 3, "records": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}
            )
            transport = ScriptedTransport([(200, body)])
            client = make_client(tmp, transport)

            records = list(client.search("newspaper", "wreck", max_records=2))

            self.assertEqual([item["id"] for item in records], ["a", "b"])

    def test_429_is_retried_with_backoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            sleeper = FakeSleeper(clock)
            transport = ScriptedTransport(
                [(429, b""), (200, json_body({"records": [{"id": "a"}]}))]
            )
            client = make_client(
                tmp, transport, clock=clock, sleeper=sleeper
            )

            records = list(client.search("newspaper", "wreck"))

            self.assertEqual([item["id"] for item in records], ["a"])
            self.assertEqual(len(transport.calls), 2)
            self.assertEqual(sleeper.delays, [1.0])

    def test_retries_exhausted_raises_with_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            sleeper = FakeSleeper(clock)
            transport = ScriptedTransport([(500, b"")] * 4)
            client = make_client(
                tmp, transport, clock=clock, sleeper=sleeper, retries=3
            )

            with self.assertRaises(TroveError) as caught:
                list(client.search("newspaper", "wreck"))

            self.assertEqual(caught.exception.status, 500)
            self.assertEqual(len(transport.calls), 4)
            self.assertEqual(sleeper.delays, [1.0, 2.0, 4.0])

    def test_403_is_not_retried_and_does_not_leak_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            transport = ScriptedTransport([(403, b"forbidden")])
            client = make_client(tmp, transport)

            with self.assertRaises(TroveError) as caught:
                list(client.search("newspaper", "wreck"))

            self.assertEqual(caught.exception.status, 403)
            self.assertNotIn(KEY, str(caught.exception))
            self.assertEqual(len(transport.calls), 1)

    def test_default_clock_cache_expiry_fires(self):
        # Regression: expiry compares stored_at from the SAME clock
        # (default monotonic), not epoch file mtimes.
        with tempfile.TemporaryDirectory() as tmp:
            body = json_body({"records": [{"id": "a"}]})
            transport = ScriptedTransport([(200, body), (200, body)])
            config = TroveConfig(api_key=KEY, cache_dir=Path(tmp) / "cache")
            client = TroveClient(
                config,
                transport=transport,
                bucket=TokenBucket(60_000),
            )
            self.assertEqual(len(list(client.search("newspaper", "wreck"))), 1)
            index_files = list((Path(tmp) / "cache" / "index").glob("*.json"))
            self.assertEqual(len(index_files), 1)
            index = json.loads(index_files[0].read_text(encoding="utf-8"))
            index["stored_at"] = time.monotonic() - CACHE_MAX_AGE_SECONDS - 60
            index_files[0].write_text(json.dumps(index), encoding="utf-8")
            self.assertEqual(len(list(client.search("newspaper", "wreck"))), 1)
            self.assertEqual(len(transport.calls), 2)

    def test_redirect_strips_api_key_cross_origin(self):
        handler = _SameOriginRedirectHandler()
        req = urllib.request.Request(
            "https://api.trove.nla.gov.au/v3/newspapers/search",
            headers={"X-API-KEY": KEY},
        )
        cross = handler.redirect_request(
            req, None, 302, "Found", {}, "https://evil.example/x"
        )
        self.assertIsNotNone(cross)
        self.assertFalse(
            any(k.lower() == "x-api-key" for k in cross.headers), cross.headers
        )
        same = handler.redirect_request(
            req, None, 302, "Found", {}, "https://api.trove.nla.gov.au/v3/other"
        )
        self.assertTrue(
            any(k.lower() == "x-api-key" for k in same.headers), same.headers
        )

    def test_invalid_200_body_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = json_body({"records": [{"id": "a"}]})
            transport = ScriptedTransport([(200, b"<html>oops</html>"), (200, good)])
            client = make_client(tmp, transport)
            with self.assertRaises(TroveError):
                list(client.search("newspaper", "wreck"))
            self.assertEqual(list(client.search("newspaper", "wreck")), [{"id": "a"}])
            self.assertEqual(len(transport.calls), 2)

    def test_pagination_guard_bounds_unbounded_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = []

            def endless(method, url, headers, params):
                calls.append(params)
                return 200, json_body({"records": [{"id": "a"}, {"id": "b"}]})

            config = TroveConfig(
                api_key=KEY, cache_dir=Path(tmp) / "cache", max_pages=3
            )
            client = TroveClient(
                config, transport=endless, bucket=TokenBucket(60_000)
            )
            with self.assertRaises(TroveError) as caught:
                list(client.search("newspaper", "wreck", page_size=2))
            self.assertIn("max_pages", str(caught.exception))
            self.assertEqual(len(calls), 3)

    def test_total_infinity_does_not_crash_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            transport = ScriptedTransport(
                [(200, b'{"total": Infinity, "records": [{"id": "a"}]}')]
            )
            client = make_client(tmp, transport)
            self.assertEqual(
                list(client.search("newspaper", "wreck", max_records=1)),
                [{"id": "a"}],
            )

    def test_cache_hit_and_30_day_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock(time.time())
            sleeper = FakeSleeper(clock)
            body = json_body({"records": [{"id": "a"}]})
            transport = ScriptedTransport([(200, body), (200, body)])
            client = make_client(
                tmp, transport, clock=clock, sleeper=sleeper
            )

            first = list(client.search("newspaper", "wreck"))
            second = list(client.search("newspaper", "wreck"))
            self.assertEqual(first, second)
            self.assertEqual(len(transport.calls), 1)
            self.assertEqual(client.cache_hits, 1)
            self.assertEqual(client.cache_misses, 1)

            clock.advance(CACHE_MAX_AGE_SECONDS + 60)

            third = list(client.search("newspaper", "wreck"))
            self.assertEqual(third, first)
            self.assertEqual(len(transport.calls), 2)
            self.assertEqual(client.cache_misses, 2)

            fourth = list(client.search("newspaper", "wreck"))
            self.assertEqual(fourth, first)
            self.assertEqual(len(transport.calls), 2)
            self.assertEqual(client.cache_hits, 2)

    def test_missing_env_key_raises_on_search_without_transport_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("# no key here\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"TROVE_API_KEY": ""}):
                config = TroveConfig.from_env(
                    env_path=env, cache_dir=Path(tmp) / "cache"
                )
            transport = ScriptedTransport([])
            client = TroveClient(config, transport=transport)

            with self.assertRaisesRegex(TroveError, "TROVE_API_KEY not set"):
                client.search("newspaper", "wreck")

            self.assertEqual(transport.calls, [])


class TokenBucketTests(unittest.TestCase):
    def test_waits_after_burst_is_exhausted(self):
        clock = FakeClock(0.0)
        sleeper = FakeSleeper(clock)
        # 2 requests per minute = one token every 30 seconds.
        bucket = TokenBucket(2, capacity=1, clock=clock, sleeper=sleeper)

        bucket.acquire()
        self.assertEqual(sleeper.delays, [])

        bucket.acquire()
        self.assertEqual(len(sleeper.delays), 1)
        self.assertAlmostEqual(sleeper.delays[0], 30.0)

    def test_rejects_non_positive_rate(self):
        with self.assertRaises(ValueError):
            TokenBucket(0)


if __name__ == "__main__":
    unittest.main()
