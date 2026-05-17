"""Main CLI entry: cli-anything-gemini

Subcommand grammar with REPL as the default behaviour when invoked with no
subcommand. Every command supports --json for machine-readable output.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import Any

import click

from cli_anything.gemini import __version__
from cli_anything.gemini.core import auth as auth_core
from cli_anything.gemini.core import chat as chat_core
from cli_anything.gemini.core import image as image_core
from cli_anything.gemini.core.config import RuntimeConfig, build_config
from cli_anything.gemini.core.session import (
    DEFAULT_SESSION_PATH,
    SessionState,
    load_session,
    reset_session,
    save_session,
)
from cli_anything.gemini.utils.cookies import CookieError
from cli_anything.gemini.utils.gemini_backend import AuthMissing, BackendImportError
from cli_anything.gemini.utils.json_envelope import (
    Timer,
    emit,
    envelope,
    error_envelope,
)
from cli_anything.gemini.utils.repl_skin import ReplSkin


CTX_SETTINGS = {"help_option_names": ["-h", "--help"]}


# ── runtime context ───────────────────────────────────────────────────


class CLIContext:
    def __init__(self) -> None:
        self.cfg: RuntimeConfig | None = None
        self.state: SessionState | None = None
        self.json_mode: bool = False
        self.cookies_json: str | None = None
        self.proxy: str | None = None
        self.output_dir: str | None = None
        self.default_model: str = "unspecified"
        self.timeout: float = 450
        self.verbose: bool = False
        self.persist_cookies: bool = False
        self.dry_run: bool = False
        self.session_path: Path = DEFAULT_SESSION_PATH

    def ensure(self) -> tuple[RuntimeConfig, SessionState]:
        if self.cfg is None:
            self.cfg = build_config(
                cookies_json=self.cookies_json,
                proxy=self.proxy,
                output_dir=self.output_dir,
                default_model=self.default_model,
                timeout=self.timeout,
                verbose=self.verbose,
                persist_cookies=self.persist_cookies,
            )
        if self.state is None:
            self.state = load_session(self.session_path)
        return self.cfg, self.state


pass_ctx = click.make_pass_decorator(CLIContext, ensure=True)


def _handle_error(ctx: CLIContext, command: str, exc: BaseException, skin: ReplSkin | None = None) -> int:
    error_type = type(exc).__name__
    retriable = error_type in {"TimeoutError", "TemporarilyBlocked"}
    message = str(exc) or error_type
    if ctx.json_mode:
        emit(error_envelope(command, error_type, message, retriable=retriable))
    else:
        if skin is None:
            skin = ReplSkin("gemini", version=__version__)
        skin.error(f"[{error_type}] {message}")
        if error_type == "AuthError":
            skin.info("Cookies may have expired. Re-export __Secure-1PSID(TS) and retry.")
        if error_type == "AuthMissing":
            skin.info("Provide cookies via --cookies-json or $GEMINI_COOKIE_SECURE_1PSID.")
    return 2 if not retriable else 75  # 75 = EX_TEMPFAIL


# ── main group ────────────────────────────────────────────────────────


@click.group(
    invoke_without_command=True,
    context_settings=CTX_SETTINGS,
)
@click.option("--cookies-json", type=click.Path(dir_okay=False), default=None,
              help="Path to a cookies JSON file (Cookie-Editor / EditThisCookie / flat dict).")
@click.option("--proxy", default=None, help="HTTP/HTTPS proxy URL.")
@click.option("--output-dir", default=None, help="Where to save generated images.")
@click.option("--default-model", default="unspecified", show_default=True,
              help="Default Gemini model identifier.")
@click.option("--timeout", default=450.0, type=float, show_default=True,
              help="Request timeout in seconds.")
@click.option("--verbose", is_flag=True, help="Enable verbose library logging.")
@click.option("--persist-cookies", is_flag=True,
              help="Allow background cookie refresh to write back to the cookies file.")
@click.option("--json", "json_mode", is_flag=True, help="Emit machine-readable JSON envelopes.")
@click.option("--dry-run", is_flag=True,
              help="Skip session auto-save (read-only for state).")
@click.option("--session-file", type=click.Path(dir_okay=False), default=None,
              help="Override session JSON path.")
@click.version_option(__version__, "-V", "--version")
@click.pass_context
def cli(
    ctx,
    cookies_json,
    proxy,
    output_dir,
    default_model,
    timeout,
    verbose,
    persist_cookies,
    json_mode,
    dry_run,
    session_file,
):
    """cli-anything-gemini — Click CLI wrapping HanaokaYuzu/Gemini-API."""
    obj = ctx.ensure_object(CLIContext)
    obj.cookies_json = cookies_json
    obj.proxy = proxy
    obj.output_dir = output_dir
    obj.default_model = default_model
    obj.timeout = timeout
    obj.verbose = verbose
    obj.persist_cookies = persist_cookies
    obj.json_mode = json_mode
    obj.dry_run = dry_run
    if session_file:
        obj.session_path = Path(session_file).expanduser().resolve()

    if ctx.invoked_subcommand is None:
        ctx.invoke(repl)


# ── auth group ────────────────────────────────────────────────────────


@cli.group()
def auth():
    """Authentication helpers."""


@auth.command("status")
@pass_ctx
def auth_status(ctx: CLIContext):
    """Verify cookies work by initializing a client and probing account state."""
    command = "auth.status"
    timer = Timer()
    try:
        cfg, _ = ctx.ensure()
        result = auth_core.check_status(cfg)
        if ctx.json_mode:
            emit(envelope(command, result, meta={"elapsed_ms": timer.elapsed_ms()}))
        else:
            skin = ReplSkin("gemini", version=__version__)
            skin.success("Cookies authenticate successfully.")
            skin.status("session_id", result.get("session_id") or "?")
            skin.status("language", result.get("language") or "?")
    except (CookieError, BackendImportError, AuthMissing, Exception) as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


@auth.command("show-cookies")
@pass_ctx
def auth_show(ctx: CLIContext):
    """Show resolved cookies with last-4-char fingerprint only."""
    command = "auth.show-cookies"
    try:
        cfg, _ = ctx.ensure()
        result = {
            "source": cfg.cookies_source,
            "cookies": cfg.fingerprint(),
        }
        if ctx.json_mode:
            emit(envelope(command, result))
        else:
            skin = ReplSkin("gemini", version=__version__)
            skin.status("source", cfg.cookies_source)
            for k, v in cfg.fingerprint().items():
                skin.status(k, v)
    except Exception as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


# ── models group ──────────────────────────────────────────────────────


@cli.group()
def models():
    """Model registry."""


@models.command("list")
@pass_ctx
def models_list(ctx: CLIContext):
    """List `Model` enum entries (no network)."""
    command = "models.list"
    try:
        from gemini_webapi.constants import Model  # type: ignore

        rows = []
        for m in Model:
            value = m.value
            if isinstance(value, tuple) and len(value) >= 3:
                model_name, _headers, advanced_only = value[0], value[1], bool(value[2])
            else:
                model_name = getattr(value, "model_name", str(value))
                advanced_only = bool(getattr(value, "advanced_only", False))
            rows.append({
                "name": m.name,
                "model_name": model_name,
                "advanced_only": advanced_only,
            })
        if ctx.json_mode:
            emit(envelope(command, rows))
        else:
            skin = ReplSkin("gemini", version=__version__)
            skin.table(
                ["Name", "Model", "Advanced-only"],
                [[r["name"], r["model_name"], "yes" if r["advanced_only"] else "no"] for r in rows],
            )
    except Exception as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


# ── chat group ────────────────────────────────────────────────────────


@cli.group()
def chat():
    """Chat with Gemini."""


@chat.command("ask")
@click.argument("prompt")
@click.option("--model", default="", help="Override the model for this one call.")
@click.option("--file", "files", multiple=True,
              type=click.Path(exists=True, dir_okay=False),
              help="Attach file(s) for multimodal input.")
@pass_ctx
def chat_ask(ctx: CLIContext, prompt, model, files):
    """One-shot prompt → response."""
    command = "chat.ask"
    timer = Timer()
    try:
        cfg, state = ctx.ensure()
        result = chat_core.ask(
            cfg, state, prompt,
            model=model, files=list(files), dry_run=ctx.dry_run,
        )
        if ctx.json_mode:
            emit(envelope(command, result, meta={"elapsed_ms": timer.elapsed_ms()}))
        else:
            skin = ReplSkin("gemini", version=__version__)
            click.echo(result["text"])
            skin.status("cid", result["cid"])
            skin.status("model", result["model"])
    except Exception as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


@chat.command("reply")
@click.argument("prompt")
@click.option("--cid", default="", help="Resume a specific chat by cid (defaults to active).")
@click.option("--model", default="")
@pass_ctx
def chat_reply(ctx: CLIContext, prompt, cid, model):
    """Reply to the active chat (or one specified by --cid)."""
    command = "chat.reply"
    timer = Timer()
    try:
        cfg, state = ctx.ensure()
        result = chat_core.reply(
            cfg, state, prompt, cid=cid, model=model, dry_run=ctx.dry_run,
        )
        if ctx.json_mode:
            emit(envelope(command, result, meta={"elapsed_ms": timer.elapsed_ms()}))
        else:
            skin = ReplSkin("gemini", version=__version__)
            click.echo(result["text"])
            skin.status("cid", result["cid"])
    except Exception as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


@chat.command("list")
@pass_ctx
def chat_list(ctx: CLIContext):
    """List recent chats."""
    command = "chat.list"
    try:
        cfg, _ = ctx.ensure()
        rows = chat_core.list_chats(cfg)
        if ctx.json_mode:
            emit(envelope(command, rows))
        else:
            skin = ReplSkin("gemini", version=__version__)
            if not rows:
                skin.info("(no recent chats)")
                return
            skin.table(
                ["cid", "title", "time"],
                [[r["cid"], r["title"], r["time"]] for r in rows],
            )
    except Exception as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


@chat.command("read")
@click.argument("cid")
@click.option("--limit", default=10, show_default=True, type=int)
@pass_ctx
def chat_read(ctx: CLIContext, cid, limit):
    """Read history of a chat."""
    command = "chat.read"
    try:
        cfg, _ = ctx.ensure()
        result = chat_core.read_chat(cfg, cid=cid, limit=limit)
        if ctx.json_mode:
            emit(envelope(command, result))
        else:
            click.echo(f"cid={cid} turns={len(result['turns'])}")
            for i, t in enumerate(result["turns"]):
                click.echo(f"  [{i}] {t}")
    except Exception as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


@chat.command("delete")
@click.argument("cid")
@pass_ctx
def chat_delete(ctx: CLIContext, cid):
    """Delete a chat by cid."""
    command = "chat.delete"
    try:
        cfg, state = ctx.ensure()
        result = chat_core.delete_chat(cfg, state, cid=cid)
        if ctx.json_mode:
            emit(envelope(command, result))
        else:
            skin = ReplSkin("gemini", version=__version__)
            skin.success(f"deleted cid={cid}")
    except Exception as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


# ── image group ───────────────────────────────────────────────────────


@cli.group()
def image():
    """Image generation."""


@image.command("generate")
@click.argument("prompt")
@click.option("--model", default="")
@click.option("--output-dir", default=None, type=click.Path(file_okay=False))
@click.option("--filename-prefix", default=None)
@click.option("--full-size/--preview-size", default=True)
@click.option("--max-images", default=8, type=int, show_default=True)
@pass_ctx
def image_generate(
    ctx: CLIContext,
    prompt,
    model,
    output_dir,
    filename_prefix,
    full_size,
    max_images,
):
    """Generate image(s) for a prompt and save them to disk."""
    command = "image.generate"
    timer = Timer()
    try:
        cfg, state = ctx.ensure()
        result = image_core.generate(
            cfg, state, prompt,
            model=model,
            output_dir=output_dir,
            filename_prefix=filename_prefix,
            full_size=full_size,
            max_images=max_images,
            dry_run=ctx.dry_run,
        )
        if ctx.json_mode:
            emit(envelope(command, result, meta={"elapsed_ms": timer.elapsed_ms()}))
        else:
            skin = ReplSkin("gemini", version=__version__)
            if result.get("text"):
                click.echo(result["text"])
            for i, img in enumerate(result["images"]):
                skin.success(
                    f"image[{i}]: {img['path']} ({img['size']:,} bytes, {img['kind']})"
                )
            if not result["images"]:
                skin.warning("Gemini returned no images for that prompt.")
            skin.status("cid", result["cid"])
            skin.status("output_dir", result["output_dir"])
    except Exception as exc:  # noqa: BLE001
        sys.exit(_handle_error(ctx, command, exc))


# ── session group ─────────────────────────────────────────────────────


@cli.group()
def session():
    """Local session state (active chat, history, defaults)."""


@session.command("info")
@pass_ctx
def session_info(ctx: CLIContext):
    """Show current session state."""
    command = "session.info"
    cfg, st = ctx.ensure()
    payload = {
        "session_id": st.session_id,
        "session_path": str(st.path),
        "schema_version": st.schema_version,
        "created_at": st.created_at,
        "updated_at": st.updated_at,
        "active_chat": st.active_chat.__dict__,
        "output_dir": st.output_dir,
        "default_model": st.default_model,
        "history_len": len(st.history),
        "cookies_source": cfg.cookies_source,
    }
    if ctx.json_mode:
        emit(envelope(command, payload))
    else:
        skin = ReplSkin("gemini", version=__version__)
        for k, v in payload.items():
            skin.status(k, str(v))


@session.command("clear")
@pass_ctx
def session_clear(ctx: CLIContext):
    """Reset session (clears active chat and history)."""
    command = "session.clear"
    new_state = reset_session(ctx.session_path)
    ctx.state = new_state
    if ctx.json_mode:
        emit(envelope(command, {"session_id": new_state.session_id, "cleared": True}))
    else:
        skin = ReplSkin("gemini", version=__version__)
        skin.success("Session cleared.")


@session.command("history")
@click.option("--limit", default=20, type=int, show_default=True)
@pass_ctx
def session_history(ctx: CLIContext, limit):
    """Show recent history entries."""
    command = "session.history"
    _, st = ctx.ensure()
    rows = [h.__dict__ for h in st.history[-limit:]]
    if ctx.json_mode:
        emit(envelope(command, rows))
    else:
        if not rows:
            click.echo("(no history)")
            return
        for r in rows:
            click.echo(f"  {r['ts']}  {r['kind']:<16}  {r['summary'][:60]}")


# ── REPL ──────────────────────────────────────────────────────────────


_REPL_HELP = {
    "ask <prompt>": "one-shot ask",
    "reply <prompt>": "reply to the active chat",
    "gen <prompt>": "image generate",
    "list": "list chats",
    "read <cid> [--limit N]": "read chat history",
    "delete <cid>": "delete chat",
    "models": "list models",
    "auth": "auth status",
    "session": "show session state",
    "clear": "reset session",
    ":help / ?": "show this help",
    ":json": "toggle json mode",
    ":q / :exit / Ctrl-D": "exit",
}


def _dispatch_repl_line(ctx: CLIContext, skin: ReplSkin, line: str) -> bool:
    line = line.strip()
    if not line:
        return True
    if line in {":q", ":exit", "exit", "quit"}:
        return False
    if line in {":help", "?", "help"}:
        skin.help(_REPL_HELP)
        return True
    if line == ":json":
        ctx.json_mode = not ctx.json_mode
        skin.info(f"json mode = {ctx.json_mode}")
        return True

    try:
        tokens = shlex.split(line)
    except ValueError as exc:
        skin.error(f"parse error: {exc}")
        return True

    cmd, *args = tokens
    cmd = cmd.lower()
    try:
        if cmd == "ask":
            prompt = " ".join(args)
            r = chat_core.ask(*ctx.ensure(), prompt, dry_run=ctx.dry_run)
            click.echo(r["text"])
            skin.status("cid", r["cid"])
        elif cmd == "reply":
            prompt = " ".join(args)
            r = chat_core.reply(*ctx.ensure(), prompt, dry_run=ctx.dry_run)
            click.echo(r["text"])
            skin.status("cid", r["cid"])
        elif cmd in {"gen", "generate", "image"}:
            prompt = " ".join(args)
            r = image_core.generate(*ctx.ensure(), prompt, dry_run=ctx.dry_run)
            for img in r["images"]:
                skin.success(f"{img['path']} ({img['size']:,} bytes)")
            if not r["images"]:
                skin.warning("no images returned")
        elif cmd == "list":
            cfg, _ = ctx.ensure()
            for c in chat_core.list_chats(cfg):
                skin.status(c["cid"], c["title"])
        elif cmd == "read":
            if not args:
                skin.error("usage: read <cid>")
                return True
            cfg, _ = ctx.ensure()
            r = chat_core.read_chat(cfg, args[0])
            click.echo(f"turns={len(r['turns'])}")
        elif cmd == "delete":
            if not args:
                skin.error("usage: delete <cid>")
                return True
            cfg, st = ctx.ensure()
            chat_core.delete_chat(cfg, st, args[0])
            skin.success(f"deleted {args[0]}")
        elif cmd == "models":
            from gemini_webapi.constants import Model  # type: ignore

            for m in Model:
                value = m.value
                name = value[0] if isinstance(value, tuple) else getattr(value, "model_name", str(value))
                skin.status(m.name, str(name))
        elif cmd == "auth":
            cfg, _ = ctx.ensure()
            r = auth_core.check_status(cfg)
            skin.success("authenticated")
            skin.status("session_id", r.get("session_id") or "?")
        elif cmd == "session":
            _, st = ctx.ensure()
            skin.status("active_chat", st.active_chat.cid or "(none)")
            skin.status("history_len", str(len(st.history)))
        elif cmd == "clear":
            ctx.state = reset_session(ctx.session_path)
            skin.success("session cleared")
        else:
            skin.error(f"unknown command: {cmd} — type ? for help")
    except Exception as exc:  # noqa: BLE001
        _handle_error(ctx, f"repl.{cmd}", exc, skin=skin)
    return True


@cli.command()
@pass_ctx
def repl(ctx: CLIContext):
    """Enter interactive REPL (default behaviour)."""
    skin = ReplSkin("gemini", version=__version__)
    skin.print_banner()
    pt_session = skin.create_prompt_session()
    while True:
        try:
            line = skin.get_input(
                pt_session,
                project_name=(ctx.state.active_chat.cid[:8] if ctx.state and ctx.state.active_chat.is_set() else "no-chat"),
                modified=False,
            )
        except (EOFError, KeyboardInterrupt):
            break
        keep_going = _dispatch_repl_line(ctx, skin, line)
        if not keep_going:
            break
    skin.print_goodbye()


if __name__ == "__main__":
    cli()
