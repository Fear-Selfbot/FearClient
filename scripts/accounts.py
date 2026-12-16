#!/usr/bin/env python3
"""Add a local Docker Compose account without tracking its credentials."""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERRIDE = ROOT / "docker-compose.override.yml"
ENV_DIR = ROOT / ".accounts"
SERVICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def remove_entry(text: str, section: str, entry: str) -> str:
    lines = text.splitlines(keepends=True)
    section_start = next(
        (i for i, line in enumerate(lines) if line.rstrip() == f"{section}:"), None
    )
    if section_start is None:
        return text

    section_end = next(
        (
            i
            for i in range(section_start + 1, len(lines))
            if lines[i] and not lines[i][0].isspace() and lines[i].strip()
        ),
        len(lines),
    )
    entry_start = next(
        (
            i
            for i in range(section_start + 1, section_end)
            if lines[i].startswith(f"  {entry}:")
        ),
        None,
    )
    if entry_start is None:
        return text
    entry_end = next(
        (
            i
            for i in range(entry_start + 1, section_end)
            if lines[i].startswith("  ") and not lines[i].startswith("    ")
        ),
        section_end,
    )
    del lines[entry_start:entry_end]
    return "".join(lines)


def add_account(name: str) -> int:
    service = f"FearClient-{name}"
    env_file = ENV_DIR / f"{name}.env"
    if env_file.exists():
        print(f"Account already exists: {service}", file=sys.stderr)
        return 1
    ENV_DIR.mkdir(exist_ok=True)
    template = ROOT / ".env.example"
    env_file.write_text(
        template.read_text(encoding="utf-8") if template.exists() else "",
        encoding="utf-8",
    )

    override = (
        OVERRIDE.read_text(encoding="utf-8") if OVERRIDE.exists() else "services:\n"
    )
    if not override.startswith("services:\n"):
        print(f"{OVERRIDE.name} must start with 'services:'", file=sys.stderr)
        env_file.unlink()
        return 1
    volume = f"  fear-data-{name}:\n  fear-fur-modules-{name}:\n"
    services = (
        f"  {service}:\n"
        "    build:\n"
        "      context: .\n"
        "      dockerfile: Dockerfile\n"
        "    image: fearclient:local\n"
        "    env_file:\n"
        f"      - .accounts/{name}.env\n"
        "    volumes:\n"
        f"      - fear-data-{name}:/app/.data\n"
        f"      - fear-fur-modules-{name}:/app/modules/fur\n"
        "    restart: unless-stopped\n"
        "    stop_signal: SIGTERM\n"
        "    stop_grace_period: 30s\n"
        "    healthcheck:\n"
        '      test: ["CMD", "python", "docker-healthcheck.py"]\n'
        "      interval: 30s\n"
        "      timeout: 5s\n"
        "      start_period: 60s\n"
        "      retries: 3\n"
        "    read_only: true\n"
        "    tty: true\n"
        "    stdin_open: true\n"
        "    tmpfs:\n"
        "      - /tmp\n"
    )
    if "\nvolumes:\n" in override:
        before, volumes = override.split("\nvolumes:\n", 1)
        override = f"{before}\n{services}\nvolumes:\n{volumes}{volume}"
    else:
        override = f"{override.rstrip()}\n{services}\nvolumes:\n{volume}"
    OVERRIDE.write_text(override, encoding="utf-8")
    print(
        f"Added {service}. Set credentials in {env_file.relative_to(ROOT)}, "
        f"then run `uv run scripts/login.py {name}` before `docker compose up -d --build`."
    )
    return 0


def remove_account(name: str) -> int:
    service = f"FearClient-{name}"
    env_file = ENV_DIR / f"{name}.env"
    if not env_file.is_file() or not OVERRIDE.is_file():
        print(f"Account not found: {name}", file=sys.stderr)
        return 1

    override = OVERRIDE.read_text(encoding="utf-8")
    if f"  {service}:" not in override:
        print(f"Compose service not found: {service}", file=sys.stderr)
        return 1

    result = subprocess.run(
        ["docker", "compose", "rm", "--stop", "--force", service],
        cwd=ROOT,
        check=False,
    )
    if result.returncode:
        return result.returncode

    override = remove_entry(override, "services", service)
    override = remove_entry(override, "volumes", f"fear-data-{name}")
    override = remove_entry(override, "volumes", f"fear-fur-modules-{name}")
    OVERRIDE.write_text(override, encoding="utf-8")
    env_file.unlink()
    print(
        f"Removed {service} and its local env file. Named volumes were kept; "
        "remove them separately only if you intend to delete the account's data."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("-A", "--add", metavar="NAME", help="add a Compose account")
    action.add_argument(
        "-R", "--remove", metavar="NAME", help="remove a Compose account"
    )
    args = parser.parse_args()
    name = args.add or args.remove
    if not SERVICE_RE.fullmatch(name):
        parser.error(
            "name may contain only letters, digits, dot, underscore, and hyphen"
        )
    return add_account(name) if args.add else remove_account(name)


if __name__ == "__main__":
    raise SystemExit(main())
