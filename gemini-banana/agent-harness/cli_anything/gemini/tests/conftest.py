"""Shared fixtures."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture
def tmp_session_path(tmp_path: Path) -> Path:
    return tmp_path / "session.json"


@pytest.fixture
def clean_env(monkeypatch):
    """Strip cookie env vars so config resolution is deterministic."""
    for k in (
        "GEMINI_COOKIES_JSON",
        "GEMINI_COOKIE_SECURE_1PSID",
        "GEMINI_COOKIE_SECURE_1PSIDTS",
    ):
        monkeypatch.delenv(k, raising=False)
    yield
