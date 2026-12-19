# Agent Guide

Read the relevant short guide before changing code:

- [Agent skill](.agents/skills/fear-selfbot/SKILL.md): end-to-end AI agent workflow for FearClient, modules, Kurigram HTML, and FUR packaging.
- [Module development](docs/module-development.md): module structure, SDK usage, commands, packaging.
- [Runtime architecture](docs/architecture.md): loading, clients, FUR installation, and runtime boundaries.

## Project Rules

- Python >= 3.14. Use `uv`; keep `pyproject.toml` and `uv.lock` synchronized.
- `fearModule` is the public SDK contract. FearClient implements the runtime. Do not duplicate or casually change SDK contracts here.
- Before implementing or changing module-facing code, **always inspect the current FearModule API documentation and relevant source code**. At minimum, check `FearModule/docs/api.md`; inspect the corresponding implementation when behavior or typing matters. Never assume an API exists based on memory, Pyrogram, old examples, or planned roadmap items. If the required API is missing, propose an SDK change instead of inventing a workaround.
- Built-in modules live in `modules/<id>/main.py`. FUR modules use the manifest entrypoint.
- Use `Module`, `Command`, and `ClientType` from `fearModule`. Register handlers through `self.add_commands()`.
- In command handlers, use `Module.castUser(client)` or `Module.castBot(client)` when the handler needs the corresponding typed Fear client. These return `FearUser` and `FearBot` respectively. They are typing casts, not runtime validation or authorization checks; enforce ownership and permissions separately through filters and handler-level checks.
- Keep module load/unload safe. Release synchronous resources in `on_unload()` and asynchronous resources in `on_unload_async()`.
- Declare SQLAlchemy models with `Module.database_models`; FearClient injects `Module.db` before async load hooks. Schema changes require a migration, which is not currently supported.
- FUR installs must preserve archive validation, SHA-256 verification, isolated dependency environments, transactional activation, and rollback.
- Do not treat planned roadmap items as implemented APIs. Module permissions and install/update/remove lifecycle hooks are not currently available.

## Validation

Run the narrowest relevant checks, then:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Do not claim checks passed unless they were actually run. Avoid unrelated refactors and preserve existing behavior.