# FUR Packaging, Validation, and Publishing

Verified against `FearClient/src/fur/`, `Fear-Module-Template`, and `Fear-User-Repository`.

## `fear-module.json` Schema

Required root fields (unknown fields are rejected by `ModuleManifest` with `extra="forbid"`):

| Field | Rule |
| --- | --- |
| `id` | `^[a-z0-9]+(?:-[a-z0-9]+)*$`, length 1..64 |
| `name` | string, length 1..100 |
| `version` | strict `MAJOR.MINOR.PATCH` (`^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$`) |
| `author` | string, length 1..100 |
| `description` | string, length 1..500 |
| `entrypoint` | safe relative `.py` path (no leading `/`, no `..`) |
| `min_fear_version` | strict `MAJOR.MINOR.PATCH` |
| `license` | string, length 1..64 |

Optional fields: `max_fear_version` (non-null semver), `homepage` (URI), `repository` (URI), `keywords` (unique list, max 20 items, 1..32 chars each).

## Archive Constraints (`src/fur/archive.py`)

- Required root files: `fear-module.json`, `pyproject.toml`, `uv.lock`, plus the manifest `entrypoint`.
- Limits: max archive size `100 MiB`, max `500` files, max extracted total `100 MiB`, max single file `25 MiB`, max compression ratio `200:1`.
- Security rejections: symlinks, special files, path traversal (`..` or absolute paths), case-insensitive duplicate entries, Windows reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1..9`, `LPT1..9`), and any compression other than `ZIP_STORED` or `ZIP_DEFLATED`.

## Runtime Dependency Validation (`src/fur/dependencies.py`)

`FearClient` inspects `pyproject.toml` and `uv.lock` before running `uv sync`:

1. Computes `runtime_packages` from `RUNTIME_PACKAGE_ROOTS = {"aiosqlite", "fearmodule", "kurigram", "packaging", "sqlalchemy"}` plus all transitive installed distributions.
2. Checks direct requirements in `[project.dependencies]` that match `runtime_packages` against FearClient's installed version.
3. Checks **every** `[[package]]` in `uv.lock` whose name is in `runtime_packages` — `locked_version` must equal `runtime_version` exactly.
4. Runs `uv sync --locked --no-dev --no-install-project` with `--no-install-package <pkg>` for every runtime package.

If a module fails installation with `Module lockfile resolves runtime dependency X==A, but FearClient provides X==B`:
- Align the module's `[tool.uv.sources]` / constraints with FearClient's version and run `uv lock --upgrade-package <pkg>` before rebuilding.

## Building & Installing Locally

```bash
uv lock
uv run build          # or: uv run scripts/build.py
```

Outputs `dist/<id>/<version>.zip` and prints its SHA-256. Install in FearClient using `.finsz` (reply to prompt with the `.zip`) or `.finsurl <https://...> [sha256]` (HTTPS on default port 443, public IPs only).

## Publishing to `Fear-User-Repository`

1. Copy the final archive to `modules/<id>/<version>.zip` (never modify an existing published version).
2. Add the version + SHA-256 to `registry.json` (update `latest` if it is the newest stable release).
3. Validate locally in a clone of `Fear-User-Repository`:

```bash
uv sync
uv run python scripts/validate.py
```

4. Open a PR to `Fear-User-Repository` with module ID, version, source repo, tested FearClient version, and SHA-256.
