from __future__ import annotations

from collections.abc import Sequence

from fearModule import Module
from fearModule.types import ProgressCallback
from pyrogram import Client
from pyrogram.types import Message

ARCHIVE_INSTALL_STAGES: tuple[str, ...] = (
    "Проверка архива и распаковка",
    "Установка зависимостей",
    "Активация модуля",
)

REGISTRY_INSTALL_STAGES: tuple[str, ...] = (
    "Скачивание архива и проверка SHA256",
    *ARCHIVE_INSTALL_STAGES,
)


def get_args(message: Message) -> list[str]:
    command = message.command or []
    return command[1:]


async def respond(
    message: Message,
    text: str,
    *,
    is_bot: bool,
) -> Message | None:
    """Reply in bot mode or edit in-place in user mode."""
    if is_bot:
        return await message.reply_text(text)
    await message.edit(text)
    return message


def make_progress_reporter(
    status_message: Message | None,
    title: str,
    stages: Sequence[str],
    *,
    prefix_lines: Sequence[str] = (),
) -> ProgressCallback:
    """Build an async progress callback rendering staged checklist status."""

    async def report_progress(stage: str) -> None:
        if status_message is None:
            return
        try:
            current = stages.index(stage)
        except ValueError:
            current = -1

        lines = [title, "", *prefix_lines]
        for index, name in enumerate(stages):
            marker = "✅" if index < current else "⏳" if index == current else "▫️"
            lines.append(f"{marker} {name}")
        if current == -1:
            lines.append(f"⏳ {stage}")

        await status_message.edit("\n".join(lines))

    return report_progress


async def restart_after_message(
    client: Client,
    message: Message,
    text: str,
) -> None:
    client = Module.castUser(client)
    fear_client = client.fear
    fear_client.restart_message = await message.edit(text)
    fear_client.restart()


async def restart_after_bot_message(
    client: Client,
    message: Message,
    text: str,
) -> None:
    client = Module.castBot(client)
    fear_client = client.fear
    fear_client.restart_message = message
    fear_client.restart()
