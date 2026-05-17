"""Cookie loading — supports the same 4 JSON shapes as the upstream cli.py
(Cookie-Editor export, EditThisCookie list, flat dict, nested dict)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any


class CookieError(Exception):
    """Raised when cookie loading fails."""


def _parse_expiry(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            return int(float(raw))
        except ValueError:
            pass
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return int(dt.timestamp())
        except ValueError:
            pass
        try:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return int(dt.timestamp())
        except Exception:
            return None
    return None


def load_cookies_with_meta(path: str | Path) -> tuple[dict[str, str], dict[str, dict]]:
    path = Path(path)
    if not path.exists():
        raise CookieError(f"Cookies file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CookieError(f"Cookies file is not valid JSON: {exc}") from exc

    cookies: dict[str, str] = {}
    meta: dict[str, dict] = {}

    def _upsert(name: Any, value: Any, expires_raw: Any = None) -> None:
        if not isinstance(name, str) or not name:
            return
        if not isinstance(value, str) or not value:
            return
        cookies[name] = value
        exp = _parse_expiry(expires_raw)
        meta[name] = {
            "expires_raw": expires_raw,
            "expires_epoch": exp,
            "expires_iso": (
                datetime.fromtimestamp(exp, tz=timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
                if exp is not None
                else None
            ),
        }

    def _handle_obj(item: dict) -> None:
        name = item.get("name")
        value = item.get("value")
        expires_raw = (
            item.get("expirationDate")
            or item.get("expires")
            or item.get("expiry")
            or item.get("expiresDate")
        )
        _upsert(name, value, expires_raw=expires_raw)

    if isinstance(data, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        for k, v in data.items():
            _upsert(k, v)
        return cookies, meta

    if isinstance(data, dict) and isinstance(data.get("cookies"), dict):
        inner = data["cookies"]
        if all(isinstance(v, str) for v in inner.values()):
            for k, v in inner.items():
                _upsert(k, v)
            return cookies, meta

    if isinstance(data, dict) and isinstance(data.get("cookies"), list):
        for item in data["cookies"]:
            if isinstance(item, dict):
                _handle_obj(item)
        if cookies:
            return cookies, meta

    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                _handle_obj(item)
        if cookies:
            return cookies, meta

    raise CookieError(
        "Cookies file format unsupported. Expected flat dict, "
        "{'cookies': {...}}, {'cookies': [...]}, or top-level list."
    )


def fingerprint(name: str, value: str) -> str:
    if len(value) <= 8:
        return f"{name}=…"
    return f"{name}=…{value[-4:]} (len={len(value)})"


def split_required(cookies: dict[str, str]) -> tuple[str | None, str | None, dict[str, str]]:
    """Pull the two cookies GeminiClient needs natively; return everything else as extras."""
    psid = cookies.get("__Secure-1PSID")
    psidts = cookies.get("__Secure-1PSIDTS")
    extras = {
        k: v for k, v in cookies.items() if k not in {"__Secure-1PSID", "__Secure-1PSIDTS"}
    }
    return psid, psidts, extras
