# FearClient Runtime Architecture

## Repository Layout

```text
main.py                 Application entrypoint
config.py               Environment-backed settings
modules/<id>/main.py    Built-in modules
src/client/             User and companion bot clients
src/loader/             Module discovery, imports, handler registration
src/fur/                FUR registry, download, archive, dependencies, storage, transactions
.data/                  Local sessions and runtime state
```

## Client Model

FearClient runs two Telegram clients:

- `FearUser`: the authenticated user account.
- `FearBot`: the companion bot, with an `owner_id`.

Both clients reference their parent FearClient through `.fear`. The SDK exposes the public client types; client creation and startup are implemented in `src/client/`.

## Module Loading

The loader handles two sources:

1. Built-in modules: discovers `modules/*/main.py`.
2. FUR modules: reads the active module/version map, loads each manifest-declared entrypoint from the installed version directory.

For each imported entrypoint, the loader finds concrete classes derived from `Module`, instantiates them, and calls synchronous `on_load()`. Commands added through `self.add_commands()` populate user, bot, and secretary handler collections. The loader registers those handlers on the matching Telegram client.

On reload, the loader creates fresh import namespaces, removes old handlers, loads new instances, and attempts to restore the previous handlers if registration fails. `on_unload()` is called for replaced instances.

## FUR Installation

The current FUR flow is:

1. Fetch and validate the registry.
2. Resolve a module ID and version.
3. Download the versioned ZIP and verify its registry SHA-256.
4. Validate ZIP paths, file types, sizes, manifest, and entrypoint.
5. Extract into a staging/target version directory.
6. Install dependencies using the module's locked `uv.lock` in an isolated environment.
7. Activate the version only after extraction and dependency installation succeed.
8. Roll back artifacts created by a failed transaction.

The active version map is stored in `.data/fur/installed.json`. Module files and dependency environments are stored separately under versioned paths. Updating a module does not activate the new version until its installation transaction succeeds.

## Dependency Isolation

Each module version has a separate environment. The runtime exposes active module environments to the shared Python process when loading modules. This reduces dependency conflicts, but it is not an OS-level security sandbox: Python module code runs inside the FearClient process with its process privileges.

## Commands

The built-in System module currently provides help/reload and FUR management commands:

- `.help`, `.reload`
- `.flist`, `.fins <module_id[@version]>`
- `.fupd [module_id]`, `.frem <module_id>`

The companion bot provides FUR management commands with a slash prefix and owner filtering.

## State and Configuration

- Runtime configuration is loaded from `.env` through Pydantic Settings.
- `.data/sessions` stores Telegram session data.
- `.data/fur/installed.json` stores active FUR versions.
- Installed FUR module code lives under `modules/fur/<id>/<version>`.
- Per-version dependency environments live under `.data/module-deps/<id>/<version>`.

Keep `.env` and `.data` private. They may contain credentials and authenticated session data.

## Non-Goals of the Current Runtime

The roadmap mentions Docker deployment, system monitoring, direct ZIP URL installation, a module Database API, and expanded lifecycle hooks. These are planned work, not current runtime features.