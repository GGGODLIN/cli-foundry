"""Unit tests — no network, no real GeminiClient."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from cli_anything.gemini.core import config as config_mod
from cli_anything.gemini.core import image as image_mod
from cli_anything.gemini.core.session import (
    MAX_HISTORY,
    HistoryEntry,
    SessionState,
    _locked_save_json,
    load_session,
    reset_session,
    save_session,
)
from cli_anything.gemini.utils.cookies import (
    CookieError,
    fingerprint,
    load_cookies_with_meta,
    split_required,
)
from cli_anything.gemini.utils.json_envelope import (
    emit,
    envelope,
    error_envelope,
)


# ── 2.1 json_envelope ─────────────────────────────────────────────────


def test_envelope_shape():
    payload = envelope("x.y", {"a": 1})
    assert payload["ok"] is True
    assert payload["command"] == "x.y"
    assert payload["result"] == {"a": 1}
    assert payload["meta"] == {}


def test_error_envelope_retriable_flag():
    payload = error_envelope("x.y", "TimeoutError", "boom", retriable=True)
    assert payload["ok"] is False
    assert payload["error"]["type"] == "TimeoutError"
    assert payload["error"]["retriable"] is True


def test_emit_writes_single_json_line():
    buf = io.StringIO()
    emit(envelope("a.b", {"k": "v"}), stream=buf)
    raw = buf.getvalue()
    assert raw.endswith("\n")
    parsed = json.loads(raw)
    assert parsed["command"] == "a.b"
    assert parsed["result"]["k"] == "v"


# ── 2.2 utils.cookies ─────────────────────────────────────────────────


def _write(tmp_path: Path, payload) -> Path:
    p = tmp_path / "c.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


def test_parse_flat_dict(tmp_path: Path):
    p = _write(tmp_path, {"__Secure-1PSID": "AAA", "__Secure-1PSIDTS": "BBB"})
    cookies, meta = load_cookies_with_meta(p)
    assert cookies["__Secure-1PSID"] == "AAA"
    assert cookies["__Secure-1PSIDTS"] == "BBB"


def test_parse_cookies_list(tmp_path: Path):
    payload = [
        {"name": "__Secure-1PSID", "value": "VVV", "expirationDate": "1893456000"},
        {"name": "extra", "value": "E1"},
    ]
    p = _write(tmp_path, payload)
    cookies, meta = load_cookies_with_meta(p)
    assert cookies["__Secure-1PSID"] == "VVV"
    assert cookies["extra"] == "E1"
    assert meta["__Secure-1PSID"]["expires_epoch"] is not None


def test_parse_nested_cookies_dict(tmp_path: Path):
    p = _write(tmp_path, {"cookies": {"__Secure-1PSID": "P"}})
    cookies, _ = load_cookies_with_meta(p)
    assert cookies["__Secure-1PSID"] == "P"


def test_parse_nested_cookies_list(tmp_path: Path):
    p = _write(
        tmp_path,
        {"cookies": [{"name": "__Secure-1PSID", "value": "Z"}]},
    )
    cookies, _ = load_cookies_with_meta(p)
    assert cookies["__Secure-1PSID"] == "Z"


def test_split_required_separates_psid():
    psid, psidts, extras = split_required(
        {
            "__Secure-1PSID": "p",
            "__Secure-1PSIDTS": "t",
            "other": "o",
        }
    )
    assert psid == "p"
    assert psidts == "t"
    assert extras == {"other": "o"}


def test_fingerprint_redacts_value():
    fp = fingerprint("__Secure-1PSID", "abcdefghijklmnop")
    assert "abcdefghijklmnop" not in fp
    assert fp.endswith("(len=16)")
    short = fingerprint("x", "abc")
    assert "abc" not in short  # short values are masked completely


def test_unknown_shape_raises(tmp_path: Path):
    p = _write(tmp_path, 12345)
    with pytest.raises(CookieError):
        load_cookies_with_meta(p)


# ── 2.3 core.session ──────────────────────────────────────────────────


def test_new_session_creates_file(tmp_path: Path):
    state = load_session(tmp_path / "s.json")
    assert state.schema_version == 1
    assert (tmp_path / "s.json").exists()
    on_disk = json.loads((tmp_path / "s.json").read_text())
    assert on_disk["schema_version"] == 1
    assert on_disk["active_chat"]["cid"] == ""


def test_append_history_caps_max(tmp_path: Path):
    state = SessionState.new(path=tmp_path / "s.json")
    for i in range(MAX_HISTORY + 5):
        state.append_history(
            HistoryEntry(ts="x", kind="t", summary=f"#{i}")
        )
    assert len(state.history) == MAX_HISTORY
    # tail preserved
    assert state.history[-1].summary == f"#{MAX_HISTORY + 4}"


def test_locked_save_json_roundtrip(tmp_path: Path):
    target = tmp_path / "x.json"
    _locked_save_json(target, {"a": 1, "b": [2, 3]})
    assert json.loads(target.read_text()) == {"a": 1, "b": [2, 3]}
    # overwrite works under lock
    _locked_save_json(target, {"a": 2})
    assert json.loads(target.read_text()) == {"a": 2}


def test_reset_session_clears(tmp_path: Path):
    state = load_session(tmp_path / "s.json")
    state.update_chat("CID123", rid="R", model="basic_pro")
    state.append_history(HistoryEntry(ts="x", kind="chat.ask", summary="hi"))
    save_session(state)
    fresh = reset_session(tmp_path / "s.json")
    assert fresh.active_chat.cid == ""
    assert fresh.history == []


def test_update_chat_persists(tmp_path: Path):
    state = load_session(tmp_path / "s.json")
    state.update_chat("ABC", rid="R1", rcid="RC1", model="basic_flash")
    save_session(state)
    reloaded = load_session(tmp_path / "s.json")
    assert reloaded.active_chat.cid == "ABC"
    assert reloaded.active_chat.rcid == "RC1"
    assert reloaded.active_chat.model == "basic_flash"


# ── 2.4 core.image ────────────────────────────────────────────────────


def test_safe_slug_truncates():
    assert image_mod._safe_slug("hello world!!!") == "hello-world"
    long = "a" * 200
    assert len(image_mod._safe_slug(long)) <= 40


def test_safe_slug_unicode_strip():
    out = image_mod._safe_slug("hello — 世界")
    assert "—" not in out
    assert " " not in out
    assert out.startswith("hello")


# ── 2.5 core.config ───────────────────────────────────────────────────


def test_resolve_cookies_priority_flag_over_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GEMINI_COOKIE_SECURE_1PSID", "envvalue")
    flag_file = _write(tmp_path, {"__Secure-1PSID": "FILEVAL"})
    cfg = config_mod.build_config(cookies_json=str(flag_file))
    assert cfg.psid == "FILEVAL"
    assert cfg.cookies_source.startswith("file:")


def test_resolve_cookies_env_psid_fallback(monkeypatch, clean_env):
    monkeypatch.setenv("GEMINI_COOKIE_SECURE_1PSID", "ENVPSID")
    monkeypatch.setenv("GEMINI_COOKIE_SECURE_1PSIDTS", "ENVTS")
    cfg = config_mod.build_config()
    assert cfg.psid == "ENVPSID"
    assert cfg.psidts == "ENVTS"
    assert cfg.cookies_source.startswith("env:GEMINI_COOKIE_SECURE_1PSID")
