# Docker deployment

## Requirements

- Docker Engine with the Compose plugin.
- A configured `.env` file (see `.env.example`).

## Configure and start

```bash
cp .env.example .env
```

Set `API_ID`, `API_HASH`, `PHONE`, `PASSWORD`, and `NAME` in `.env`, then build and start:

```bash
docker compose up -d --build
docker compose logs -f FearClient
```

The first startup performs Telegram QR authentication. Follow the QR code printed in the container logs. Once authentication completes, the session is kept in the `fear-data` volume and is reused after restarts.

after scanning QR-Code use

```bash
docker attach FearClient
```

And enter your account password.

## Operations

```bash
docker compose ps
docker compose logs -f fearclient
docker compose restart fearclient
docker compose down
```

`docker compose down` removes the container and network but keeps named volumes. **Do not use `docker compose down -v` unless you intend to delete the persisted Telegram sessions, FUR state, dependency environments, and installed FUR module files.**

Rebuild after changing the application image:

```bash
docker compose up -d --build
```

## Persistent data

Compose creates two named volumes:

- `fear-data`: `.data`, including Telegram sessions, FUR state, and isolated dependency environments.
- `fear-fur-modules`: `modules/fur`, containing installed FUR module source files.

Both are required. The FUR module files are stored outside `.data` by the current runtime, so persisting only `.data` would leave the installed-module state inconsistent after container recreation.

The application runs as an unprivileged user. The root filesystem is read-only; writable runtime data is limited to the named volumes and `/tmp`. Kurigram's `unknown_errors.txt` diagnostic file is linked into `.data`, so unknown Telegram RPC errors are recorded in the persistent `fear-data` volume without making the application root writable.

## Health check and shutdown

The health check verifies that the expected `python main.py` process is running as PID 1. It is a process-liveness check, not a Telegram connectivity check; the current runtime does not expose a readiness endpoint.

Docker sends `SIGTERM` and allows 30 seconds for the Telegram clients to stop. The application handles `SIGTERM` and `SIGINT` by stopping connected clients before the event loop exits.
