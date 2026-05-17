"""Async lifecycle wrapper around gemini_webapi.GeminiClient.

Keeps Click handlers sync at the boundary by running each command's async body
inside `with_client(cfg, _do)` → `run_async(...)`.
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from cli_anything.gemini.core.config import RuntimeConfig


class BackendImportError(Exception):
    """Raised when gemini_webapi is not installed."""


class AuthMissing(Exception):
    """Raised when no PSID cookie was resolved."""


def _import_client():
    try:
        from gemini_webapi import GeminiClient  # type: ignore

        return GeminiClient
    except ImportError as exc:
        raise BackendImportError(
            "gemini_webapi is not installed. Run: pip install gemini-webapi"
        ) from exc


def run_async(coro: Awaitable[Any]) -> Any:
    return asyncio.run(coro)


async def with_client(cfg: RuntimeConfig, fn: Callable[[Any], Awaitable[Any]]) -> Any:
    if not cfg.auth_ready():
        raise AuthMissing(
            "No __Secure-1PSID cookie resolved. Provide --cookies-json, set "
            "$GEMINI_COOKIES_JSON, or set $GEMINI_COOKIE_SECURE_1PSID."
        )

    GeminiClient = _import_client()
    client = GeminiClient(
        secure_1psid=cfg.psid,
        secure_1psidts=cfg.psidts,
        proxy=cfg.proxy,
    )
    try:
        client.cookies = cfg.extras
    except Exception:
        pass

    await client.init(
        timeout=cfg.timeout,
        auto_close=False,
        auto_refresh=cfg.auto_refresh,
        verbose=cfg.verbose,
    )
    try:
        return await fn(client)
    finally:
        await client.close()
