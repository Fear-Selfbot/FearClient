# Agent Guide

Read the relevant short guide before changing code:

- [Module development](docs/module-development.md): module structure, SDK usage, commands, packaging.
- [Runtime architecture](docs/architecture.md): loading, clients, FUR installation, and runtime boundaries.

## Project Rules

- Python >= 3.14. Use `uv`; keep `pyproject.toml` and `uv.lock` synchronized.
- `fearModule` is the public SDK contract. FearClient implements the runtime. Do not duplicate or casually change SDK contracts here.
- Built-in modules live in `modules/<id>/main.py`. FUR modules use the manifest entrypoint.
- Use `Module`, `Command`, and `ClientType` from `fearModule`. Register handlers through `self.add_commands()`.
- Keep module load/unload safe. Release handlers, tasks, listeners, and other resources in `on_unload()`.
- FUR installs must preserve archive validation, SHA-256 verification, isolated dependency environments, transactional activation, and rollback.
- Do not treat planned roadmap items as implemented APIs. In particular, Database API, direct ZIP URL installation, permissions, and expanded lifecycle hooks are not currently available.

## Validation

Run the narrowest relevant checks, then:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Do not claim checks passed unless they were actually run. Avoid unrelated refactors and preserve existing behavior.