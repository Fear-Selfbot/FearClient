from __future__ import annotations

import logging
import tempfile
from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING, cast

from fearModule import Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.fur.archive import MAX_ARCHIVE_SIZE
from src.fur.exceptions import ModuleInstallError

if TYPE_CHECKING:
    from src.fur.manager import ModuleManager

from .common import (
    ARCHIVE_INSTALL_STAGES,
    make_progress_reporter,
    restart_after_message,
)

log = logging.getLogger(__name__)

_pending_prompts: OrderedDict[tuple[int, int], None] = OrderedDict()
_MAX_PENDING_PROMPTS = 32


command = Command.user(
    "finsz",
    "Install a module from a replied ZIP archive",
)


@command.on_message(me_only=True)
async def upload_prompt_handler(client: Client, message: Message) -> None:
    prompt = await message.reply_text("Отправьте ZIP-архив ответом на это сообщение.")
    if prompt is None or prompt.chat is None or prompt.chat.id is None:
        return
    key = (prompt.chat.id, prompt.id)
    _pending_prompts[key] = None

    while len(_pending_prompts) > _MAX_PENDING_PROMPTS:
        _pending_prompts.popitem(last=False)


async def upload_archive_handler(client: Client, message: Message) -> None:
    if (
        message.chat is None
        or message.chat.id is None
        or message.from_user is None
        or client.me is None
        or message.from_user.id != client.me.id
        or message.reply_to_message is None
    ):
        return

    key = (message.chat.id, message.reply_to_message.id)
    if key not in _pending_prompts:
        return

    document = message.document
    if document is None:
        return

    filename = document.file_name or ""
    if not filename.lower().endswith(".zip"):
        await message.reply_text("Нужен ZIP-архив. Ответь им на исходный запрос.")
        return

    if document.file_size is None or document.file_size > MAX_ARCHIVE_SIZE:
        _pending_prompts.pop(key, None)
        await message.reply_text(
            "Не удалось проверить размер архива или архив превышает лимит 100 MiB."
        )
        return

    _pending_prompts.pop(key, None)

    fear_client = Module.castUser(client).fear
    manager = cast("ModuleManager", fear_client.module_manager)
    status = await message.reply_text("⏳ Получаю архив и проверяю его...")

    report_progress = make_progress_reporter(
        status,
        "**Установка ZIP-архива**",
        ARCHIVE_INSTALL_STAGES,
        prefix_lines=("✅ Архив получен",),
    )

    try:
        with tempfile.TemporaryDirectory(
            prefix="finsz-",
            dir=manager.storage.fur_dir,
        ) as temporary_dir:
            archive_path = Path(temporary_dir) / "upload.zip"
            downloaded_path = await client.download_media(
                message,
                file_name=str(archive_path),
            )

            if not isinstance(downloaded_path, str) or not downloaded_path:
                raise ModuleInstallError(
                    "Telegram не вернул путь к загруженному архиву."
                )

            package = await manager.install_archive(
                Path(downloaded_path),
                progress=report_progress,
            )

    except Exception as exc:
        log.exception("Failed to download or install uploaded module archive")
        if status is not None:
            await status.edit(f"**Не удалось установить архив**\n\n❌ {exc}")
        return

    text = (
        "**Установка завершена**\n\n"
        f"Модуль {package.id}@{package.version} установлен. "
        "Перезапускаю FearClient..."
    )
    await restart_after_message(client, status, text)


# This reply handler is intentionally not command-filtered; the pending prompt validates it.
command.add_handler(
    MessageHandler(upload_archive_handler, filters.document & filters.me)
)
