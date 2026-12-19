---
name: fear-selfbot
description: Build, modify, test, and package FearClient runtime code and Fear-Selfbot modules using the fearModule SDK and Kurigram. Use when working inside FearClient, writing or debugging modules/handlers/commands, packaging FUR ZIP archives, or resolving runtime dependency lock conflicts.
---

# Fear-Selfbot & FearClient Development

Operational guide for AI agents working on [FearClient](https://github.com/Fear-Selfbot/FearClient) or building modules against the `fearModule` SDK and Fear User Repository (FUR).

## Ecosystem Map

| Component | Purpose | Key Files / Entrypoints |
| --- | --- | --- |
| `FearClient` | Runtime: loads modules, runs `FearUser` + `FearBot`, manages FUR | `main.py`, `src/client/`, `src/loader/`, `src/fur/` |
| `fearModule` | Public SDK contracts (`v0.7.1` pinned in `FearClient`) | `Module`, `Command`, `ClientType`, `FearUser`, `FearBot` |
| `Fear-Module-Template` | Starter module layout and FUR ZIP builder | `fear-module.json`, `main.py`, `handlers/`, `scripts/build.py` |
| `Fear-User-Repository` | Public FUR module registry and CI validator | `registry.json`, `schemas/module.schema.json`, `scripts/validate.py` |

Read [docs/architecture.md](../../../docs/architecture.md) and [docs/module-development.md](../../../docs/module-development.md) when details of the host runtime matter. Detailed references live in:
- [SDK contracts and handlers](references/sdk-contracts.md)
- [FUR packaging and runtime dependencies](references/fur-packaging.md)

## Quick Rules

1. **Python >= 3.14 & `uv`**: always keep `pyproject.toml` and `uv.lock` synchronized (`uv lock`, `uv sync --locked`).
2. **Respect the SDK boundary**: `fearModule` defines contracts; `FearClient` implements the runtime. Do not duplicate SDK contracts in `FearClient`, and do not document module permissions or install/update/remove hooks as implemented. FearClient implements `Module.db` and async load/unload hooks.
3. **Never trust memory for APIs**: inspect `FearModule` (`docs/api.md` / `src/fearModule/`) and `src/fur/` / `src/loader/` before changing module-facing code.
4. **Release resources on unload**: `on_load()` and `on_unload()` are synchronous; `on_load_async()` and `on_unload_async()` are async. FearClient drains tasks created with `Module.create_task()` during unload. Declare `database_models` to receive `Module.db` after synchronous registration and before async load hooks.
5. **Security boundary**: FUR archive checks prevent unsafe ZIP extraction, not malicious Python code — modules execute in-process with FearClient's privileges and credentials.

## Creating a FearClient Module

### Layout and Imports

Mirror `Fear-Module-Template`:

```text
my-module/
├── fear-module.json
├── pyproject.toml
├── uv.lock
├── main.py
├── handlers/
│   ├── __init__.py
│   └── feature.py
└── scripts/
    ├── __init__.py
    └── build.py
```

- Always use **package-relative imports** inside your module (`from .handlers import feature` in `main.py`, `from ..utils import ...` inside subpackages). `ModuleImporter` loads each module under a unique generated package (`fear_builtin_<id>_g<n>` or `fear_fur_<id>_<ver>_g<n>`); absolute `from handlers import ...` can collide across modules if another module is cached.
- Define your concrete `Module` subclass directly in the `entrypoint` (`main.py`), because `ModuleImporter._instantiate_modules` filters `cls.__module__ == imported.__name__`.
- Register commands inside `on_load(self)` with `self.add_commands([...])`; never attach handlers to Pyrogram clients at import time.

### Handlers, Client Types, and Permissions

- `Command(name, prefix="/", description="", clientType=ClientType.USER)`:
  - `ClientType.USER` -> registered on `fear_client._user` (`FearUser`). Rejects `BusinessConnectionHandler` / `BusinessMessageHandler`.
  - `ClientType.BOT` -> registered on `fear_client._bot` (`FearBot`).
  - `ClientType.SECRETARY` -> business/secretary handlers registered on `fear_client._bot`.
- `Module.castUser(client)` and `Module.castBot(client)` are **typing casts only** (`typing.cast`), not authorization checks. Enforce ownership explicitly via filters (e.g., `command.filter & filters.me` for user commands, or an owner ID filter for bot/secretary commands and `CallbackQueryHandler`).
- When a `ClientType.USER` command is meant for **all chat participants** (no `filters.me`), Telegram forbids editing another user's message:
  - Check `is_self = bool(message.outgoing or (message.from_user and message.from_user.is_self))`.
  - If `is_self`, `await message.edit(...)` in place; otherwise `await message.reply(...)` first and edit your own reply message for subsequent animation/status updates.
  - Ignore bots (`message.from_user.is_bot`), apply a per-chat cooldown for non-self triggers, and handle `FloodWait`, `MessageNotModified`, `MessageIdInvalid`, and `ChatWriteForbidden`.

## Telegram HTML & Kurigram Quirks

FearClient uses **Kurigram** (`pyrogram`). Inspecting `pyrogram/parser/html.py` reveals critical differences from generic Bot API docs:

- **Syntax-highlighted `<pre>`**: Kurigram parses `<pre language="python">...</pre>` and `<pre language="diff">...</pre>` (attribute on `<pre>`). It does **not** parse `<pre><code class="language-python">` — that produces an empty `language=""` with no syntax coloring.
- **Supported HTML tags**: `<b>`/`<strong>`, `<i>`/`<em>`, `<u>`/`<ins>`, `<s>`/`<del>`/`<strike>`, `<code>`, `<pre language="...">`, `<blockquote>`, `<blockquote expandable>`, `<spoiler>`/`<tg-spoiler>`, `<a href="...">`, `<emoji id="...">`/`<tg-emoji emoji-id="...">`, `<tg-time unix="..." format="...">`.
- **Unsupported HTML/CSS**: arbitrary tags or inline CSS (`<div>`, `<span>`, `style="color:..."`) are ignored/stripped by `Parser.handle_starttag`. Always escape dynamic text inside HTML with `html.escape(...)`.
- **Diff coloring trick**: `<pre language="diff">` renders `+` lines green, `-` lines red, and `@@ ... @@` headers cyan in Telegram clients.

## Dependencies & FUR Packaging

`FearClient` (`src/fur/dependencies.py`) shares runtime packages from the host environment instead of duplicating them per module:

- `RUNTIME_PACKAGE_ROOTS = {"aiosqlite", "fearmodule", "kurigram", "packaging", "sqlalchemy"}` plus their entire installed dependency chain (including `pydantic`, `uvloop`, etc.).
- Every runtime package present in a module's `uv.lock` **must match FearClient's installed version**, or `.fins` / `.finsz` / `.finsurl` fails with `DependencyInstallError`.
- When `FearClient` updates its `uv.lock`, regenerate module lockfiles with `uv lock --upgrade-package <pkg>` so transitive runtime versions stay aligned.
- Every FUR archive **must** contain `fear-module.json`, `pyproject.toml`, `uv.lock`, and the `entrypoint` at the ZIP root (`REQUIRED_FILES` in `src/fur/archive.py`).
- Build a distributable ZIP with `uv lock && uv run build` (or `uv run scripts/build.py`) -> `dist/<id>/<version>.zip`, then install in FearClient via `.finsz` or `.finsurl <https-url> [sha256]`.

## Working on FearClient Core

- Loader changes: split cleanly across `src/loader/loader.py` (orchestration), `src/loader/imports.py` (paths/import purge/lifecycle), and `src/loader/handlers.py` (handler add/remove rollback).
- System monitoring: keep implementation in `modules/system/monitoring/` (`platform_metrics.py`, `utils.py`, `report.py`, `__init__.py`).
- Before finishing any change in `FearClient`, run the full CI suite (exact commands from `.github/workflows/ci.yml`):

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check modules/system/monitoring/__init__.py modules/system/monitoring/platform_metrics.py modules/system/monitoring/report.py modules/system/monitoring/utils.py modules/system/handlers/monitoring.py modules/system/main.py src/client/client.py src/fur/dependencies.py src/loader/handlers.py src/loader/imports.py src/loader/loader.py tests/test_runtime_dependencies.py tests/test_system_monitoring.py
```
