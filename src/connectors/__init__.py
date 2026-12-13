"""Connectors to external archives and data providers.

Every connector is a manual-import tool, a clearly marked stub, a live
API client (``trove_client``, inert until ``TROVE_API_KEY`` is set),
``web_fetch``, the guarded stdlib web-page fetcher with a local cache and
HTML-to-text extraction, or ``rustscrapling``, the optional external
RustScrapling binary lane for JavaScript-rendered or blocked pages and
bounded research queries (inert until the operator installs the binary;
never a harness dependency). No connector invents archival results or
API responses.
"""
