from __future__ import annotations

import asyncio
import logging

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from .monitoring import SystemMonitor

_monitor: SystemMonitor | None = None
log = logging.getLogger(__name__)


def set_monitor(monitor: SystemMonitor) -> None:
    global _monitor
    _monitor = monitor


async def system_handler(client: Client, message: Message) -> None:
    user = Module.castUser(client)
    if _monitor is None:
        await message.edit("System monitoring is not initialized.")
        return

    arguments = message.command[1:] if message.command else []
    if len(arguments) > 1:
        await message.edit(_monitor._render_help())
        return

    view = arguments[0].lower() if arguments else "overview"
    if view not in {"overview", "cpu", "memory", "disk", "process", "modules"}:
        await message.edit(_monitor._render_help())
        return

    try:
        report = await asyncio.to_thread(_monitor.render, view)
    except Exception as exc:
        log.exception("System monitoring failed")
        report = f"System monitoring failed: {type(exc).__name__}: {exc}"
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
