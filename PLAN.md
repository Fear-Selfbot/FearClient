# FearClient Roadmap

This document tracks planned work for FearClient. Items are ordered by current priority; the order and scope may change as implementation details become clearer.

## 1. Docker deployment

- [ ] Add a production-ready `Dockerfile`.
- [ ] Add `docker-compose.yml` for a simple deployment.
- [ ] Persist `.data` through a Docker volume so Telegram sessions, installed modules, dependency environments, and application state survive container recreation.
- [ ] Load credentials and runtime settings from an `.env` file without baking secrets into the image.
- [ ] Configure restart behavior, graceful shutdown, and a health check.

## 2. System monitoring

Extend the built-in System module with a diagnostics interface for the host running FearClient.

- [ ] Host metrics: CPU utilization, RAM and swap usage, disk capacity and usage, uptime, and temperature where the platform exposes it.
- [ ] FearClient process metrics: CPU and memory usage, process uptime, thread count, and open file descriptors/handles where supported.
- [ ] Module storage metrics: installed module count, module code size, and dependency environment size.
- [ ] Runtime diagnostics: Python and FearClient versions, module load duration, and module loading/runtime errors.
- [ ] Network counters: bytes sent and received by the process, where they can be collected reliably.
- [ ] Add focused command views, for example `.sys`, `.sys cpu`, `.sys memory`, `.sys disk`, and `.sys modules`.

Per-module CPU and memory attribution needs separate consideration. A shared Python process does not provide reliable resource accounting for each imported module by default. If per-module execution time is needed, it should be measured through explicit instrumentation of handlers and background tasks rather than presented as exact OS-level CPU usage.

## 3. Install modules from direct ZIP URLs

Allow users to install a module archive without publishing it to FUR first.

- [ ] Accept a direct ZIP URL in the module installation flow while preserving the existing FUR identifier/version flow.
- [ ] Reuse the existing installation pipeline: download, archive validation, manifest validation, dependency installation, transactional activation, and rollback.
- [ ] Verify SHA-256 when a trusted checksum is provided.
- [ ] Apply the same archive safety restrictions to URL-based packages as to FUR packages.
- [ ] Define how URL-installed modules receive stable identifiers and how reinstall/update/removal work when no FUR registry entry exists.
- [ ] Keep module build and validation requirements consistent with the existing FUR module format.

## 4. Module Database API

Provide modules with a supported way to persist their own data without exposing FearClient's internal storage or another module's data.

- [ ] Design a public database interface in the fearModule SDK.
- [ ] Give each module an isolated storage namespace.
- [ ] Support basic asynchronous operations such as get, set, delete, and listing stored keys.
- [ ] Define serialization rules, supported value types, and error behavior.
- [ ] Handle module removal, upgrades, backups, and data migrations without silently losing user data.
- [ ] Document the API and add tests for isolation and persistence.

The storage backend is intentionally undecided. Per-module SQLite databases and a shared database with strict module namespaces are both candidates; the implementation should be selected after evaluating isolation, migration, backup, and maintenance requirements.

## 5. Module Lifecycle API

Expand the module SDK lifecycle so modules can react to installation and runtime events through documented hooks.

- [ ] Define hooks for installation, startup/load, shutdown/unload, update, and removal.
- [ ] Specify which hooks run during fresh installation, version changes, failed installation, rollback, and normal client shutdown.
- [ ] Define whether hooks are synchronous or asynchronous and how timeouts/errors are handled.
- [ ] Guarantee predictable hook ordering and cleanup behavior.
- [ ] Document the lifecycle contract and add tests for successful and failed transitions.

## Notes

- This roadmap describes planned work, not currently available functionality.
- Existing FUR installation and runtime behavior should remain backward-compatible unless a change is explicitly required and documented.
- Security-sensitive operations, especially archive extraction, dependency installation, and module data access, must preserve isolation and rollback guarantees.
