from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.fur.exceptions import ModuleInstallError

from .common import get_args, restart_after_bot_message, restart_after_message
from .list import _owner_filter


async def _install_handler(
    client: Client,
    message: Message,
    *,
    is_bot: bool,
) -> None:
    client = Module.castBot(client) if is_bot else Module.castUser(client)
    fear_client = client.fear
    manager = fear_client.module_manager
    args = get_args(message)
    prefix = "/" if is_bot else "."

    if len(args) != 1:
        await message.reply_text(
            f"Использование: {prefix}fins <module_id[@version|@latest]>"
        ) if is_bot else await message.edit(
            f"Использование: {prefix}fins <module_id[@version|@latest]>"
        )
        return

    target = args[0].lower()
    if target.count("@") > 1:
        error = f"Использование: {prefix}fins <module_id[@version|@latest]>"
        await message.reply_text(error) if is_bot else await message.edit(error)
        return

    module_id, separator, requested_version = target.partition("@")
    version = requested_version if separator else None
    if not module_id or (separator and not version):
        error = f"Использование: {prefix}fins <module_id[@version|@latest]>"
        await message.reply_text(error) if is_bot else await message.edit(error)
        return

    if version == "latest":
        version = None

    status_message = message
    if is_bot:
        status_message = await message.reply_text(
            f"**Установка {module_id}**\n\n"
            "⏳ Обновление реестра FUR..."
        )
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
            marker = "✅" if index < current else "⏳" if index == current else "▫️"
            lines.append(f"{marker} {name}")
        if status_message:
            await status_message.edit("\n".join(lines))

    try:
        if not is_bot and status_message:
            await status_message.edit(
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
        if status_message:
            await status_message.edit(
                f"**Не удалось установить {module_id}**\n\n❌ {exc}"
            )
        return

    text = (
        "**Установка завершена**\n\n"
        f"Модуль {module_id}@{installed_version} установлен. "
        "Перезапускаю FearClient..."
    )
    if status_message:
        if is_bot:
            await restart_after_bot_message(client, status_message, text)
        else:
            await restart_after_message(client, status_message, text)


async def install_handler(client: Client, message: Message) -> None:
    await _install_handler(client, message, is_bot=False)


async def install_bot_handler(client: Client, message: Message) -> None:
    await _install_handler(client, message, is_bot=True)


command = Command("fins", ".", "Install a module from FUR", ClientType.USER)
command.add_handler(MessageHandler(install_handler, command.filter & filters.me))

bot_command = Command(
    "fins", "/", "Install a module from FUR", ClientType.BOT
)
bot_command.add_handler(
    MessageHandler(install_bot_handler, bot_command.filter & _owner_filter())
)
