#!/usr/bin/env python3
"""Authorize an account into its persistent Compose session volume."""

import argparse
import asyncio
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "account", help="account suffix created by scripts/accounts.py -A"
    )
    parser.add_argument(
        "--inside-container", action="store_true", help=argparse.SUPPRESS
    )
    args = parser.parse_args()
    service = f"FearClient-{args.account}"

    if not args.inside_container:
        if not (ROOT / ".accounts" / f"{args.account}.env").is_file():
            parser.error(
                f"account not found; create it first with scripts/accounts.py -A {args.account}"
            )
        return subprocess.run(
            [
                "docker",
                "compose",
                "run",
                "--rm",
                "--build",
                "--no-deps",
                "--entrypoint",
                "python",
                service,
                "scripts/login.py",
                args.account,
                "--inside-container",
            ],
            cwd=ROOT,
            check=False,
        ).returncode

    if not Path("/.dockerenv").exists():
        parser.error("--inside-container may only be used inside Docker")

    from config import get_settings
    from src.client.client import FearClient
    from src.client.utils.createInstance import create_user

    settings = get_settings()
    client = FearClient(
        name=settings.NAME,
        api_id=settings.API_ID,
        api_hash=settings.API_HASH,
        phone=settings.PHONE,
    )
    user = create_user(client)

    async def authorize() -> None:
        try:
            await user.start(use_qr=True)
            print(
                f"Account {args.account} authorized; session is saved in its Compose volume."
            )
        finally:
            if user.is_connected:
                await user.stop()

    asyncio.run(authorize())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
