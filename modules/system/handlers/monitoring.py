from __future__ import annotations

import asyncio
import logging

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from ..monitoring import SystemMonitor

log = logging.getLogger(__name__)
_monitor: SystemMonitor | None = None

_SECTION_HEADERS = {
    "**CPU**": "⚙️ **CPU** · `.sys cpu`",
    "**Memory**": "🧠 **Memory** · `.sys memory`",
    "**Disk**": "💽 **Disk** · `.sys disk`",
    "**FearClient process**": "📊 **FearClient process** · `.sys process`",
    "**Modules**": "🧩 **Modules** · `.sys modules`",
    "**Runtime**": "🛠 **Runtime**",
}


def set_monitor(monitor: SystemMonitor | None) -> None:
    global _monitor
    _monitor = monitor


def _format_report(report: str, view: str) -> str:
    for source, target in _SECTION_HEADERS.items():
        report = report.replace(source, target)

    if view == "help":
        return (
            "🖥️ **FearClient System**\n\n"
            "**Diagnostics**\n"
            "• `.sys` — overview\n"
            "• `.sys cpu` — CPU and temperature\n"
            "• `.sys memory` — RAM and swap\n"
            "• `.sys disk` — filesystem and module storage\n"
            "• `.sys process` — process resource usage\n"
            "• `.sys modules` — installed modules and load timings\n\n"
            "**Actions**\n"
            "• `.sys restart bot` — restart the FearClient process\n"
            "• `.sys restart server` — VPS reboot (requires a host-side agent; unavailable until configured)"
        )

    if view == "overview":
        report = report.replace(
            "**FearClient System**",
            "🖥️ **FearClient System**",
        )
        return (
            f"{report}\n\n"
            "**Commands**\n"
            "• `.sys cpu` · `.sys memory` · `.sys disk`\n"
            "• `.sys process` · `.sys modules` · `.sys help`\n"
            "• `.sys restart bot` — restart FearClient\n"
            "• `.sys restart server` — VPS reboot (host agent required)"
        )

    return f"{report}\n\nUse `.sys help` to see all commands."


async def system_handler(client: Client, message: Message) -> None:
    user = Module.castUser(client)
    monitor = _monitor
    if monitor is None or monitor.client is not user.fear:
        await message.edit("System monitoring is not initialized.")
        return

    arguments = [
        argument.lower()
        for argument in (message.command[1:] if message.command else [])
    ]

    if arguments == ["restart", "bot"]:
        restart_process = getattr(user.fear, "restart_process", None)
        if not callable(restart_process):
            await message.edit("Process restart is not supported by this runtime.")
            return

        await message.edit(
            "♻️ **Restarting FearClient process...**",
            parse_mode=ParseMode.MARKDOWN,
        )
        restart_process()
        return

    if arguments == ["restart", "server"]:
        await message.edit(
            "⚠️ **VPS reboot is not configured.**\n\n"
            "FearClient runs in a read-only Docker container without a host-control "
            "channel. Rebooting the VPS requires a separately installed, authenticated "
            "host-side agent. This command is intentionally non-destructive until "
            "that integration exists.",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    view = (\n        arguments[0] if len(arguments) == 1 else ("help" if arguments else "overview")\n    )

    try:
        report = await asyncio.to_thread(monitor.render, view)
        report = _format_report(report, view)
    except Exception as exc:
        log.exception("System monitoring failed")
        await message.edit(f"System monitoring failed: {type(exc).__name__}: {exc}")
        return
    await message.edit(report, parse_mode=ParseMode.MARKDOWN)


command = Command(
    "sys",
    ".",
    "Show host and FearClient diagnostics",
    ClientType.USER,
)
command.add_handler(MessageHandler(system_handler, command.filter & filters.me))
