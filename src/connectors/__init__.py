"""Connectors to external archives and data providers.

Every connector is either a manual-import tool, a clearly marked stub,
or (``trove_client``) a live API client that stays inert until a
``TROVE_API_KEY`` is configured. No connector invents archival results
or API responses.
"""
