"""Stateful session — persists active chat, history, and defaults across CLI invocations."""

from __future__ import annotations

import fcntl
import json
import os
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
DEFAULT_SESSION_DIR = Path.home() / ".local" / "state" / "cli-anything-gemini"
DEFAULT_SESSION_PATH = DEFAULT_SESSION_DIR / "session.json"
MAX_HISTORY = 200


@dataclass
class ActiveChat:
    cid: str = ""
    rid: str = ""
    rcid: str = ""
    model: str = "unspecified"

    @classmethod
    def empty(cls) -> "ActiveChat":
        return cls()

    def is_set(self) -> bool:
        return bool(self.cid)


@dataclass
class HistoryEntry:
    ts: str
    kind: str
    summary: str
    cid: str = ""
    rid: str = ""
    rcid: str = ""
    model: str = ""
    artifact_paths: list[str] = field(default_factory=list)


@dataclass
class SessionState:
    session_id: str
    schema_version: int
    created_at: str
    updated_at: str
    active_chat: ActiveChat
    output_dir: str
    default_model: str
    history: list[HistoryEntry] = field(default_factory=list)
    path: Path = field(default=DEFAULT_SESSION_PATH)

    @classmethod
    def new(
        cls,
        path: Path = DEFAULT_SESSION_PATH,
        output_dir: str | None = None,
        default_model: str = "unspecified",
    ) -> "SessionState":
        now = _now_iso()
        return cls(
            session_id=str(uuid.uuid4()),
            schema_version=SCHEMA_VERSION,
            created_at=now,
            updated_at=now,
            active_chat=ActiveChat.empty(),
            output_dir=output_dir or str(Path.cwd() / "gemini-out"),
            default_model=default_model,
            history=[],
            path=path,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "schema_version": self.schema_version,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "active_chat": asdict(self.active_chat),
            "output_dir": self.output_dir,
            "default_model": self.default_model,
            "history": [asdict(h) for h in self.history],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], path: Path) -> "SessionState":
        return cls(
            session_id=data.get("session_id") or str(uuid.uuid4()),
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
            created_at=data.get("created_at") or _now_iso(),
            updated_at=data.get("updated_at") or _now_iso(),
            active_chat=ActiveChat(**(data.get("active_chat") or {})),
            output_dir=data.get("output_dir") or str(Path.cwd() / "gemini-out"),
            default_model=data.get("default_model") or "unspecified",
            history=[HistoryEntry(**h) for h in data.get("history") or []],
            path=path,
        )

    def append_history(self, entry: HistoryEntry) -> None:
        self.history.append(entry)
        if len(self.history) > MAX_HISTORY:
            self.history = self.history[-MAX_HISTORY:]
        self.updated_at = _now_iso()

    def update_chat(self, cid: str, rid: str = "", rcid: str = "", model: str = "") -> None:
        self.active_chat.cid = cid
        if rid:
            self.active_chat.rid = rid
        if rcid:
            self.active_chat.rcid = rcid
        if model:
            self.active_chat.model = model
        self.updated_at = _now_iso()

    def clear_chat(self) -> None:
        self.active_chat = ActiveChat.empty()
        self.updated_at = _now_iso()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _locked_save_json(path: Path, payload: dict[str, Any]) -> None:
    """Exclusive-locked save — matches HARNESS.md guide pattern.

    Open r+ if file exists else create; lock, truncate inside the lock, write, fsync.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "r+" if path.exists() else "w+"
    flags = os.O_RDWR | os.O_CREAT
    fd = os.open(path, flags, 0o600)
    try:
        with os.fdopen(fd, "r+", encoding="utf-8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                f.seek(0)
                f.truncate()
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except Exception:
        raise


def load_session(path: Path = DEFAULT_SESSION_PATH) -> SessionState:
    if not path.exists():
        state = SessionState.new(path=path)
        save_session(state)
        return state
    data = json.loads(path.read_text(encoding="utf-8"))
    return SessionState.from_dict(data, path)


def save_session(state: SessionState) -> None:
    state.updated_at = _now_iso()
    _locked_save_json(state.path, state.to_dict())


def reset_session(path: Path = DEFAULT_SESSION_PATH) -> SessionState:
    if path.exists():
        path.unlink()
    return load_session(path)
