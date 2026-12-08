from typing import Any, cast

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.fur.exceptions import ModuleInstallError

from .common import get_args, restart_after_message


async def install_handler(client: Client, message: Message) -> None:
    fear_client = cast(Any, Module.castUser(client).fear)
    manager = fear_client.module_manager
    args = get_args(message)

    if len(args) != 1:
        await message.edit("Использование: .fins <module_id[@version|@latest]>")
        return

    target = args[0].lower()

    if target.count("@") > 1:
        await message.edit("Использование: .fins <module_id[@version|@latest]>")
        return

    module_id, separator, requested_version = target.partition("@")
    version = requested_version if separator else None

    if not module_id or (separator and not version):
        await message.edit("Использование: .fins <module_id[@version|@latest]>")
        return

    if version == "latest":
        version = None

    stages = [
        "Скачивание архива и проверка SHA256",
        "Проверка архива и распаковка",
        "Установка зависимостей",
        "Активация модуля",
    ]

    async def report_progress(stage: str) -> None:
        current = stages.index(stage)
        lines = [
            f"**Установка {module_id}**",
            "",
            "✅ Реестр FUR обновлён",
        ]

        for index, name in enumerate(stages):
            if index < current:
                marker = "✅"
            elif index == current:
                marker = "⏳"
            else:
                marker = "▫️"

            lines.append(f"{marker} {name}")

        await message.edit("\\n".join(lines))

    try:
        await message.edit(
            f"**Установка {module_id}**\n\n"
            "⏳ Обновление реестра FUR..."
        )
        await manager.refresh()
        installed_version = await manager.install(
            module_id,
            version=version,
            progress=report_progress,
        )
    except ModuleInstallError as exc:
        await message.edit(
            f"**Не удалось установить {module_id}**\n\n"
            f"❌ {exc}"
        )
        return

    await restart_after_message(
        client,
        message,
        f"**Установка завершена**\n\n"
        f"Модуль {module_id}@{installed_version} установлен. "
        "Перезапускаю FearClient...",
    )


command = Command("fins", ".", "Install a module from FUR", ClientType.USER)
handler = MessageHandler(install_handler, command.filter & filters.me)
command.add_handler(handler)
