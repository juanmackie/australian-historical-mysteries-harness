"""Optional RustScrapling backend: JS/blocked-page retrieval and research.

``rustscrapling`` (``rscr``, https://github.com/iiinno/RustScrapling,
BSD-3-Clause, v0.2.0 CLI contract) is a single-binary Rust web fetcher.
This module lets the harness use it for the two jobs the stdlib lane in
:mod:`src.connectors.web_fetch` cannot do well:

- retrieve a JavaScript-rendered or bot-walled page as readable text and
  hand it to the existing cache + excerpt + SHA-256 + quote-verification
  pipeline (:func:`retrieve_page`, :func:`retrieve_to_excerpt`), and
- run one bounded web research query and keep the cited output as a
  leads file (:func:`gather_leads`). Research output is never turned
  into ``sources.csv`` rows by this module: open each promising record
  itself, quote it verbatim and hash the excerpt, as the archivist
  prompt requires.

Optional, never required
------------------------
No binary is bundled or downloaded and there is no new Python
dependency. The stdlib connector stays the default lane and works
exactly as before when no binary is installed. Resolution order is the
``RUSTSCRAPLING_BIN`` environment variable, then ``rustscrapling``,
then ``rscr`` on ``PATH``. A missing binary is a clear error naming the
upstream installer; it never falls back silently and never invents a
result. Install (operator action, not done by the harness) with the
upstream one-line installer, optionally ``--no-browser`` for the
HTTP/PDF/MCP-only build.

Safety boundary (v1)
--------------------
Only two upstream subcommands are ever invoked: ``auto``/``get`` for
one page and ``research`` for one query, always with ``--no-input``.
Auth vaults, sessions, daemons, MCP serving, proxies, personas and
the robots-ignoring ``--limitbreak`` surface are deliberately not
exposed: this harness lane is for public pages a researcher could
open in a browser themselves. Destination safety therefore happens
inside the binary, before any request: every run sets
``RUSTSCRAPLING_PUBLIC_ONLY=1`` (upstream D-042: private/loopback
destinations refused on HTTP and browser tiers, proxies forced off,
no hand-off to a non-public-only daemon), points
``RUSTSCRAPLING_DAEMON_STATE_FILE`` at a nonexistent path inside a
per-run temporary state directory (so no running daemon, saved auth
grant, playbook or plugin store is ever reused), and runs with a
minimal allowlisted child environment (no ``TROVE_API_KEY``, vault
passphrases, search-provider commands or proxy URLs leak in).
URLs additionally pass the same SSRF guard as the stdlib lane before
the binary runs, and the final URL it reports is validated again.
DNS rebinding is out of scope in v1, exactly as in
:mod:`src.connectors.web_fetch`. Stdout/stderr are streamed through
byte caps while reading (the child is killed on overflow), plus the
binary's ``--max-chars`` and a post-parse size check, under a
subprocess timeout. Error messages carry only an allowlisted typed
error kind, its HTTP status when upstream supplied one, and a fixed
harness hint: upstream message/hint text and page content are never
shown, because either can carry private text.

Upstream JSON contract (v0.2.0): stdout is a ``schema_version: 1``
document with ``url``, ``status`` and ``content`` (``text`` /
``markdown`` / ``html``); failures exit non-zero with a typed JSON
error on stderr. Any other shape is refused rather than guessed.

Naming: public functions avoid ``fetch``/``search``/``download`` for
the same reason as :mod:`src.connectors.web_fetch`:
:mod:`src.metrics` reads those substrings as a live connector, and
this lane is inert when the binary is absent.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Mapping

from src.connectors.web_fetch import (
    FetchedPage,
    WebFetchConfig,
    WebFetchError,
    _validate_url,
    get_page,
    ingest_to_excerpt,
)

BINARY_ENV_VAR = "RUSTSCRAPLING_BIN"
BINARY_NAMES = ("rustscrapling", "rscr")
UPSTREAM_URL = "https://github.com/iiinno/RustScrapling"
ALLOWED_TIERS = ("auto", "http")
ALLOWED_RESEARCH_FORMATS = ("md", "jsonl")
DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_MAX_CHARS = 2_000_000
DEFAULT_MAX_RESEARCH_URLS = 8
MAX_RESEARCH_URLS = 50
DEFAULT_RESEARCH_OUTPUT_CHARS = 2_000_000

#: Grace added to the subprocess timeout beyond the binary's own
#: ``--timeout``, so the binary can report its typed timeout first.
RUNNER_GRACE_SECONDS = 15.0

#: Upstream switch (D-042) set on every child run: refuse private or
#: loopback destinations inside the binary, before any request.
PUBLIC_ONLY_ENV_VAR = "RUSTSCRAPLING_PUBLIC_ONLY"

#: Envelope allowance on top of a char cap when converting it to a
#: worst-case UTF-8 byte cap for streamed stdout (4 bytes per char).
OUTPUT_ENVELOPE_ALLOWANCE_BYTES = 1_048_576
DEFAULT_OUTPUT_CAP_BYTES = DEFAULT_MAX_CHARS * 4 + OUTPUT_ENVELOPE_ALLOWANCE_BYTES
_STDERR_CAP_BYTES = 1_048_576

#: Child-environment allowlist: locale/system keys plus, separately,
#: browser executable locations. Everything else (API keys, vault
#: passphrases, RUSTSCRAPLING_* provider/auth/proxy settings, proxy
#: URLs) is dropped.
_INHERITED_ENV_KEYS = (
    "PATH",
    "PATHEXT",
    "LANG",
    "LC_ALL",
    "TZ",
    "SystemRoot",
    "APPDATA",
    "LOCALAPPDATA",
    "TEMP",
    "TMP",
)
_BROWSER_PATH_ENV_KEYS = (
    "RUSTSCRAPLING_BROWSERS_PATH",
    "RUSTSCRAPLING_CHROME_PATH",
    "RUSTSCRAPLING_OBSCURA_PATH",
)

#: Typed upstream error kinds this lane will report, with fixed
#: harness hints. Upstream message/hint text is never interpolated
#: into an error: it can carry page or environment content.
_ERROR_HINTS = {
    "blocked": "the site refused automated retrieval; open it in a browser",
    "source_refused": "the site refused automated retrieval; open it in a browser",
    "timeout": "try again, or raise the timeout",
    "stage_timeout": "try again, or raise the timeout",
    "empty": "the page returned no readable content",
    "login_required": "this lane does not handle login pages; open it in a browser",
    "auth_required": "this lane does not handle login pages; open it in a browser",
    "invalid_arguments": "check the lane arguments",
    "invalid_request": "check the lane arguments",
    "io": "check local file and cache paths",
    "transport": "upstream could not reach the site; try again later",
    "fetch": "upstream could not reach the site; try again later",
    "unavailable": "upstream could not reach the site; try again later",
    "parse": "the response could not be parsed as a page",
    "unsupported": "the response could not be parsed as a page",
    "unsupported_content": "the response could not be parsed as a page",
    "render_failed": "the page could not be rendered; try the http tier",
    "internal": "upstream reported an internal failure; retry once",
    "runtime": "upstream reported an internal failure; retry once",
}
_GENERIC_ERROR_HINT = "inspect the upstream diagnostic (its text is not shown)"

#: ``(argv, timeout_seconds) -> (returncode, stdout, stderr)``.
#: Injectable so tests never need the binary or the network.
Runner = Callable[[list[str], float], tuple[int, str, str]]


class RustScraplingError(WebFetchError):
    """The RustScrapling lane could not produce a page or research output.

    ``kind`` is the binary's typed error kind where one was reported
    (``blocked``, ``timeout``, ``empty``, ...), else a harness kind
    such as ``not_found``, ``unparseable`` or ``refused_url``.
    """

    def __init__(
        self,
        message: str,
        kind: str = "error",
        status: int | None = None,
    ) -> None:
        super().__init__(message, status=status)
        self.kind = kind


@dataclass(frozen=True)
class RustScraplingConfig:
    """Settings for the RustScrapling lane.

    ``binary`` is an explicit executable path/name; when ``None`` the
    ``RUSTSCRAPLING_BIN`` environment variable, then ``PATH``, is used.
    ``tier`` is ``auto`` (HTTP escalating to a browser tier when the
    operator has one installed) or ``http`` (no browser). ``max_chars``
    is passed to the binary as ``--max-chars``; the byte cap that
    :func:`src.connectors.web_fetch.get_page` enforces separately
    still applies to whatever text is extracted.
    """

    binary: str | Path | None = None
    tier: str = "auto"
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_chars: int = DEFAULT_MAX_CHARS

    def __post_init__(self) -> None:
        if self.tier not in ALLOWED_TIERS:
            raise ValueError(f"tier must be one of {ALLOWED_TIERS}, got {self.tier!r}")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.max_chars <= 0:
            raise ValueError("max_chars must be positive")


# -- binary resolution and subprocess runner ---------------------------


def find_binary(
    explicit: str | Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> Path | None:
    """Resolve the ``rustscrapling``/``rscr`` executable, or ``None``.

    Order: ``explicit`` argument, ``RUSTSCRAPLING_BIN`` in ``env`` (the
    process environment by default), then ``rustscrapling`` and
    ``rscr`` on ``PATH``. An explicit value naming a missing file
    resolves to ``None`` so the caller fails with a clear error
    instead of a raw ``OSError`` from deep in ``subprocess``.
    """
    environ = os.environ if env is None else env
    candidate = explicit or environ.get(BINARY_ENV_VAR) or ""
    candidate = str(candidate).strip()
    if candidate:
        path = Path(candidate).expanduser()
        if path.is_file():
            return path.resolve()
        # A candidate containing a separator (``./rscr``, ``bin/rscr``)
        # names a location, never a PATH entry: ``Path`` strips a
        # leading ``./``, so a name-only check could silently launch a
        # different binary than the operator named.
        if "/" in candidate or "\\" in candidate:
            return None
        found = shutil.which(path.name)
        return Path(found).resolve() if found else None
    for name in BINARY_NAMES:
        found = shutil.which(name)
        if found:
            return Path(found).resolve()
    return None


def _require_binary(config: RustScraplingConfig) -> Path:
    binary = find_binary(config.binary)
    if binary is None:
        raise RustScraplingError(
            "rustscrapling binary not found: install it from "
            f"{UPSTREAM_URL} (or set {BINARY_ENV_VAR}); "
            "the stdlib lane in src.connectors.web_fetch remains available",
            kind="not_found",
        )
    return binary


def _default_browsers_path(environ: Mapping[str, str]) -> Path | None:
    """Operator's installed-browser directory, by platform, if any."""
    try:
        home = Path.home()
    except RuntimeError:
        return None
    if sys.platform.startswith("win"):
        base = environ.get("LOCALAPPDATA")
        return Path(base) / "rustscrapling" / "browsers" if base else None
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "rustscrapling" / "browsers"
    return home / ".local" / "share" / "rustscrapling" / "browsers"


def _child_env(
    state_dir: Path, environ: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Minimal environment for one binary run, isolated under ``state_dir``.

    Allowlist only: locale/system keys and browser executable
    locations are inherited; every other variable (API keys, vault
    passphrases, proxy URLs, search-provider and auth settings) is
    dropped. Upstream state (daemon file, auth store, plugins,
    playbooks, caches) is pointed at fresh per-run paths, so nothing
    saved by earlier operator runs is reused. The daemon state file
    deliberately does not exist: upstream treats a private state path
    as "no running daemon", which is the isolation its own tests use.
    """
    source = os.environ if environ is None else environ
    env = {k: source[k] for k in _INHERITED_ENV_KEYS if source.get(k)}
    for key in _BROWSER_PATH_ENV_KEYS:
        if source.get(key):
            env[key] = source[key]
    if "RUSTSCRAPLING_BROWSERS_PATH" not in env:
        installed = _default_browsers_path(source)
        if installed is not None and installed.is_dir():
            env["RUSTSCRAPLING_BROWSERS_PATH"] = str(installed)
    env.update(
        {
            PUBLIC_ONLY_ENV_VAR: "1",
            "RUSTSCRAPLING_DAEMON_STATE_FILE": str(state_dir / "daemon-state.json"),
            "RUSTSCRAPLING_AUTH_DIR": str(state_dir / "auth"),
            "RUSTSCRAPLING_STATE_DIR": str(state_dir / "state"),
            "RUSTSCRAPLING_PLUGIN_DIR": str(state_dir / "plugins"),
            "RUSTSCRAPLING_DISTILL_DIR": str(state_dir / "distill"),
            "RUSTSCRAPLING_ADAPTER_DIR": str(state_dir / "adapter"),
            "RUSTSCRAPLING_BRAIN_DIR": str(state_dir / "brain"),
            "HOME": str(state_dir / "home"),
            "XDG_STATE_HOME": str(state_dir / "xdg-state"),
            "XDG_CACHE_HOME": str(state_dir / "xdg-cache"),
            "XDG_CONFIG_HOME": str(state_dir / "xdg-config"),
            "XDG_DATA_HOME": str(state_dir / "xdg-data"),
            "TMPDIR": str(state_dir / "tmp"),
        }
    )
    return env


def _output_cap_bytes(char_cap: int) -> int:
    """Worst-case UTF-8 byte cap for a char-capped upstream output."""
    return char_cap * 4 + OUTPUT_ENVELOPE_ALLOWANCE_BYTES


def _subprocess_runner(
    argv: list[str], timeout: float, cap_bytes: int = DEFAULT_OUTPUT_CAP_BYTES
) -> tuple[int, str, str]:
    """Run ``argv`` without a shell, streaming under byte caps.

    Stdout and stderr are pumped through capped readers while the
    child runs; on overflow the child is killed, so a misbehaving or
    hostile binary cannot accumulate unbounded output in memory
    (``capture_output`` would only notice afterwards). The child gets
    the isolated environment from :func:`_child_env`.
    """
    with tempfile.TemporaryDirectory(prefix="mystery-harness-rustscrapling-") as tmp:
        state_dir = Path(tmp)
        (state_dir / "tmp").mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen(
            argv,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_child_env(state_dir),
        )
        overflow = threading.Event()
        chunks: dict[str, list[bytes]] = {"stdout": [], "stderr": []}

        def _pump(stream, cap: int, store: list[bytes]) -> None:
            total = 0
            try:
                while True:
                    data = stream.read(8192)
                    if not data:
                        break
                    total += len(data)
                    if total > cap:
                        overflow.set()
                        proc.kill()
                        break
                    store.append(data)
            except (OSError, ValueError):
                pass
            finally:
                try:
                    stream.close()
                except OSError:
                    pass

        threads = [
            threading.Thread(
                target=_pump,
                args=(proc.stdout, cap_bytes, chunks["stdout"]),
                daemon=True,
            ),
            threading.Thread(
                target=_pump,
                args=(proc.stderr, min(cap_bytes, _STDERR_CAP_BYTES), chunks["stderr"]),
                daemon=True,
            ),
        ]
        for thread in threads:
            thread.start()
        try:
            returncode = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            for thread in threads:
                thread.join(timeout=5)
            raise
        # Bounded joins: a grandchild (e.g. a browser helper) that
        # inherited the pipe must not hang the lane after the child
        # has exited. Daemon pump threads are left to end on EOF.
        for thread in threads:
            thread.join(timeout=5)
        if overflow.is_set():
            raise RustScraplingError(
                "rustscrapling output exceeded its byte cap; refusing oversized output",
                kind="too_large",
            )
        return (
            returncode,
            b"".join(chunks["stdout"]).decode("utf-8", errors="replace"),
            b"".join(chunks["stderr"]).decode("utf-8", errors="replace"),
        )


def _run(
    runner: Runner | None,
    argv: list[str],
    timeout_seconds: float,
    output_cap_bytes: int = DEFAULT_OUTPUT_CAP_BYTES,
) -> tuple[int, str, str]:
    """Invoke ``runner`` (default: subprocess), normalising failures.

    Injected runners keep the simple ``(argv, timeout)`` protocol;
    the default subprocess runner additionally receives the streamed
    output byte cap.
    """
    try:
        if runner is None:
            returncode, stdout, stderr = _subprocess_runner(
                argv, timeout_seconds, output_cap_bytes
            )
        else:
            returncode, stdout, stderr = runner(argv, timeout_seconds)
    except subprocess.TimeoutExpired as error:
        raise RustScraplingError(
            f"rustscrapling timed out after {timeout_seconds:g}s",
            kind="timeout",
        ) from error
    except OSError as error:
        raise RustScraplingError(
            f"rustscrapling could not be run: {type(error).__name__}",
            kind="not_found",
        ) from error
    return int(returncode), str(stdout or ""), str(stderr or "")


def _bounded(text: object, limit: int = 300) -> str:
    """One-line, length-capped rendering (doctor version string only)."""
    cleaned = " ".join(str(text or "").split())
    return cleaned[:limit]


def _typed_error(detail: Mapping[str, object], what: str) -> RustScraplingError:
    """Error from an upstream typed ``error`` object, text-free.

    Only an allowlisted kind, a sane HTTP status upstream supplied,
    and a fixed harness hint survive; upstream message/hint text can
    embed page or environment content and is never interpolated.
    """
    raw_kind = detail.get("kind")
    kind = (
        raw_kind if isinstance(raw_kind, str) and raw_kind in _ERROR_HINTS else "error"
    )
    raw_status = detail.get("status")
    status = (
        raw_status
        if isinstance(raw_status, int)
        and not isinstance(raw_status, bool)
        and 100 <= raw_status <= 599
        else None
    )
    return RustScraplingError(
        f"rustscrapling {what} failed [{kind}]: "
        f"{_ERROR_HINTS.get(kind, _GENERIC_ERROR_HINT)}",
        kind=kind,
        status=status,
    )


def _binary_error(
    returncode: int, stdout: str, stderr: str, what: str
) -> RustScraplingError:
    """Build an error from a non-zero exit, preferring typed JSON."""
    for source in (stderr, stdout):
        try:
            payload = json.loads(source.strip())
        except (ValueError, AttributeError):
            continue
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            return _typed_error(payload["error"], what)
    return RustScraplingError(
        f"rustscrapling {what} failed with exit {returncode} and no typed diagnostic",
        kind="error",
    )


# -- single-page retrieval --------------------------------------------


def _page_payload(
    stdout: str, requested_url: str, config: RustScraplingConfig
) -> tuple[int, dict[str, str], bytes, str]:
    """Parse one upstream JSON document into a transport result tuple."""
    try:
        payload = json.loads(stdout)
    except ValueError as error:
        raise RustScraplingError(
            "rustscrapling returned unparseable JSON for a page retrieval",
            kind="unparseable",
        ) from error
    if not isinstance(payload, dict):
        raise RustScraplingError(
            "rustscrapling returned a non-object JSON document",
            kind="unparseable",
        )
    # Strict envelope: a content-only or versionless document is not
    # evidence. Upstream auto/get documents always carry
    # schema_version 1, an integer status and the final URL (the
    # status-null shape is only the local-file `md` tier, which this
    # lane never invokes). Values are never echoed into messages.
    if payload.get("schema_version") != 1:
        raise RustScraplingError(
            "rustscrapling returned an unsupported document schema version",
            kind="unparseable",
        )
    if isinstance(payload.get("error"), dict):
        raise _typed_error(payload["error"], "page retrieval")
    if payload.get("truncated") is True:
        raise RustScraplingError(
            "rustscrapling truncated the page at the --max-chars cap; "
            "refusing an incomplete excerpt (raise max_chars to read it whole)",
            kind="truncated",
        )
    raw_status = payload.get("status")
    if isinstance(raw_status, bool) or not isinstance(raw_status, int):
        raise RustScraplingError(
            "rustscrapling returned no integer HTTP status for the page",
            kind="unparseable",
        )
    status = raw_status
    raw_url = payload.get("url")
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise RustScraplingError(
            "rustscrapling returned no final URL for the page",
            kind="unparseable",
        )
    final_url = raw_url.strip()
    try:
        _validate_url(final_url)
    except WebFetchError as error:
        raise RustScraplingError(
            f"refusing final URL reported by rustscrapling: {error}",
            kind="refused_url",
        ) from error
    content = payload.get("content") if isinstance(payload.get("content"), dict) else {}
    text: str | None = None
    content_type = "text/plain; charset=utf-8"
    for source, ctype in (
        (content.get("text"), "text/plain; charset=utf-8"),
        (content.get("markdown"), "text/plain; charset=utf-8"),
        (payload.get("text"), "text/plain; charset=utf-8"),
        (payload.get("markdown"), "text/plain; charset=utf-8"),
        (content.get("html"), "text/html; charset=utf-8"),
        (payload.get("html"), "text/html; charset=utf-8"),
    ):
        if isinstance(source, str) and source.strip():
            text = source
            content_type = ctype
            break
    if text is None:
        raise RustScraplingError(
            "rustscrapling returned no readable content for the page",
            kind="empty",
        )
    if len(text) > config.max_chars:
        raise RustScraplingError(
            f"rustscrapling content exceeds the {config.max_chars} char cap",
            kind="too_large",
        )
    return status, {"Content-Type": content_type}, text.encode("utf-8"), final_url


def rustscrapling_transport(
    config: RustScraplingConfig | None = None,
    *,
    runner: Runner | None = None,
) -> Callable[[str, Mapping[str, str]], tuple]:
    """Return a web_fetch transport backed by the rustscrapling binary.

    The transport speaks the :data:`src.connectors.web_fetch.Transport`
    shape, so :func:`src.connectors.web_fetch.get_page` keeps its
    URL guard, cache, size cap and retry policy. Request headers are
    not forwarded (the binary has no per-request header flag in this
    lane) and binary resolution is lazy, so a cached page is still
    served when the binary has been removed. The binary runs its own
    internal retries; this transport does not add another loop.
    """
    cfg = config or RustScraplingConfig()

    def _transport(url: str, headers: Mapping[str, str]) -> tuple:
        _validate_url(url)
        binary = _require_binary(cfg)
        # Upstream page subcommands are `auto` and `get`; the harness
        # tier name `http` maps to `get` (there is no `http` command).
        subcommand = "auto" if cfg.tier == "auto" else "get"
        argv = [
            str(binary),
            "--no-input",
            subcommand,
            url,
            "--format",
            "json",
            "--fields",
            "url,status,content,truncated",
            "--max-chars",
            str(cfg.max_chars),
            "--timeout",
            str(max(1, int(cfg.timeout_seconds))),
        ]
        returncode, stdout, stderr = _run(
            runner,
            argv,
            cfg.timeout_seconds + RUNNER_GRACE_SECONDS,
            output_cap_bytes=_output_cap_bytes(cfg.max_chars),
        )
        if returncode != 0:
            raise _binary_error(returncode, stdout, stderr, "page retrieval")
        return _page_payload(stdout, url, cfg)

    return _transport


def retrieve_page(
    url: str,
    *,
    refresh: bool = False,
    config: RustScraplingConfig | None = None,
    web_config: WebFetchConfig | None = None,
    runner: Runner | None = None,
) -> FetchedPage:
    """Retrieve one page through rustscrapling and the web_fetch pipeline.

    Cache, size cap and text extraction are exactly
    :func:`src.connectors.web_fetch.get_page` semantics; only the
    transport differs. The cache lives in a ``rustscrapling``
    sub-namespace of the configured cache directory, so stdlib and
    RustScrapling bodies for one URL never stand in for each other
    (the transport alone, used directly with ``get_page``, does not
    namespace). ``FetchedPage.sha256`` remains the raw-body
    hash of the extracted text the binary returned, so for a
    ``sources.csv`` row use :func:`retrieve_to_excerpt` (or
    :func:`src.connectors.web_fetch.ingest_to_excerpt`), which hashes
    the written excerpt file.
    """
    cfg = config or RustScraplingConfig()
    base_web = web_config or WebFetchConfig()
    namespaced = replace(base_web, cache_dir=Path(base_web.cache_dir) / "rustscrapling")
    return get_page(
        url,
        refresh=refresh,
        config=namespaced,
        transport=rustscrapling_transport(cfg, runner=runner),
    )


def retrieve_to_excerpt(
    url: str,
    case_dir: str | Path,
    excerpt_relpath: str | Path,
    *,
    refresh: bool = False,
    config: RustScraplingConfig | None = None,
    web_config: WebFetchConfig | None = None,
    runner: Runner | None = None,
) -> dict:
    """Retrieve ``url`` via rustscrapling and write it as a case excerpt.

    Thin wrapper over
    :func:`src.connectors.web_fetch.ingest_to_excerpt`; the returned
    ``sha256`` is the excerpt-file hash a ``sources.csv`` row needs.
    """
    cfg = config or RustScraplingConfig()
    return ingest_to_excerpt(
        url,
        case_dir,
        excerpt_relpath,
        fetcher=lambda target: retrieve_page(
            target, refresh=refresh, config=cfg, web_config=web_config, runner=runner
        ),
    )


# -- research gathering -----------------------------------------------


def gather_leads(
    query: str,
    *,
    config: RustScraplingConfig | None = None,
    runner: Runner | None = None,
    max_urls: int = DEFAULT_MAX_RESEARCH_URLS,
    output_format: str = "md",
    max_chars_per_url: int | None = None,
    max_output_chars: int = DEFAULT_RESEARCH_OUTPUT_CHARS,
) -> dict:
    """Run one bounded rustscrapling research query; return its output.

    Returns ``{"query", "format", "chars", "text"}``. The text is
    cited Markdown (or JSONL) leads material, not evidence: the
    caller still opens each record, quotes it verbatim and hashes the
    excerpt before any ``sources.csv`` row exists. Bounds are enforced
    before the binary runs (``max_urls`` 1..50) and after it returns
    (non-empty output, ``max_output_chars`` cap). Seed URLs, primary-
    source following and query expansion are deliberately not exposed
    in v1; pass the binary directly for those.
    """
    cleaned = " ".join(str(query or "").split())
    if not cleaned:
        raise ValueError("research query must be non-empty")
    if (
        isinstance(max_urls, bool)
        or not isinstance(max_urls, int)
        or not 1 <= max_urls <= MAX_RESEARCH_URLS
    ):
        raise ValueError(f"max_urls must be an int in 1..{MAX_RESEARCH_URLS}")
    if output_format not in ALLOWED_RESEARCH_FORMATS:
        raise ValueError(
            f"output_format must be one of {ALLOWED_RESEARCH_FORMATS}, got {output_format!r}"
        )
    if max_chars_per_url is not None and max_chars_per_url <= 0:
        raise ValueError("max_chars_per_url must be positive when given")
    if max_output_chars <= 0:
        raise ValueError("max_output_chars must be positive")
    cfg = config or RustScraplingConfig()
    binary = _require_binary(cfg)
    # Fixed options first, then `--`: a query such as `--help` is a
    # positional argument, never a flag the binary can act on.
    argv = [
        str(binary),
        "--no-input",
        "research",
        "--format",
        output_format,
        "--max-urls",
        str(max_urls),
        "--tier",
        cfg.tier,
        "--timeout",
        str(max(1, int(cfg.timeout_seconds))),
    ]
    if max_chars_per_url is not None:
        argv += ["--max-chars-per-url", str(int(max_chars_per_url))]
    if output_format == "md":
        argv += ["--max-chars", str(int(max_output_chars))]
    argv += ["--", cleaned]
    returncode, stdout, stderr = _run(
        runner,
        argv,
        cfg.timeout_seconds + RUNNER_GRACE_SECONDS,
        output_cap_bytes=_output_cap_bytes(max_output_chars),
    )
    if returncode != 0:
        raise _binary_error(returncode, stdout, stderr, "research")
    text = stdout.strip()
    if not text:
        raise RustScraplingError(
            "rustscrapling research returned no output", kind="empty"
        )
    if len(text) > max_output_chars:
        raise RustScraplingError(
            f"rustscrapling research output exceeds {max_output_chars} chars",
            kind="too_large",
        )
    return {
        "query": cleaned,
        "format": output_format,
        "chars": len(text),
        "text": text,
    }


def doctor_status(
    config: RustScraplingConfig | None = None,
    *,
    runner: Runner | None = None,
    env: Mapping[str, str] | None = None,
) -> dict:
    """Report whether a rustscrapling binary resolves and runs.

    Never raises for a missing or broken binary: the result is
    ``{"found", "binary", "version", "error"}`` for diagnostics.
    """
    cfg = config or RustScraplingConfig()
    binary = find_binary(cfg.binary, env=env)
    if binary is None:
        return {
            "found": False,
            "binary": None,
            "version": None,
            "error": (
                f"not found (checked {BINARY_ENV_VAR}, then "
                f"{', '.join(BINARY_NAMES)} on PATH); install from {UPSTREAM_URL}"
            ),
        }
    try:
        returncode, stdout, stderr = _run(runner, [str(binary), "--version"], 10.0)
    except RustScraplingError as error:
        return {
            "found": True,
            "binary": str(binary),
            "version": None,
            "error": str(error),
        }
    if returncode != 0:
        detail = _binary_error(returncode, stdout, stderr, "--version")
        return {
            "found": True,
            "binary": str(binary),
            "version": None,
            "error": str(detail),
        }
    version = _bounded(stdout.splitlines()[0] if stdout.strip() else "", 200) or None
    return {"found": True, "binary": str(binary), "version": version, "error": None}


# -- CLI ---------------------------------------------------------------


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--binary",
        metavar="PATH",
        help="rustscrapling executable (default: $RUSTSCRAPLING_BIN, then PATH)",
    )
    parser.add_argument(
        "--tier",
        choices=ALLOWED_TIERS,
        default="auto",
        help="acquisition tier (default auto)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=int(DEFAULT_TIMEOUT_SECONDS),
        metavar="SECONDS",
        help="per-run timeout budget passed to the binary",
    )


def _config_from(
    args: argparse.Namespace, max_chars: int = DEFAULT_MAX_CHARS
) -> RustScraplingConfig:
    return RustScraplingConfig(
        binary=args.binary,
        tier=args.tier,
        timeout_seconds=float(args.timeout),
        max_chars=max_chars,
    )


def main(argv: list[str] | None = None, *, runner: Runner | None = None) -> int:
    """``python -m src.connectors.rustscrapling {doctor|page|research} ...``."""
    parser = argparse.ArgumentParser(
        prog="python -m src.connectors.rustscrapling",
        description=(
            "Optional RustScrapling lane: retrieve one page, "
            "gather research leads, or check the binary."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="report binary resolution and version")
    _add_common(doctor)

    page = sub.add_parser(
        "page", help="retrieve one URL through the web_fetch cache/extraction pipeline"
    )
    page.add_argument("url", help="http(s) page URL")
    page.add_argument("--out", metavar="TEXTFILE", help="write the extracted text here")
    page.add_argument(
        "--refresh",
        action="store_true",
        help="ignore the cache (also needed when switching backends)",
    )
    page.add_argument(
        "--cache-dir",
        metavar="DIR",
        help=f"cache directory (default {WebFetchConfig().cache_dir})",
    )
    page.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_CHARS,
        metavar="N",
        help="byte/char caps for one page",
    )
    _add_common(page)

    research = sub.add_parser(
        "research", help="run one bounded research query and keep the cited output"
    )
    research.add_argument("query", help="research question / search terms")
    research.add_argument(
        "--out", metavar="FILE", help="write the output here instead of stdout"
    )
    research.add_argument(
        "--max-urls",
        type=int,
        default=DEFAULT_MAX_RESEARCH_URLS,
        help=f"unique URLs to gather (1..{MAX_RESEARCH_URLS})",
    )
    research.add_argument(
        "--format",
        choices=ALLOWED_RESEARCH_FORMATS,
        default="md",
        help="output format (default md)",
    )
    research.add_argument(
        "--max-chars-per-url",
        type=int,
        default=None,
        metavar="N",
        help="per-source character budget",
    )
    research.add_argument(
        "--max-output-chars",
        type=int,
        default=DEFAULT_RESEARCH_OUTPUT_CHARS,
        metavar="N",
        help="total output cap",
    )
    _add_common(research)

    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            status = doctor_status(_config_from(args), runner=runner)
            print(json.dumps(status, sort_keys=True))
            return 0 if status["found"] and status["version"] else 2
        if args.command == "page":
            web_config = WebFetchConfig(
                cache_dir=Path(args.cache_dir)
                if args.cache_dir
                else WebFetchConfig().cache_dir,
                max_bytes=args.max_bytes,
            )
            cfg = _config_from(args, max_chars=args.max_bytes)
            result = retrieve_page(
                args.url,
                refresh=args.refresh,
                config=cfg,
                web_config=web_config,
                runner=runner,
            )
            if args.out:
                out_path = Path(args.out)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(result.text, encoding="utf-8")
            binary = find_binary(cfg.binary)
            print(
                json.dumps(
                    {
                        "url": result.url,
                        "status": result.status,
                        "sha256": result.sha256,
                        "chars": len(result.text),
                        "cache_hit": result.cache_hit,
                        "content_type": result.content_type,
                        "binary": str(binary) if binary else None,
                    },
                    sort_keys=True,
                )
            )
            return 0
        if args.command == "research":
            cfg = _config_from(args)
            gathered = gather_leads(
                args.query,
                config=cfg,
                runner=runner,
                max_urls=args.max_urls,
                output_format=args.format,
                max_chars_per_url=args.max_chars_per_url,
                max_output_chars=args.max_output_chars,
            )
            if args.out:
                out_path = Path(args.out)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(gathered["text"], encoding="utf-8")
                print(
                    json.dumps(
                        {
                            "query": gathered["query"],
                            "format": gathered["format"],
                            "chars": gathered["chars"],
                            "saved_to": str(out_path),
                        },
                        sort_keys=True,
                    )
                )
            else:
                print(gathered["text"])
            return 0
    except (RustScraplingError, WebFetchError, ValueError, OSError) as error:
        print(f"rustscrapling: {error}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
