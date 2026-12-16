# Docker deployment

## Requirements

- Docker Engine with the Compose plugin.
- `uv` and Python 3.14 or newer.

## Create an account

The tracked `docker-compose.yml` intentionally has no FearClient services. This keeps local account definitions and credentials out of commits. Generate a service and its private environment file by running:

```bash
uv run scripts/accounts.py -A personal
```

The name is used as the service suffix, so `personal` creates `FearClient-personal`. Names may contain letters, digits, dots, underscores, and hyphens; each name can be created only once.

Edit `.accounts/personal.env` and set `API_ID`, `API_HASH`, `PHONE`, and `NAME` (and optional proxy settings) using `.env.example` as a reference. Two-step verification passwords are requested during Telegram sign-in and are not stored in the environment file. `.accounts/` and `docker-compose.override.yml` are ignored by Git. Keep credentials private.

Authorize the account before bringing up the long-running service:

```bash
uv run scripts/login.py personal
```

The script runs the QR authorization inside a temporary container using the account's persistent session volume; scan the displayed QR code and enter the two-step verification password if prompted. It requires an interactive terminal. Then start and inspect the account:

```bash
docker compose up -d --build
docker compose logs -f FearClient-personal
docker compose ps
```

If you skip the separate login step, the application will perform QR authorization on first startup; attach to the service terminal to complete any interactive prompts. Account session, FUR state, and installed modules persist in account-specific named volumes. To add another account, run `uv run scripts/accounts.py -A <name>`, configure `.accounts/<name>.env`, authorize with `uv run scripts/login.py <name>`, and start Compose again.

## Remove an account

Remove a service and its local environment file with:

```bash
uv run scripts/accounts.py -R personal
```

The script stops and removes the account's container, removes its service and volume declarations from the local override, and deletes its `.accounts/personal.env`. Named Docker volumes are intentionally retained, so account sessions and data are not lost. Delete those volumes separately only when you explicitly want to erase the account's persistent state.

To stop containers without deleting account data:

```bash
docker compose down
```

**Do not use `docker compose down -v` unless you intend to delete the persisted sessions, FUR state, dependency environments, and installed FUR module files.**

## Runtime details

Each account gets independent `fear-data-<name>` and `fear-fur-modules-<name>` volumes. The FUR module files are stored outside `.data`, so both volumes are needed to preserve consistent state.

The application runs as an unprivileged user. The root filesystem is read-only; writable runtime data is limited to the named volumes and `/tmp`. Kurigram's `unknown_errors.txt` diagnostic file is linked into `.data`, so unknown Telegram RPC errors are recorded persistently without making the application root writable.

The health check verifies that the expected `python main.py` process is running as PID 1. It checks process liveness, not Telegram connectivity. Docker sends `SIGTERM` and allows 30 seconds for connected clients to stop.
