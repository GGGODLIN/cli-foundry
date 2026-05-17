"""Image generation — wraps generate_content() and downloads generated images."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cli_anything.gemini.core.config import RuntimeConfig
from cli_anything.gemini.core.session import HistoryEntry, SessionState, save_session
from cli_anything.gemini.utils.gemini_backend import run_async, with_client


_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_slug(prompt: str, max_len: int = 40) -> str:
    slug = _SAFE_FILENAME_RE.sub("-", prompt.strip()).strip("-")
    return slug[:max_len].lower() or "gemini"


def generate(
    cfg: RuntimeConfig,
    state: SessionState,
    prompt: str,
    *,
    model: str = "",
    output_dir: str | None = None,
    filename_prefix: str | None = None,
    full_size: bool = True,
    max_images: int = 8,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run image-generation prompt and save resulting images.

    Returns dict with: prompt, model, cid, rid, text, images: [{path, size, url, title}]
    """
    model = model or state.default_model or "unspecified"
    out_dir = Path(output_dir).expanduser().resolve() if output_dir else cfg.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base_name = filename_prefix or f"{ts}_{_safe_slug(prompt)}"

    async def _do(client):
        output = await client.generate_content(prompt, model=model)
        candidates = list(getattr(output, "candidates", []) or [])
        gen_images = []
        if candidates:
            gen_images = list(getattr(candidates[0], "generated_images", []) or [])
        if not gen_images:
            web_images = list(getattr(output, "images", []) or [])
            gen_images = web_images
        gen_images = gen_images[:max_images]

        saved: list[dict[str, Any]] = []
        for idx, img in enumerate(gen_images):
            filename = f"{base_name}_{idx:02d}.png"
            kwargs = {}
            if hasattr(img, "_perform_save") and "full_size" in img._perform_save.__code__.co_varnames:
                kwargs["full_size"] = full_size
            saved_path = await img.save(
                path=str(out_dir),
                filename=filename,
                verbose=False,
                **kwargs,
            )
            saved.append(
                {
                    "path": saved_path,
                    "size": _file_size(saved_path),
                    "url": getattr(img, "url", ""),
                    "title": getattr(img, "title", ""),
                    "kind": type(img).__name__,
                }
            )
        meta = list(getattr(output, "metadata", []) or [])
        return {
            "text": getattr(output, "text", "") or "",
            "cid": meta[0] if len(meta) >= 1 else "",
            "rid": meta[1] if len(meta) >= 2 else "",
            "rcid": meta[2] if len(meta) >= 3 else "",
            "images": saved,
        }

    payload = run_async(with_client(cfg, _do))
    payload["prompt"] = prompt
    payload["model"] = model
    payload["output_dir"] = str(out_dir)
    payload["image_count"] = len(payload["images"])

    if not dry_run:
        state.update_chat(
            cid=payload["cid"], rid=payload["rid"], rcid=payload["rcid"], model=model
        )
        state.append_history(
            HistoryEntry(
                ts=state.updated_at,
                kind="image.generate",
                summary=prompt[:200],
                cid=payload["cid"],
                rid=payload["rid"],
                rcid=payload["rcid"],
                model=model,
                artifact_paths=[i["path"] for i in payload["images"]],
            )
        )
        save_session(state)

    return payload


def _file_size(path: str) -> int:
    try:
        return Path(path).stat().st_size
    except OSError:
        return 0
