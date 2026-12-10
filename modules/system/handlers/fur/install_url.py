import re

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.fur.exceptions import ModuleInstallError

from .common import get_args, restart_after_message

_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")


async def install_url_handler(client: Client, message: Message) -> None:
    client = Module.castUser(client)
    manager = client.fear.module_manager
    args = get_args(message)

    if len(args) not in {1, 2}:
        await message.edit(
            "Использование: .finsurl <https://...zip> [sha256]"
        )
        return

    url = args[0]
    sha256 = args[1].lower() if len(args) == 2 else None

    if sha256 is not None and not _SHA256_PATTERN.fullmatch(sha256):
        await message.edit("SHA256 должен содержать 64 шестнадцатеричных символа.")
        return

    stages = [
        "Скачивание архива и проверка SHA256",
        "Проверка архива и распаковка",
        "Установка зависимостей",
        "Активация модуля",
    ]

    async def report_progress(stage: str) -> None:
        current = stages.index(stage)
        lines = ["**Установка ZIP по ссылке**", ""]
        for index, name in enumerate(stages):
            marker = "✅" if index < current else "⏳" if index == current else "▫️"
            lines.append(f"{marker} {name}")
        await message.edit("\n".join(lines))

    await message.edit(
        "**Установка ZIP по ссылке**\n\n⏳ Проверка адреса и скачивание архива..."
    )

    try:
        package = await manager.install_url(
            url,
            sha256=sha256,
            progress=report_progress,
        )
    except (ModuleInstallError, OSError) as exc:
        await message.edit(f"**Не удалось установить модуль**\n\n❌ {exc}")
        return

    text = (
        "**Установка завершена**\n\n"
        f"Модуль {package.id}@{package.version} установлен. "
        "Перезапускаю FearClient..."
    )
    await restart_after_message(client, message, text)


command = Command(
    "finsurl",
    ".",
    "Install a module from a direct ZIP URL",
    ClientType.USER,
)
command.add_handler(
    MessageHandler(install_url_handler, command.filter & filters.me)
)
