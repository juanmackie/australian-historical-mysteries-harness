"""Connectors to external archives and data providers.

Every connector is a manual-import tool, a clearly marked stub, a live
API client (``trove_client``, inert until ``TROVE_API_KEY`` is set), or
``web_fetch``, the guarded stdlib web-page fetcher with a local cache and
HTML-to-text extraction. No connector invents archival results or API
responses.
"""
