# gemini-banana

Click + REPL CLI that wraps [HanaokaYuzu/Gemini-API](https://github.com/HanaokaYuzu/Gemini-API) so agents can chat with Gemini and (when upstream supports it) generate images via the user's logged-in `gemini.google.com` session — cookie auth, no API key, no metered billing.

First entry in the [`cli-foundry`](../README.md) portfolio. Generated end-to-end by [`HKUDS/CLI-Anything`](https://github.com/HKUDS/CLI-Anything) `/cli-anything:cli-anything` on 2026-05-17.

## What's inside

```
gemini-banana/
├── LICENSE                       # AGPL-3.0 (inherited from upstream library)
├── README.md                     # this file
├── source/                       # vendored upstream library snapshot (gemini-webapi v2.0.0)
└── agent-harness/                # CLI-Anything generated harness
    ├── GEMINI.md                 # Phase 1+2 analysis + design doc
    ├── setup.py                  # PyPI namespace package config
    └── cli_anything/gemini/
        ├── README.md             # package-level install + usage guide
        ├── gemini_cli.py         # Click + REPL entry
        ├── core/                 # auth / chat / image / session / config
        ├── utils/                # cookies / json envelope / backend / REPL skin
        ├── skills/SKILL.md       # packaged skill compatibility copy
        └── tests/                # 27 tests (TEST.md plan + results)
```

## Install + quick start

```bash
git clone https://github.com/gggodlin/cli-foundry.git
cd cli-foundry
python3 -m venv .venv && source .venv/bin/activate
pip install -e ./gemini-banana/source           # gemini-webapi library
pip install -e ./gemini-banana/agent-harness    # cli-anything-gemini CLI
cli-anything-gemini --help
```

Then provide cookies (see [package README](agent-harness/cli_anything/gemini/README.md#cookies) for the four resolution paths) and run:

```bash
cli-anything-gemini --json chat ask "Reply with: cli-foundry ok"
cli-anything-gemini --json image generate "A friendly red panda surfing at sunset" --max-images 1
```

## Status (2026-05-17)

| Layer | Verdict |
|---|---|
| CLI structure (Click group, REPL, `--json` envelope, file-locked session state) | ✅ Verified — `--help`, `--version`, `models list`, `session info/clear` all return well-formed envelopes; `pip install -e .` puts `cli-anything-gemini` on `PATH`. |
| Unit + subprocess tests (`test_core.py` + `TestCLISubprocess`) | ✅ 25/25 passing in 0.5 s. |
| Live chat (`chat ask` against `gemini.google.com` via cookie auth) | ✅ Verified — round-trips through Gemini and returns the literal reply; `session info` confirms `active_chat.cid` persistence. |
| Live image gen (`image generate`) | ❌ **Blocked by upstream library staleness, not by this CLI.** See "Known limitation" below. |

## Known limitation — upstream library doesn't carry Gemini's `Create Image` mode signal

Gemini's web client now requires the user to explicitly pick the **"建立圖像 Pro" / "Create Image Pro"** mode in the UI for the prompt to be routed to the image-generation pipeline. Without that mode signal Gemini sees the request as a normal chat turn and politely refuses with:

> *"I can try to find an image like that for you, but can't create it right now. It's possible you're signed out or image creation isn't available in your location."*

`HanaokaYuzu/Gemini-API` v2.0.0 (released 2026-04-06) only exposes the chat-side `Model` enum (`gemini-3-pro`, `gemini-3-flash`, …) and assumes server-side auto-detection — that assumption no longer holds for image generation on the affected accounts.

This was verified independently of cookies: the same cookies that fail through the library succeed when used by Chrome on `gemini.google.com` once the user clicks "建立圖像 Pro" in the UI ([example](https://gemini.google.com/app/8ccf4580bd20e0a9) — visible only to the user themselves).

### What this entry is, then

- A complete, agent-callable, tested CLI for **chat-side** features (ask / reply / list / read / delete / session) of Gemini Web.
- A demonstration of what `CLI-Anything` 7-phase generation can do **when the upstream library is intact**.
- An honest worked example of **what happens when the underlying reverse-engineered library lags behind the live service**: every sub-feature that depends on the missing routing breaks together — and `CLI-Anything` does not (and is not designed to) reverse-engineer the gap itself.

### Two ways forward (out of scope for v0.1.0)

- Watch [`HanaokaYuzu/Gemini-API` issues](https://github.com/HanaokaYuzu/Gemini-API/issues) for an image-gen mode patch; rebump the vendored snapshot when one lands.
- Fork the library and add a `CREATE_IMAGE_PRO` entry to `Model` (the model header hash is observable from the browser's network panel during a manual "建立圖像" click) — then add an `image generate` path that always passes that model.

## License

- This harness — AGPL-3.0 (inherited; see `LICENSE`).
- Vendored upstream — AGPL-3.0 (see `source/LICENSE`).

The harness is a derivative work of the AGPL-licensed library and inherits its terms.

## Acknowledgements

- [HanaokaYuzu](https://github.com/HanaokaYuzu) for [`Gemini-API`](https://github.com/HanaokaYuzu/Gemini-API) — the reverse-engineered library this entry wraps.
- [HKUDS](https://github.com/HKUDS) for [`CLI-Anything`](https://github.com/HKUDS/CLI-Anything) — the 7-phase generation pipeline that produced the harness in one shot.
