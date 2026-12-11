from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.client.filters import owner_only_filter
from src.fur.exceptions import ModuleInstallError

from .common import (
    REGISTRY_INSTALL_STAGES,
    get_args,
    make_progress_reporter,
    respond,
    restart_after_bot_message,
    restart_after_message,
)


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
    usage = f"Использование: {prefix}fins <module_id[@version|@latest]>"

    if len(args) != 1 or args[0].count("@") > 1:
        await respond(message, usage, is_bot=is_bot)
        return

    target = args[0].lower()
    module_id, separator, requested_version = target.partition("@")
    version = requested_version if separator else None
    if not module_id or (separator and not version):
        await respond(message, usage, is_bot=is_bot)
        return

    if version == "latest":
        version = None

    title = f"**Установка {module_id}**"
    status_message = await respond(
        message,
        f"{title}\n\n⏳ Обновление реестра FUR...",
        is_bot=is_bot,
    )
    report_progress = make_progress_reporter(
        status_message,
        title,
        REGISTRY_INSTALL_STAGES,
        prefix_lines=("✅ Реестр FUR обновлён",),
    )

    try:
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

bot_command = Command("fins", "/", "Install a module from FUR", ClientType.BOT)
bot_command.add_handler(
    MessageHandler(install_bot_handler, bot_command.filter & owner_only_filter())
)
