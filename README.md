# FearClient

FearClient is a modular Telegram userbot built on [Kurigram](https://github.com/KurimuzonAkuma/pyrogram) and the [fearModule SDK](https://github.com/Fear-Selfbot/fearModule). It runs a user client together with a companion bot and supports built-in modules as well as third-party modules distributed through the Fear User Repository (FUR).

> FearClient is under active development. APIs, module behavior, and setup instructions may change.

## Features

- **Modular runtime** — load built-in and installed modules, register their handlers, and reload the module runtime.
- **Module installation** — browse FUR, install by registry ID, upload a ZIP by replying to a prompt, or install from a direct HTTPS ZIP URL.
- **Version-isolated dependencies** — each installed FUR module gets its own Python dependency environment.
- **Safer package installation** — archive integrity checks, SHA-256 verification for registry packages, ZIP path and file-type validation, and transactional activation with rollback.
- **User and bot commands** — manage modules from the user client or through owner-restricted commands in the companion bot.

## Requirements

- Python 3.14 or newer
- [uv](https://docs.astral.sh/uv/)
- Telegram API credentials from [my.telegram.org](https://my.telegram.org)

## Installation

Clone the repository and install the locked dependencies:

```bash
git clone https://github.com/Fear-Selfbot/FearClient.git
cd FearClient
uv sync --locked
```

Create your local environment file:

```bash
cp .env.example .env
```

Set the required values in `.env`:

| Variable | Description |
| --- | --- |
| `API_ID` | Telegram application API ID |
| `API_HASH` | Telegram application API hash |
| `PHONE` | Phone number of the Telegram account |
| `NAME` | Session/client name |
| `LOG_LEVEL` | Logging level. Defaults to `INFO`. |

Proxy settings are optional:

| Variable | Description |
| --- | --- |
| `PROXY_TYPE` | `http` or `socks5` |
| `PROXY_HOST` | Proxy hostname |
| `PROXY_PORT` | Proxy port |
| `PROXY_USER` | Proxy username, if required |
| `PROXY_PASSWORD` | Proxy password, if required |

Start FearClient:

```bash
uv run main.py
```

On the first startup, the user client begins Telegram QR authentication. Follow the prompts in the terminal and complete the login flow. Keep your `.env` file and the generated `.data` directory private: they may contain credentials, session data, and other local state.

## Docker account setup

The base Compose file intentionally defines no FearClient accounts. Create an account locally with:

```bash
uv run scripts/accounts.py -A personal
```

Edit `.accounts/personal.env` with that account's Telegram credentials, then start it:

```bash
uv run scripts/login.py personal
docker compose up -d --build
docker compose logs -f FearClient-personal
```

The login command performs QR authentication in the terminal and saves the session in the account's persistent Docker volume. Run the account-creation script again with a different name to add another account. Account env files and the generated `docker-compose.override.yml` are ignored by Git; see [Docker deployment](docs/DOCKER.md) for details.

Remove an account with `uv run scripts/accounts.py -R personal`. Its named Docker volumes are retained so session and module data are not deleted.

## Commands

Commands below are available in the user client. The companion bot exposes the FUR management commands with a `/` prefix and restricts them to the account owner.

| Command | Description |
| --- | --- |
| `.help` | Show commands registered by loaded modules |
| `.reload` | Reload the module runtime |
| `.flist` | Browse modules and available versions in FUR |
| `.fins <module_id[@version]>` | Install a module from FUR, optionally selecting a version |
| `.finsz` | Request a ZIP archive and install it as a reply |
| `.finsurl <https://...zip> [sha256]` | Install a module from a direct HTTPS ZIP URL |
| `.fupd [module_id]` | Update one installed module or all installed modules |
| `.frem <module_id>` | Remove an installed module |

Use `.fins module_id` to install the latest published version, or `.fins module_id@1.2.3` to install a specific version. `.finsz` accepts an archive only when it replies to the prompt created by the command. `.finsurl` accepts HTTPS URLs on the default port that resolve to public IP addresses; redirects are checked and an optional SHA-256 is verified. ZIP/URL modules take their ID and version from the manifest, can be removed with `.frem`, and can be upgraded by installing a newer archive with the same ID. `.fupd` updates FUR releases only.

**Security:** module code and dependency build steps run with FearClient's process permissions. Archive validation is not a Python sandbox. Install only code and dependencies you trust.

## FUR ecosystem

FUR is the package distribution system for FearClient modules. A published module contains a manifest and a locked dependency specification. Releases are versioned, and the registry stores archive checksums.

- [Fear User Repository](https://github.com/Fear-Selfbot/Fear-User-Repository)
- [fearModule SDK](https://github.com/Fear-Selfbot/fearModule)
- [Module template](https://github.com/Fear-Selfbot/Fear-Module-Template)

For module authors, start with the template repository and its build instructions. Modules should be packaged and validated before being published to FUR.

## Project structure

```text
FearClient/
├── main.py              # Application entry point
├── config.py            # Environment-based configuration
├── modules/             # Built-in modules
│   └── system/          # Help, reload, and FUR commands
├── src/
│   ├── client/          # User and companion bot clients
│   ├── fur/             # FUR registry, download, install, and storage
│   └── loader/          # Built-in and FUR module runtime
├── tests/               # Automated tests
├── .env.example         # Environment variable template
├── pyproject.toml
└── uv.lock
```

## Development

Install development dependencies and run the test suite:

```bash
uv sync --locked --all-groups
uv run pytest
```

Run Ruff checks:

```bash
uv run ruff check .
uv run ruff format --check .
```

## License

No license has been specified yet. Until a license is added to the repository, all rights remain with the copyright holder.
