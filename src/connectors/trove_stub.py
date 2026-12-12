"""Trove search planning and an API-ready stub.

Trove is the National Library of Australia's discovery service. This module
builds a documented search plan and checks for an API key, but it does not
call the live API and never returns invented results.

The live implementation is :mod:`src.connectors.trove_client` (Trove API v3,
rate-limited, cached, key in the ``X-API-KEY`` header only). ``search`` here
stays an explicit stub for callers that only need the plan or the credential
check.

Set ``TROVE_API_KEY`` in the environment or in a local ``.env`` file
(``.env.example`` shows the name). The key is never written to outputs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

TROVE_API_BASE = "https://api.trove.nla.gov.au/v2/result"
TROVE_API_DOCS = "https://trove.nla.gov.au/about/create-something/using-api"


class MissingCredentials(RuntimeError):
    """Raised when a live call is requested without a Trove API key."""


class LiveApiNotImplemented(NotImplementedError):
    """Raised because this MVP does not perform live Trove calls."""


def read_env_value(name: str, env_path: str | Path = ".env") -> str | None:
    """Read a variable from the environment, else from a simple .env file."""
    value = os.environ.get(name)
    if value:
        return value
    path = Path(env_path)
    if not path.is_file():
        return None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, item = line.split("=", 1)
        if key.strip() == name:
            return item.strip().strip('"').strip("'") or None
    return None


def trove_api_key(env_path: str | Path = ".env") -> str | None:
    return read_env_value("TROVE_API_KEY", env_path)


@dataclass(frozen=True)
class TroveQuery:
    """A planned Trove search.

    ``terms`` are search terms, not a claim about Trove syntax. ``state`` is an
    optional Australian state facet. Date limits are passed as API parameters
    in :meth:`params`; check the current API documentation before use.
    """

    terms: tuple[str, ...]
    zone: str = "newspaper"
    date_from: str | None = None
    date_to: str | None = None
    state: str | None = None
    category: str | None = None
    exact_phrase: bool = False

    def __post_init__(self) -> None:
        if not self.terms or not any(str(term).strip() for term in self.terms):
            raise ValueError("at least one search term is required")

    @property
    def q(self) -> str:
        parts = []
        for term in self.terms:
            cleaned = str(term).strip()
            if self.exact_phrase and " " in cleaned:
                parts.append(f'"{cleaned}"')
            else:
                parts.append(cleaned)
        return " ".join(parts)

    def params(self, count: int = 20) -> dict[str, str]:
        """Draft API parameters. Verify against the current Trove API docs."""
        values = {"q": self.q, "zone": self.zone, "n": str(count)}
        if self.date_from:
            values["from"] = self.date_from
        if self.date_to:
            values["to"] = self.date_to
        if self.state:
            values["l-state"] = self.state
        if self.category:
            values["category"] = self.category
        return values

    def url(self, count: int = 20) -> str:
        """A URL without the API key. Never log or commit a keyed URL."""
        return f"{TROVE_API_BASE}?{urlencode(self.params(count))}"

    def plan(self) -> str:
        lines = [
            "# Trove search plan",
            "",
            f"- Query: `{self.q}`",
            f"- Zone: `{self.zone}`",
            f"- Date range: `{self.date_from or 'open'}` to `{self.date_to or 'open'}`",
            f"- State facet: `{self.state or 'none'}`",
            f"- Category facet: `{self.category or 'none'}`",
            f"- Draft API parameters: `{self.params()}`",
            f"- API documentation: {TROVE_API_DOCS}",
            "",
            "## Procedure",
            "",
            "1. Run the query in the Trove web interface and record the total result count.",
            "2. For each relevant article, record the article id, title, newspaper, date,",
            "   page number, and the page URL in sources.csv.",
            "3. Read the page image, not only the OCR text. OCR errors are common.",
            "4. Quote verbatim only what is visible on the page image, and mark uncertain",
            "   readings as `[uncertain: ...]`.",
            "5. Save raw API responses under `cache/trove/` (gitignored), never in the",
            "   tracked tree.",
            "",
        ]
        return "\n".join(lines)


def search(query: TroveQuery, api_key: str | None = None, env_path: str | Path = ".env"):
    """Fail explicitly instead of pretending to search.

    A live implementation must handle pagination, rate limits, and the current
    API version. It must return real records or raise.
    """
    key = api_key or trove_api_key(env_path)
    if not key:
        raise MissingCredentials(
            "TROVE_API_KEY is not set. Copy .env.example to .env and add your key, "
            "or use TroveQuery.plan() for a manual search."
        )
    raise LiveApiNotImplemented(
        "Live Trove search is not implemented in this MVP. Use TroveQuery.plan() "
        "and record results manually in sources.csv. Do not fabricate Trove records."
    )
