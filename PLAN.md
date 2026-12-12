# FearClient Roadmap

This document tracks planned work for FearClient. Items are ordered by current priority; the order and scope may change as implementation details become clearer.

## 1. Docker deployment

- [x] Add a production-ready Dockerfile.
- [x] Add docker-compose.yml for a simple deployment.
- [x] Persist .data through a Docker volume so Telegram sessions, installed modules, dependency environments, and application state survive container recreation.
- [x] Load credentials and runtime settings from an .env file without baking secrets into the image.
- [x] Configure restart behavior, graceful shutdown, and a health check.

## 2. Install modules from ZIP archives and direct ZIP URLs

- [x] Accept direct HTTPS ZIP URLs through .finsurl <url> [sha256] while preserving the existing .fins <module_id[@version]> registry flow.
- [x] Add .finsz, which creates a one-time prompt and accepts a ZIP only as a reply to that exact prompt.
- [x] Reuse the existing archive validation, manifest validation, locked dependency installation, transactional activation, and rollback pipeline.
- [x] Enforce archive size limits and reject unsafe paths, symlinks, special files, malformed manifests, and invalid module entrypoints.
- [x] Verify SHA-256 when the installer receives a checksum; calculate a digest for archives without a supplied checksum.
- [x] Restrict direct URL downloads to HTTPS on the default port, reject non-public destination addresses, validate redirects, and enforce download size limits.
- [x] Derive stable module IDs and versions from the validated manifest. Support normal removal through .frem; standalone ZIP/URL modules are updated by installing a newer archive with the same ID.
- [x] Keep built-in system commands restricted to the authenticated owner and enforce owner checks inside FUR callback handlers.
- [x] Add tests for archive inspection, ZIP installation, URL installation, and URL destination restrictions.

Security boundary: archive validation and network restrictions do not sandbox Python code. Installed modules and dependency build steps execute with FearClient's process permissions. Only install source code and dependencies you trust. A locally calculated SHA-256 is not proof of publisher identity; use a checksum obtained through a trusted channel when authenticity matters.

## 3. System monitoring

- [x] Host metrics: Linux CPU utilization, RAM and swap usage, disk capacity and usage, host uptime, and temperature where exposed; unsupported platform metrics display N/A.
- [x] FearClient process metrics: CPU time/utilization, RSS, runtime uptime, Python thread count, and open file descriptors/handles where supported.
- [x] Module storage metrics: active installed FUR module count, stored module code size, and dependency environment size (cached for 60 seconds).
- [x] Runtime diagnostics: Python and FearClient versions, total/per-module load duration, load timestamp, and the last module-loading error.
- [x] Network counters: process-level sent/received bytes are not reliably exposed by the current cross-platform runtime; report N/A rather than host-wide counters or misleading estimates.
- [x] Add focused command views: .sys, .sys cpu, .sys memory, .sys disk, .sys process, and .sys modules.
- [x] Improve the Telegram report layout with Markdown, restrained icons, inline command hints, and a command reference.
- [x] Add a process-level FearClient restart command.

Host OS reboot integration is not exposed. The current in-process module architecture cannot safely expose a privileged host-control socket: any loaded module would inherit access to it. Revisit only after module execution isolation and a dedicated authenticated host-side agent exist.

Per-module CPU and memory attribution needs separate consideration. A shared Python process does not provide reliable resource accounting for each imported module by default. If per-module execution time is needed, it should be measured through explicit instrumentation of handlers and background tasks rather than presented as exact OS-level CPU usage.

## 4. Module Database API

### Goals and architecture

- [ ] Use SQLAlchemy 2.x ORM models as the module-facing data model.
- [ ] Use SQLite as the initial storage backend with asynchronous access through aiosqlite.
- [ ] Store one SQLite database per module at .data/databases/<module_id>.sqlite3.
- [ ] Reuse the existing Docker fear-data volume; do not introduce a separate database container or service for SQLite.
- [ ] Keep database runtime implementation in FearClient and expose only stable, typed contracts through the fearModule SDK.
- [ ] Give every module its own declarative model registry/metadata and database file. Do not rely on SQLite schemas for namespacing; SQLite does not support independent schemas in the way PostgreSQL does.
- [ ] Define a stable module identity for database paths. Never derive paths directly from unvalidated display names or user-controlled strings.

### Public module API and model registration

- [ ] Design the public Module.db contract in fearModule, including typed access to an async session factory and an explicit model-registration mechanism.
- [ ] Allow modules to declare SQLAlchemy 2.x declarative models in their own module package and register their Base/metadata with the runtime.
- [ ] Define the supported session and transaction usage pattern, including commit, rollback, context-manager cleanup, and error propagation.
- [ ] Define whether the runtime provides a per-module declarative base helper or expects modules to define their own DeclarativeBase. Prefer a small SDK contract and avoid leaking Database Manager internals.
- [ ] Pin and manage the SQLAlchemy runtime version in FearClient. Define a compatibility policy for FUR modules so per-module dependency environments cannot silently shadow the runtime SQLAlchemy installation with incompatible versions.
- [ ] Keep SQLAlchemy as a FearClient runtime dependency rather than requiring each module to install a private ORM runtime.

### Runtime implementation and loader integration

- [ ] Add aiosqlite to FearClient dependencies and synchronize pyproject.toml with uv.lock. SQLAlchemy 2.1.x is already a FearClient runtime dependency.
- [ ] Implement a DatabaseManager responsible for database paths, async engines, session factories, model metadata, and resource disposal.
- [ ] Create the database directory under config.DATA_DIR and ensure file permissions are appropriately restrictive.
- [ ] Register model metadata and create missing tables before a module can use its database.
- [ ] Integrate database initialization with ModuleLoader without performing blocking database work inside the current synchronous Module.on_load().
- [ ] Define deterministic initialization and teardown order for module load, failed load, reload, normal shutdown, and process restart.
- [ ] Dispose async engines and close outstanding sessions when a module is unloaded; prevent stale sessions from being reused after reload.
- [ ] Ensure a failure while initializing a module database participates in the loader's existing rollback behavior and does not leave partially registered handlers or leaked connections.

### Schema migrations and data lifecycle

- [ ] Define a per-module schema version and a migration contract before supporting schema-changing module updates.
- [ ] Evaluate Alembic for programmatic, per-module migrations and define how migration scripts are packaged, discovered, validated, and executed.
- [ ] Run migrations transactionally where SQLite permits; define recovery behavior for failed migrations and preserve a restorable pre-migration backup.
- [ ] Never treat SQLAlchemy metadata.create_all() as a migration system: it creates missing tables but does not safely evolve existing schemas.
- [ ] Preserve module data when a module is updated or uninstalled by default. Make permanent data deletion an explicit, separately confirmed operation.
- [ ] Define backup and restore behavior for individual databases and the complete .data directory.
- [ ] Define behavior for corrupt databases, incompatible schema versions, interrupted migrations, and modules that are downgraded to an older version.

### Reliability, isolation, and validation

- [ ] Define SQLite connection settings, including foreign-key enforcement, busy timeout, and an appropriate journal mode after validating behavior on the target Docker volume/filesystem.
- [ ] Keep transactions short and document SQLite's single-writer limitations; do not assume multiple concurrent writers behave like a server database.
- [ ] Prevent one module from accidentally receiving another module's session factory, engine, metadata, or database path.
- [ ] Document that separate database files provide data organization and reduce accidental cross-module access, but do not provide a security sandbox while modules execute in the same process.
- [ ] Add tests for model registration, CRUD operations, transactions, module isolation, persistence after restart, concurrent access, reload cleanup, migration success/failure, backup/restore, and module removal.
- [ ] Document the module database API and add working examples to FearModule documentation and the module template.

Implementation order:
1. Finalize the SDK contract and SQLAlchemy/FUR dependency compatibility policy.
2. Implement the SQLite DatabaseManager and model registration for a single module.
3. Integrate asynchronous database initialization and cleanup with the loader/lifecycle.
4. Add schema versioning and migrations before enabling schema-changing module updates.
5. Add backups, removal policy, tests, documentation, and template examples.

Initial scope decision: use one SQLite file per module inside the existing persistent .data volume. This avoids introducing a database service, keeps backups/removal scoped to a module, and provides a clear ownership boundary. Re-evaluate only if operational evidence shows that managing multiple SQLite files is a problem.

## 5. Module Lifecycle API

- [ ] Define hooks for installation, startup/load, shutdown/unload, update, and removal.
- [ ] Specify which hooks run during fresh installation, version changes, failed installation, rollback, and normal client shutdown.
- [ ] Define whether hooks are synchronous or asynchronous and how timeouts/errors are handled.
- [ ] Guarantee predictable hook ordering and cleanup behavior.
- [ ] Document the lifecycle contract and add tests for successful and failed transitions.
- [ ] Coordinate async lifecycle design with Database API initialization: modules must not access the database before its engine, model metadata, and migrations are ready.
- [ ] Ensure unload/reload hooks can release database sessions, transactions, engines, and background tasks deterministically.

## Urgent Fixes

- [x] **High — Monolithic loader and system monitoring architecture.** `src/loader/loader.py` and `modules/system/monitoring.py` mixed module orchestration, imports, handler lifecycle, OS metric collection, storage inspection, caching, formatting, and report composition. Refactored on branch `refactor/loader-monitoring-architecture`: split loader orchestration into `src/loader/loader.py`, import/path and module-instance management into `src/loader/imports.py`, and handler registration/rollback into `src/loader/handlers.py`. Converted system monitoring into a package with `platform_metrics.py`, `utils.py`, and `report.py`, while preserving the `SystemMonitor` import surface. Updated architecture documentation and CI formatting coverage, added focused tests, and retained compatibility delegates for existing loader helper calls. Verification: CI run #75 passed (42 tests, Ruff lint, Ruff format).
- [x] **High — Shared runtime dependencies are duplicated in FUR environments.** The current dependency manager runs `uv sync` into a separate environment for every module version, and the loader prepends those environments' `site-packages` directories to the shared process `sys.path`. As a result, packages already provided by FearClient, especially Kurigram and SQLAlchemy (and potentially their SDK dependency chain), are installed repeatedly and can shadow the runtime's versions with incompatible copies. Affected components: `src/fur/dependencies.py`, `src/loader/loader.py`, FUR dependency metadata/lockfiles, and `docs/module-development.md` / `docs/architecture.md`. Impact: unnecessary installation time and disk usage, duplicated libraries in each module environment, and import/version conflicts inside the shared FearClient process. Implemented on branch fix/runtime-dependency-isolation: define an explicit runtime-provided package set owned by FearClient; exclude runtime packages (FearModule, Kurigram, SQLAlchemy, packaging) and their installed dependency chain from per-module installation; validate direct requirements and every matching runtime package in the module lockfile against FearClient's installed versions; ensure both module environment paths and temporary module source roots cannot shadow runtime imports; keep genuinely module-specific dependencies isolated. Added tests for install plans, incompatible direct and transitive lock versions, and import precedence. Updated module-development and architecture docs. SQLAlchemy 2.1.x is now an explicit FearClient dependency; FearModule remains pinned to v0.4.4.
- [x] **Medium — Unrestricted FUR catalog callbacks.** A FUR secretary callback handler accepted callbacks without checking that the sender was the authenticated owner. Affected component: modules/system/handlers/fur/list.py. Fix: apply the bot owner filter to secretary and bot callback registration and repeat the owner-ID check inside the handler.
- [x] **Medium — Kurigram unknown RPC diagnostics fail under Docker's read-only root.** Kurigram's `pyrogram/errors/rpc_error.py` appends unrecognized Telegram RPC errors to `Path("unknown_errors.txt")` in the current working directory. With Compose's `read_only: true`, that write raises `OSError`; Kurigram's session retry loop then treats the logging failure as a retryable transport error, masking the original RPC error and retrying the request. Affected components: `Dockerfile`, `docker-compose.yml`, and `docs/DOCKER.md`. Fix: create `/app/unknown_errors.txt` as a symlink to `/app/.data/unknown_errors.txt`, which is on the existing persistent writable volume. This preserves the read-only root and keeps the diagnostic log across container recreation. No Kurigram source changes were made because FearClient does not own that repository. Source inspection confirms the failure path; Docker image/runtime verification is still pending.
- [ ] **High — No module execution sandbox.** Installed module code and dependency build steps execute with FearClient's OS process permissions and can access its files, network, and session credentials. Affected components: src/loader and src/fur/dependencies.py. Impact: a malicious or compromised package can execute arbitrary code as the FearClient process. Recommended fix: design process/container isolation with restricted filesystem, network, and IPC capabilities; archive validation alone cannot mitigate this risk.

## Notes

- This roadmap describes planned work, not currently available functionality.
- Existing FUR installation and runtime behavior should remain backward-compatible unless a change is explicitly required and documented.
- Security-sensitive operations, especially archive extraction, dependency installation, and module data access, must preserve isolation and rollback guarantees.
- **Direct HTTPS downloader compatibility:** the custom connection must accept the check_hostname argument forwarded by urllib.request.HTTPSHandler on Python 3.14 and apply it to the SSL context rather than forwarding it to http.client.HTTPSConnection. Keep the DNS-pinned connection behavior and avoid depending on private socket timeout constants.
- **Local verification note:** the project maintainer reports that the Python 3.14 downloader/runtime issues are now resolved and the implementation works in their environment. This is a user-reported runtime confirmation, not evidence that the automated test suite or CI was run.
