"""Chat operations — one-shot ask, resumable chat sessions, history listing."""

from __future__ import annotations

from typing import Any

from cli_anything.gemini.core.config import RuntimeConfig
from cli_anything.gemini.core.session import HistoryEntry, SessionState, save_session
from cli_anything.gemini.utils.gemini_backend import run_async, with_client


def _output_summary(output: Any) -> dict[str, Any]:
    text = getattr(output, "text", "") or ""
    metadata = list(getattr(output, "metadata", []) or [])
    cid = metadata[0] if len(metadata) >= 1 else ""
    rid = metadata[1] if len(metadata) >= 2 else ""
    rcid = metadata[2] if len(metadata) >= 3 else ""
    candidates_n = len(getattr(output, "candidates", []) or [])
    images = getattr(output, "images", []) or []
    return {
        "text": text,
        "cid": cid,
        "rid": rid,
        "rcid": rcid,
        "candidates": candidates_n,
        "image_count": len(images),
    }


def ask(
    cfg: RuntimeConfig,
    state: SessionState,
    prompt: str,
    *,
    model: str = "",
    files: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    model = model or state.default_model or "unspecified"

    async def _do(client):
        output = await client.generate_content(
            prompt, files=files or None, model=model
        )
        return output

    output = run_async(with_client(cfg, _do))
    summary = _output_summary(output)
    summary["model"] = model

    if not dry_run:
        state.update_chat(
            cid=summary["cid"],
            rid=summary["rid"],
            rcid=summary["rcid"],
            model=model,
        )
        state.append_history(
            HistoryEntry(
                ts=state.updated_at,
                kind="chat.ask",
                summary=prompt[:200],
                cid=summary["cid"],
                rid=summary["rid"],
                rcid=summary["rcid"],
                model=model,
            )
        )
        save_session(state)

    return summary


def reply(
    cfg: RuntimeConfig,
    state: SessionState,
    prompt: str,
    *,
    cid: str = "",
    model: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    cid = cid or state.active_chat.cid
    if not cid:
        raise ValueError(
            "No active chat. Run `chat ask` first, or pass --cid explicitly."
        )
    model = model or state.active_chat.model or state.default_model or "unspecified"

    async def _do(client):
        latest = None
        try:
            latest = await client.fetch_latest_chat_response(cid)
        except Exception:
            latest = None
        rcid_param = None
        if latest is not None:
            meta = list(getattr(latest, "metadata", []) or [])
            if len(meta) >= 3:
                rcid_param = meta[2]
        chat = client.start_chat(cid=cid, rcid=rcid_param, model=model)
        output = await chat.send_message(prompt)
        return output

    output = run_async(with_client(cfg, _do))
    summary = _output_summary(output)
    summary["model"] = model

    if not dry_run:
        state.update_chat(
            cid=summary["cid"] or cid,
            rid=summary["rid"],
            rcid=summary["rcid"],
            model=model,
        )
        state.append_history(
            HistoryEntry(
                ts=state.updated_at,
                kind="chat.reply",
                summary=prompt[:200],
                cid=summary["cid"] or cid,
                rid=summary["rid"],
                rcid=summary["rcid"],
                model=model,
            )
        )
        save_session(state)

    return summary


def list_chats(cfg: RuntimeConfig) -> list[dict[str, Any]]:
    async def _do(client):
        chats = client.list_chats()
        return chats or []

    chats = run_async(with_client(cfg, _do))
    out = []
    for c in chats:
        out.append(
            {
                "cid": getattr(c, "cid", "") or getattr(c, "id", ""),
                "title": getattr(c, "title", "") or "",
                "time": _iso(getattr(c, "time", None)),
            }
        )
    return out


def read_chat(cfg: RuntimeConfig, cid: str, limit: int = 10) -> dict[str, Any]:
    if not cid:
        raise ValueError("cid is required for chat.read")

    async def _do(client):
        history = await client.read_chat(cid, limit=limit)
        return history

    history = run_async(with_client(cfg, _do))
    turns = []
    raw = getattr(history, "turns", None) or getattr(history, "messages", None) or []
    for t in raw or []:
        if hasattr(t, "model_dump"):
            turns.append(t.model_dump())
        elif isinstance(t, dict):
            turns.append(t)
        else:
            turns.append({"repr": repr(t)})
    return {"cid": cid, "limit": limit, "turns": turns}


def delete_chat(cfg: RuntimeConfig, state: SessionState, cid: str) -> dict[str, Any]:
    if not cid:
        raise ValueError("cid is required for chat.delete")

    async def _do(client):
        await client.delete_chat(cid)
        return True

    run_async(with_client(cfg, _do))
    if state.active_chat.cid == cid:
        state.clear_chat()
        save_session(state)
    return {"cid": cid, "deleted": True}


def _iso(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)
