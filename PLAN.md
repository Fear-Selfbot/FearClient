# FearClient Roadmap

This document tracks planned work for FearClient. Items are ordered by current priority; the order and scope may change as implementation details become clearer.

## 1. Docker deployment

- [x] Add a production-ready Dockerfile.
- [x] Add docker-compose.yml for a simple deployment.
- [x] Persist .data through a Docker volume so Telegram sessions, installed modules, dependency environments, and application state survive container recreation.
- [x] Load credentials and runtime settings from an .env file without baking secrets into the image.
- [x] Configure restart behavior, graceful shutdown, and a health check.

## 2. Install modules from ZIP archives and direct ZIP URLs

Allow installation of module archives without publishing them to FUR first.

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

Extend the built-in System module with a diagnostics interface for the host running FearClient.

- [x] Host metrics: Linux CPU utilization, RAM and swap usage, disk capacity and usage, host uptime, and temperature where exposed; unsupported platform metrics display N/A.
- [x] FearClient process metrics: CPU time/utilization, RSS, runtime uptime, Python thread count, and open file descriptors/handles where supported.
- [x] Module storage metrics: active installed FUR module count, stored module code size, and dependency environment size (cached for 60 seconds).
- [x] Runtime diagnostics: Python and FearClient versions, total/per-module load duration, load timestamp, and the last module-loading error.
- [ ] Network counters: process-level sent/received bytes are not exposed by the current cross-platform standard-library interfaces; report N/A rather than host-wide counters or misleading estimates.
- [x] Add focused command views: .sys, .sys cpu, .sys memory, .sys disk, .sys process, and .sys modules.

Per-module CPU and memory attribution needs separate consideration. A shared Python process does not provide reliable resource accounting for each imported module by default. If per-module execution time is needed, it should be measured through explicit instrumentation of handlers and background tasks rather than presented as exact OS-level CPU usage.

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

## Urgent Fixes

- [x] **Medium — Unrestricted FUR catalog callbacks.** A FUR secretary callback handler accepted callbacks without checking that the sender was the authenticated owner. In a business context, an untrusted user could trigger catalog actions and bot output. Affected component: modules/system/handlers/fur/list.py. Fix: apply the bot owner filter to secretary and bot callback registration and repeat the owner-ID check inside the handler.
- [ ] **High — No module execution sandbox.** Installed module code and dependency build steps execute with FearClient's OS process permissions and can access its files, network, and session credentials. Affected components: src/loader and src/fur/dependencies.py. Impact: a malicious or compromised package can execute arbitrary code as the FearClient process. Recommended fix: design process/container isolation with restricted filesystem, network, and IPC capabilities; archive validation alone cannot mitigate this risk.

## Notes

- This roadmap describes planned work, not currently available functionality.
- Existing FUR installation and runtime behavior should remain backward-compatible unless a change is explicitly required and documented.
- Security-sensitive operations, especially archive extraction, dependency installation, and module data access, must preserve isolation and rollback guarantees.
- **Direct HTTPS downloader compatibility:** the custom connection must accept the `check_hostname` argument forwarded by `urllib.request.HTTPSHandler` on Python 3.14 and apply it to the SSL context rather than forwarding it to `http.client.HTTPSConnection`. Keep the DNS-pinned connection behavior and avoid depending on private socket timeout constants.
- **Local verification note:** the project maintainer reports that the Python 3.14 downloader/runtime issues are now resolved and the implementation works in their environment. This is a user-reported runtime confirmation, not evidence that the automated test suite or CI was run.