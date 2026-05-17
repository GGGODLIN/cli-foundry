"""Runtime configuration — resolves cookies, output dir, model defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from cli_anything.gemini.utils.cookies import (
    CookieError,
    load_cookies_with_meta,
    split_required,
)


DEFAULT_OUTPUT_DIRS = [
    Path.home() / "Pictures" / "gemini",
    Path.cwd() / "gemini-out",
]


@dataclass
class RuntimeConfig:
    psid: str | None = None
    psidts: str | None = None
    extras: dict[str, str] = field(default_factory=dict)
    cookies_meta: dict[str, dict] = field(default_factory=dict)
    cookies_source: str = "unset"
    proxy: str | None = None
    output_dir: Path = Path.cwd() / "gemini-out"
    default_model: str = "unspecified"
    timeout: float = 450
    auto_refresh: bool = True
    verbose: bool = False
    persist_cookies: bool = False

    def auth_ready(self) -> bool:
        return bool(self.psid)

    def fingerprint(self) -> dict[str, str]:
        from cli_anything.gemini.utils.cookies import fingerprint

        out = {}
        if self.psid:
            out["__Secure-1PSID"] = fingerprint("__Secure-1PSID", self.psid)
        if self.psidts:
            out["__Secure-1PSIDTS"] = fingerprint("__Secure-1PSIDTS", self.psidts)
        for k, v in self.extras.items():
            out[k] = fingerprint(k, v)
        return out


def _resolve_output_dir(override: str | None) -> Path:
    if override:
        path = Path(override).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path
    for candidate in DEFAULT_OUTPUT_DIRS:
        if candidate.exists():
            return candidate
    fallback = DEFAULT_OUTPUT_DIRS[-1]
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def _resolve_cookies(
    cookies_json: str | None,
) -> tuple[str | None, str | None, dict[str, str], dict[str, dict], str]:
    if cookies_json:
        path = Path(cookies_json).expanduser()
        cookies, meta = load_cookies_with_meta(path)
        psid, psidts, extras = split_required(cookies)
        return psid, psidts, extras, meta, f"file:{path}"

    env_path = os.environ.get("GEMINI_COOKIES_JSON")
    if env_path:
        path = Path(env_path).expanduser()
        cookies, meta = load_cookies_with_meta(path)
        psid, psidts, extras = split_required(cookies)
        return psid, psidts, extras, meta, f"env:GEMINI_COOKIES_JSON:{path}"

    psid = os.environ.get("GEMINI_COOKIE_SECURE_1PSID")
    psidts = os.environ.get("GEMINI_COOKIE_SECURE_1PSIDTS")
    if psid:
        return psid, psidts, {}, {}, "env:GEMINI_COOKIE_SECURE_1PSID*"

    default_path = Path.home() / ".config" / "cli-anything-gemini" / "cookies.json"
    if default_path.exists():
        cookies, meta = load_cookies_with_meta(default_path)
        psid, psidts, extras = split_required(cookies)
        return psid, psidts, extras, meta, f"file:{default_path}"

    return None, None, {}, {}, "unset"


def build_config(
    *,
    cookies_json: str | None = None,
    proxy: str | None = None,
    output_dir: str | None = None,
    default_model: str = "unspecified",
    timeout: float = 450,
    auto_refresh: bool = True,
    verbose: bool = False,
    persist_cookies: bool = False,
) -> RuntimeConfig:
    try:
        psid, psidts, extras, meta, source = _resolve_cookies(cookies_json)
    except CookieError:
        psid, psidts, extras, meta, source = None, None, {}, {}, "unset"
        raise
    return RuntimeConfig(
        psid=psid,
        psidts=psidts,
        extras=extras,
        cookies_meta=meta,
        cookies_source=source,
        proxy=proxy,
        output_dir=_resolve_output_dir(output_dir),
        default_model=default_model,
        timeout=timeout,
        auto_refresh=auto_refresh,
        verbose=verbose,
        persist_cookies=persist_cookies,
    )
