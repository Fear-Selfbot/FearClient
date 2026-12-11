# FearClient Module Development

This guide describes the module API currently implemented by FearClient and the `fearModule` SDK.

## Start Here

Use the [official module template](https://github.com/Fear-Selfbot/Fear-Module-Template). It already contains the expected layout, SDK dependency, manifest, lockfile, example handler, and ZIP build script.

A module is a Python package with a class derived from `fearModule.Module`. FearClient imports the configured entrypoint, creates module classes, calls `on_load()`, and registers the handlers collected by the module.

## Minimal Module

```python
# main.py
from fearModule import FearClient, Module
from handlers import example


class Example(Module):
    name = "Example"
    version = "1.0.0"
    author = "Your Name"

    def __init__(self, client: FearClient) -> None:
        super().__init__(client)

    def on_load(self) -> None:
        self.add_commands([example.command])

    def on_unload(self) -> None:
        pass
```

The entrypoint must define the concrete `Module` subclass. Keep helper classes in other files and import them as needed.

## Commands and Handlers

```python
# handlers/example.py
from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message


async def example_handler(client: Client, message: Message) -> None:
    user = Module.castUser(client)
    await message.edit("Example command")


command = Command(
    "example",
    ".",
    "Example command",
    ClientType.USER,
)
command.add_handler(
    MessageHandler(example_handler, command.filter & filters.me)
)
```

Register commands in `on_load()` with `self.add_commands(command)` or `self.add_commands([command_a, command_b])`.

Supported command client types:

- `ClientType.USER`: handlers are registered on the Telegram user client.
- `ClientType.BOT`: handlers are registered on the companion bot.
- `ClientType.SECRETARY`: business/secretary handlers are registered on the companion bot.

Use the appropriate Pyrogram handler and filters. For bot commands, restrict actions to the owner where appropriate. Do not assume a handler is owner-only unless its filter enforces that.

Use `Module.castUser(client)` or `Module.castBot(client)` when a handler needs the corresponding Fear client type. Both expose the parent FearClient as `.fear`.

## Runtime and Lifecycle

- `on_load(self) -> None` is called when the module instance is created. It is synchronous.
- `on_unload(self) -> None` is called when the runtime unloads or replaces the module. It is synchronous.
- The current SDK does not define async lifecycle hooks.
- Register handlers through `Command` and `add_commands`; do not add handlers directly during module import.
- Clean up resources created by the module: cancel tasks, close sessions, remove external listeners, and stop background workers.
- Keep module import side effects minimal. Runtime reload imports a fresh module generation, but external resources still require explicit cleanup.

## Dependencies

Each FUR module version receives its own environment for genuinely module-specific dependencies. Packages already provided by FearClient are shared from the application environment instead of being installed again for every module.

The runtime-provided package set includes the FearModule SDK, Kurigram, SQLAlchemy 2.1.x, and packaging, together with their installed dependency chain. These packages are installed once in the FearClient environment and are not copied into per-module environments. If a module requires a runtime package that the running FearClient build does not provide, installation fails with a compatibility error rather than silently installing a competing copy.

Declare third-party packages that are not provided by FearClient in `pyproject.toml`, then update and commit `uv.lock`:

```bash
uv add package-name
uv lock
uv sync --locked
```

The installer validates direct requirements for runtime-provided packages against FearClient's installed versions and rejects lockfiles that resolve any package in the runtime dependency chain to a different version. Installed runtime distributions are excluded from the module environment. Keep the SDK requirement compatible with the FearClient release used by the deployment. Do not pin a module to a newer SDK API than the runtime provides.

Use Python >= 3.14, matching the current projects. Pin the SDK to a released tag.

## Installing a Module

- `.fins <module_id[@version]>` installs a release from FUR.
- `.finsz` asks for a ZIP archive. Reply to the generated prompt with the archive; unrelated documents and replies to other messages are ignored.
- `.finsurl <https://host/path/module.zip> [sha256]` installs a direct ZIP URL. The URL must use HTTPS on the default port and resolve only to public IP addresses. Redirect destinations are checked too. The optional SHA-256 must be a 64-character lowercase hexadecimal digest.
- `.frem <module_id>` removes an installed module regardless of whether it came from FUR, a ZIP upload, or a URL.

ZIP and URL installs take the module ID and version from `fear-module.json`. They use the same archive validation, locked dependency installation, transactional activation, and rollback as FUR packages. `.fupd` obtains releases from FUR only; to update a module installed from a standalone archive, install a newer archive with the same module ID. A checksum calculated locally is not proof of publisher identity. Verify the source and checksum through a trusted channel before installation.

**Security boundary:** module Python code and dependency build steps are not sandboxed. Module code runs with FearClient's process permissions and may access the same files, network, and credentials available to the process. ZIP validation protects extraction paths and resource limits; it cannot make untrusted code safe.

## FUR Manifest

Every publishable archive must contain `fear-module.json` at its root. Required fields:

| Field | Meaning |
| --- | --- |
| `id` | Unique lowercase ID; letters/digits separated by single hyphens |
| `name` | Display name |
| `version` | Strict `MAJOR.MINOR.PATCH` version |
| `author` | Author or maintainer |
| `description` | Short description |
| `entrypoint` | Relative path to the module Python entrypoint |
| `min_fear_version` | Minimum supported FearClient version |
| `license` | License identifier/name |

Optional fields: `max_fear_version`, `homepage`, `repository`, and `keywords`. Unknown manifest fields are rejected. See the [FUR manifest schema](https://github.com/Fear-Selfbot/Fear-User-Repository/blob/main/schemas/module.schema.json).

## Build and Publish

The template build script validates the manifest and required files, checks `uv.lock`, tests production dependency installation in a temporary environment, builds a ZIP, and prints its SHA-256:

```bash
uv sync
uv run scripts/build.py
```

The default output is `dist/<module-id>/<version>.zip`. Submit the ZIP and registry update through a Pull Request to [Fear User Repository](https://github.com/Fear-Selfbot/Fear-User-Repository). Follow its [contribution guide](https://github.com/Fear-Selfbot/Fear-User-Repository/blob/main/CONTRIBUTING.md).

## Important Boundaries

The following are not implemented yet: module Database API, module permissions, and extended install/update/remove lifecycle hooks. Do not write modules against these planned interfaces.