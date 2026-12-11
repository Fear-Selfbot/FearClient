from __future__ import annotations

import asyncio
import logging

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message


log = logging.getLogger(__name__)


async def system_handler(client: Client, message: Message) -> None:
    fear_client = Module.castUser(client).fear
    monitor = fear_client.system_monitor
    if monitor is None:
        await message.edit("System monitoring is not initialized.")
        return

    arguments = message.command[1:] if message.command else []
    view = arguments[0].lower() if arguments and len(arguments) == 1 else (
        "help" if len(arguments) > 1 else "overview"
    )

    try:
        report = await asyncio.to_thread(monitor.render, view)
    except Exception as exc:
        log.exception("System monitoring failed")
        await message.edit(
            f"System monitoring failed: {type(exc).__name__}: {exc}"
        )
        return
    await message.edit(report)


command = Command(
    "sys",
    ".",
    "Show host and FearClient diagnostics",
    ClientType.USER,
)
command.add_handler(
    MessageHandler(system_handler, command.filter & filters.me)
)
