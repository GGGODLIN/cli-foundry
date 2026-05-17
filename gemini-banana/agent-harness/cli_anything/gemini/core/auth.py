"""Auth verification + exception translation."""

from __future__ import annotations

from cli_anything.gemini.core.config import RuntimeConfig
from cli_anything.gemini.utils.gemini_backend import run_async, with_client


def classify_exception(exc: BaseException) -> tuple[str, bool]:
    """Return (error_type, retriable) for a known gemini_webapi exception."""
    name = type(exc).__name__
    retriable_set = {"TimeoutError", "TemporarilyBlocked"}
    return name, name in retriable_set


def check_status(cfg: RuntimeConfig) -> dict:
    """Open a client, fetch account status diagnostics, close, return summary."""

    async def _do(client):
        try:
            result = await client.inspect_account_status()
        except AttributeError:
            result = {"summary": "inspect_account_status() not available on this client version"}
        return {
            "authenticated": True,
            "session_id": getattr(client, "session_id", None),
            "language": getattr(client, "language", None),
            "build_label": getattr(client, "build_label", None),
            "diagnostics": result,
        }

    return run_async(with_client(cfg, _do))
