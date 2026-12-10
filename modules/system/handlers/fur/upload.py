import logging
import tempfile
from collections import OrderedDict
from pathlib import Path

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.fur.archive import MAX_ARCHIVE_SIZE
from src.fur.exceptions import ModuleInstallError

from .common import restart_after_message

log = logging.getLogger(__name__)

_pending_prompts: OrderedDict[tuple[int, int], None] = OrderedDict()
_MAX_PENDING_PROMPTS = 32


async def upload_prompt_handler(client: Client, message: Message) -> None:
    prompt = await message.reply_text(
        "Отправьте ZIP-архив ответом на это сообщение."
    )
    key = (prompt.chat.id, prompt.id)
    _pending_prompts[key] = None

    while len(_pending_prompts) > _MAX_PENDING_PROMPTS:
        _pending_prompts.popitem(last=False)


async def upload_archive_handler(client: Client, message: Message) -> None:
    if (
        message.chat is None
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
    manager = fear_client.module_manager
    status = await message.reply_text("⏳ Получаю архив и проверяю его...")

    stages = [
        "Проверка архива и распаковка",
        "Установка зависимостей",
        "Активация модуля",
    ]

    async def report_progress(stage: str) -> None:
        current = stages.index(stage)
        lines = ["**Установка ZIP-архива**", "", "✅ Архив получен"]
        for index, name in enumerate(stages):
            marker = "✅" if index < current else "⏳" if index == current else "▫️"
            lines.append(f"{marker} {name}")
        await status.edit("\n".join(lines))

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

            if not downloaded_path:
                raise ModuleInstallError(
                    "Telegram не вернул путь к загруженному архиву."
                )

            package = await manager.install_archive(
                Path(downloaded_path),
                progress=report_progress,
            )

    except Exception as exc:
        log.exception("Failed to download or install uploaded module archive")
        await status.edit(f"**Не удалось установить архив**\n\n❌ {exc}")
        return

    text = (
        "**Установка завершена**\n\n"
        f"Модуль {package.id}@{package.version} установлен. "
        "Перезапускаю FearClient..."
    )
    await restart_after_message(client, status, text)


command = Command(
    "finsz",
    ".",
    "Install a module from a replied ZIP archive",
    ClientType.USER,
)
command.add_handler(
    MessageHandler(upload_prompt_handler, command.filter & filters.me)
)
command.add_handler(
    MessageHandler(upload_archive_handler, filters.document & filters.me)
)
