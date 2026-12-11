# FearModule SDK Contracts & Runtime Loader

Verified against `FearModule` `v0.4.4` and `FearClient` `main`.

## Public Exports (`fearModule/__init__.py`)

- `Module` — abstract base class for every module entrypoint.
- `Command(name, prefix="/", description="", clientType=ClientType.USER)` — pairs metadata with Pyrogram handlers.
- `ClientType` — `USER` (`1`), `BOT` (`2`), `SECRETARY` (`3`).
- `FearClient`, `FearUser`, `FearBot` — typed client contracts.
- `UserMethods` — user-client helper mixin (`send_message_wait`, `send_voice_wait`, `send_videonote_wait`, `get_bot_token`, `setup_bot_settings`, `message_pool`, `botname`).
- FUR contracts & manifest models: `ModuleManifest`, `Registry`, `ModuleEntry`, `ModuleVersion`, `Package`, `ProgressCallback`.

## Minimal Valid Module

```python
# main.py
from fearModule import FearClient, Module
from .handlers import ping


class PingModule(Module):
    name: str = "Ping"
    version: str = "1.0.0"
    author: str = "Author"

    def __init__(self, client: FearClient) -> None:
        super().__init__(client)

    def on_load(self) -> None:
        self.add_commands([ping.command])

    def on_unload(self) -> None:
        ping.cleanup()
```

```python
# handlers/ping.py
from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message


async def ping_handler(client: Client, message: Message) -> None:
    user = Module.castUser(client)
    await message.edit(f"Pong! (`{user.fear.name}`)")


def cleanup() -> None:
    pass


command = Command("ping", ".", "Check responsiveness", ClientType.USER)
command.add_handler(MessageHandler(ping_handler, command.filter & filters.me))
```

## Loader & Reload Lifecycle (`src/loader/`)

1. `_prepare_dependency_paths()` purges stale imports from deleted FUR dependency dirs and appends active module `site-packages` **after** FearClient's runtime `site-packages` so modules cannot shadow runtime packages.
2. `_purge_local_module_imports()` cleans cached local modules before importing a fresh generation (`_generation += 1`).
3. Built-in modules load from `modules/<id>/main.py` (excluding `.*` and `fur`). Installed FUR modules load from `.data/fur/installed.json` -> `modules/fur/<id>/<version>/<manifest.entrypoint>`.
4. `_instantiate_modules()` finds subclasses of `Module` defined directly in the entrypoint module (`cls.__module__ == imported.__name__`), instantiates them with `client`, and calls `on_load()`. If `on_load()` raises, `on_unload()` is called on the failed instance and all already-loaded instances in the batch are unloaded.
5. `ModuleHandlerRegistry` adds `user_handlers` to `fear_client._user`, and both `bot_handlers` and `secretary_handlers` to `fear_client._bot`, rolling back partially added handlers on failure.

## Built-in System Commands (`modules/system/`)

- `.help` (`USER`) / `/help` (`BOT`, owner-only): renders `module.get_commands(...)` across loaded modules.
- `.reload` (`USER`, `filters.me`): saves `restart_message` and calls `fear.restart()`.
- `.sys [cpu|memory|disk|process|modules|help|restart bot]` (`USER`, `filters.me`): host/process diagnostics and in-place process restart (`os.execv`).
- `.flist` (`SECRETARY` + `BOT`, owner-filtered): interactive FUR catalog browser.
- `.fins <id[@version]>`, `.finsz`, `.finsurl <https-url> [sha256]`, `.fupd <id>`, `.frem <id>`: FUR package lifecycle commands.

## Unimplemented Planned Features (Do Not Use)

Per `PLAN.md` and `AGENT.md`, the following are **roadmap items only** and are not wired in `FearClient`:
- `Module.database_models` / `Module.db` (per-module SQLite engine injection & migrations)
- Module permission enforcement system
- Async `on_load` / `on_unload` or install/update/remove lifecycle hooks
- OS-level sandboxing for module execution
