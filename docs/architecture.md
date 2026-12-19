# FearClient Runtime Architecture

## Repository Layout

```text
main.py                 Application entrypoint
config.py               Environment-backed settings
modules/<id>/main.py    Built-in modules
modules/system/monitoring/ Host/process metric collectors, formatting, and reports
src/client/             User and companion bot clients
src/loader/             Loader orchestration, import management, handler registration
src/fur/                FUR registry, download, archive, dependencies, storage, transactions
src/database.py         Per-module asynchronous SQLite runtime
.data/                  Local sessions and runtime state
```

## Client Model

FearClient runs two Telegram clients:

- `FearUser`: the authenticated user account.
- `FearBot`: the companion bot, with an `owner_id`.

Both clients reference their parent FearClient through `.fear`. The SDK exposes the public client types; client creation and startup are implemented in `src/client/`.

## Module Loading

The loader handles built-in modules and FUR modules. For each imported entrypoint, it finds concrete classes derived from `Module`, instantiates them, and calls synchronous `on_load()` for registration. It then initializes declared module databases and runs `on_load_async()` before clients start.

On reload, clients stop, old async unload hooks and tracked tasks are drained, and the loader creates fresh import namespaces and registers replacements. If replacement loading or database initialization fails, it best-effort recreates the previous module generation and restarts the clients. Rollback cannot undo arbitrary external side effects from module hooks.

## Module Databases

Modules may set `database_models` to their own SQLAlchemy `DeclarativeBase` subclass. FearClient creates `.data/databases/<module_id>.sqlite3`, injects a module-scoped `ModuleDatabase` session factory, and creates the declared tables before async load hooks run. Do not access `Module.db` from synchronous `on_load()`.

Foreign keys are enabled and SQLite's busy timeout is five seconds. A per-file schema version and metadata fingerprint reject schema changes without a migration. No migration framework is currently supported. Database files are preserved when a module is updated or removed; back them up through the persistent `.data` volume.

## FUR Installation

The current FUR flow validates registry metadata, downloads and verifies the archive, validates ZIP paths and manifest, extracts the module, installs dependencies in a version-specific environment, and activates the version only after the transaction succeeds. Failed transactions roll back artifacts created by the attempted install.

The active version map is stored in `.data/fur/installed.json`. Module files and dependency environments are stored separately under versioned paths.

## Dependency Isolation

Each module version has a separate environment for module-specific dependencies. FearClient-provided runtime packages, including the FearModule SDK, Kurigram, SQLAlchemy 2.1.x, aiosqlite, and packaging, are not installed again in each module environment. Their installed dependency chain is shared from the FearClient environment. If a module requires a runtime package that the running FearClient build does not provide, installation is rejected instead of installing a private copy.

The dependency manager checks direct module requirements for runtime-provided distributions against FearClient's installed versions, and rejects lockfiles that resolve any package in the runtime dependency chain to a different runtime version. It asks uv not to install runtime-owned distributions into module environments. The loader appends module environment paths after the existing runtime paths, so older environments containing duplicate packages cannot shadow FearClient's copies. This is import precedence, not an OS-level security boundary.

Module-specific dependencies remain in per-version environments and are exposed to the shared Python process. Python module code and dependency build steps still execute inside the FearClient process with its process privileges. Archive validation prevents unsafe extraction, not malicious Python behavior. Install only modules whose source and dependencies you trust.

## System Commands

- `.sys`: formatted system overview with section-specific command hints.
- `.sys cpu|memory|disk|process|modules`: focused diagnostics.
- `.sys help`: command reference.
- `.sys restart bot`: replace the FearClient process. In Docker, the container's PID 1 is replaced in-place.

The companion bot's administrative commands remain owner-restricted. The system command is registered on the authenticated user client and filtered to messages sent by that account.

## Host Reboot Boundary

The production Compose deployment runs FearClient as an unprivileged user in a read-only container and does not expose the Docker socket or host control interface. A container cannot safely reboot the host OS by itself. Mounting a privileged host-control socket into the current shared-process runtime would also expose that capability to every loaded module, because modules execute in-process. Do not enable host reboot until module isolation and a narrowly scoped, authenticated host-side agent are implemented.

## State and Configuration

- Runtime configuration is loaded from `.env` through Pydantic Settings.
- `.data/sessions` stores Telegram session data.
- `.data/fur/installed.json` stores active FUR versions.
- `.data/databases/<module_id>.sqlite3` stores persistent module data.
- Installed FUR module code lives under `modules/fur/<id>/<version>`.
- Per-version dependency environments live under `.data/module-deps/<id>/<version>`.

Keep `.env` and `.data` private. They may contain credentials and authenticated session data.


## Internal Code Organization

The module loader is split by responsibility:

- `src/loader/loader.py` coordinates discovery, load timing, reload, and rollback.
- `src/loader/imports.py` manages dependency paths, dynamic imports, import-cache cleanup, and module instance lifecycle.
- `src/loader/handlers.py` registers and removes module handlers, including rollback when registration fails.

System monitoring is a package rather than a single implementation file:

- `modules/system/monitoring/platform_metrics.py` contains OS-specific metric readers.
- `modules/system/monitoring/utils.py` contains storage traversal and formatting helpers.
- `modules/system/monitoring/report.py` composes metric data into diagnostic views.
- `modules/system/monitoring/__init__.py` preserves the `SystemMonitor` import surface used by system handlers.
