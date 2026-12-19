from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fearModule import Module, safe_edit
from fearModule.types import ProgressCallback
from pyrogram import Client
from pyrogram.types import Message

from ..responses import respond

__all__ = ["respond"]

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

        await safe_edit(status_message, "\n".join(lines))

    return report_progress


async def _restart_with_message(
    fear_client: Any,
    message: Message | None,
    text: str | None,
) -> None:
    if message is not None and text is not None:
        await safe_edit(message, text)
    fear_client.restart_message = message
    fear_client.restart()


async def restart_after_message(
    client: Client,
    message: Message | None,
    text: str | None,
) -> None:
    fear_client = Module.castUser(client).fear
    await _restart_with_message(fear_client, message, text)


async def restart_after_bot_message(
    client: Client,
    message: Message | None,
    text: str | None = None,
) -> None:
    fear_client = Module.castBot(client).fear
    await _restart_with_message(fear_client, message, text)
