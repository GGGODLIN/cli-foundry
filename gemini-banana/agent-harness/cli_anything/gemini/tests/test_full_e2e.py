"""E2E tests — CLI subprocess (no network) + live-cookie tests (gated)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


# ── _resolve_cli helper ───────────────────────────────────────────────


def _resolve_cli(name: str) -> list[str]:
    """Resolve installed CLI command; falls back to python -m for dev.

    Set env CLI_ANYTHING_FORCE_INSTALLED=1 to require the installed command.
    """
    force = os.environ.get("CLI_ANYTHING_FORCE_INSTALLED", "").strip() == "1"
    path = shutil.which(name)
    if path:
        print(f"[_resolve_cli] Using installed command: {path}")
        return [path]
    if force:
        raise RuntimeError(
            f"{name} not found in PATH. Install with: pip install -e ."
        )
    module = name.replace("cli-anything-", "cli_anything.") + "." + name.split("-")[-1] + "_cli"
    print(f"[_resolve_cli] Falling back to: {sys.executable} -m {module}")
    return [sys.executable, "-m", module]


CLI_NAME = "cli-anything-gemini"
LIVE = os.environ.get("GEMINI_LIVE_TESTS", "").strip() == "1"


# ── 3.1 CLI subprocess tests (no network) ─────────────────────────────


class TestCLISubprocess:
    CLI_BASE = _resolve_cli(CLI_NAME)

    def _run(self, args, check=True, env_extra=None):
        env = os.environ.copy()
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            self.CLI_BASE + args,
            capture_output=True,
            text=True,
            check=check,
            env=env,
        )

    def test_help_returncode_zero(self):
        result = self._run(["--help"])
        assert result.returncode == 0
        assert "cli-anything-gemini" in result.stdout

    def test_version_emits_version(self):
        result = self._run(["--version"])
        assert result.returncode == 0
        assert "0.1.0" in result.stdout or "version" in result.stdout.lower()

    def test_json_help_invariant(self):
        # --json placed before subcommand is accepted
        result = self._run(["--json", "--help"])
        assert result.returncode == 0

    def test_models_list_json_shape(self):
        result = self._run(["--json", "models", "list"])
        assert result.returncode == 0
        payload = json.loads(result.stdout)
        assert payload["ok"] is True
        assert payload["command"] == "models.list"
        rows = payload["result"]
        assert isinstance(rows, list)
        assert len(rows) >= 10
        first = rows[0]
        assert set(first.keys()) == {"name", "model_name", "advanced_only"}

    def test_session_info_no_cookies(self, tmp_path: Path):
        # Force a fresh session via --session-file so global state is clean
        sess = tmp_path / "session.json"
        result = self._run([
            "--json", "--session-file", str(sess),
            "session", "info",
        ])
        assert result.returncode == 0
        payload = json.loads(result.stdout)
        assert payload["ok"] is True
        assert payload["result"]["schema_version"] == 1

    def test_session_clear_resets(self, tmp_path: Path):
        sess = tmp_path / "session.json"
        first = self._run([
            "--json", "--session-file", str(sess),
            "session", "info",
        ])
        first_id = json.loads(first.stdout)["result"]["session_id"]

        clear = self._run([
            "--json", "--session-file", str(sess),
            "session", "clear",
        ])
        assert clear.returncode == 0
        clear_payload = json.loads(clear.stdout)
        assert clear_payload["result"]["cleared"] is True
        new_id = clear_payload["result"]["session_id"]
        assert new_id != first_id


# ── 3.2 Live API tests (gated GEMINI_LIVE_TESTS=1) ────────────────────


def _live_cookies_arg() -> list[str]:
    """Build --cookies-json or env-passthrough args for live tests."""
    path = os.environ.get("GEMINI_COOKIES_JSON")
    if path and Path(path).expanduser().exists():
        return ["--cookies-json", str(Path(path).expanduser())]
    # Fall back to env-var passthrough (already in env), so no flag needed.
    return []


@pytest.mark.skipif(not LIVE, reason="set GEMINI_LIVE_TESTS=1 to run live API tests")
class TestLiveImageGen:
    CLI_BASE = _resolve_cli(CLI_NAME)

    def test_image_generate_produces_png(self, tmp_path: Path):
        out_dir = tmp_path / "imgs"
        sess = tmp_path / "session.json"
        args = [
            *_live_cookies_arg(),
            "--json",
            "--session-file", str(sess),
            "image", "generate",
            "A friendly red panda surfing at sunset, cinematic",
            "--output-dir", str(out_dir),
            "--max-images", "1",
        ]
        result = subprocess.run(
            self.CLI_BASE + args,
            capture_output=True, text=True, env=os.environ.copy(),
        )
        print("STDOUT:", result.stdout[:2000])
        print("STDERR:", result.stderr[:2000])
        assert result.returncode == 0, result.stderr

        payload = json.loads(result.stdout)
        assert payload["ok"] is True
        assert payload["result"]["image_count"] >= 1
        img = payload["result"]["images"][0]
        path = Path(img["path"])
        assert path.exists()
        assert path.stat().st_size > 5_000

        with open(path, "rb") as f:
            magic = f.read(8)
        assert magic == b"\x89PNG\r\n\x1a\n", f"not a PNG: magic={magic!r}"

        print(f"\n  PNG saved: {path} ({path.stat().st_size:,} bytes)")


@pytest.mark.skipif(not LIVE, reason="set GEMINI_LIVE_TESTS=1 to run live API tests")
class TestLiveChat:
    CLI_BASE = _resolve_cli(CLI_NAME)

    def test_chat_ask_returns_text(self, tmp_path: Path):
        sess = tmp_path / "session.json"
        args = [
            *_live_cookies_arg(),
            "--json",
            "--session-file", str(sess),
            "chat", "ask",
            "Reply with exactly the words: cli-foundry ok",
        ]
        result = subprocess.run(
            self.CLI_BASE + args,
            capture_output=True, text=True, env=os.environ.copy(),
        )
        print("STDOUT:", result.stdout[:1000])
        print("STDERR:", result.stderr[:1000])
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["ok"] is True
        assert payload["result"]["text"], "empty text in response"
        cid = payload["result"]["cid"]
        assert cid

        info = subprocess.run(
            self.CLI_BASE + ["--json", "--session-file", str(sess), "session", "info"],
            capture_output=True, text=True,
        )
        info_payload = json.loads(info.stdout)
        assert info_payload["result"]["active_chat"]["cid"] == cid
