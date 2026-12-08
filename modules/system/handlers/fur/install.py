from typing import Any, cast

from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from fearModule import ClientType, Command, Module
from src.fur.exceptions import ModuleInstallError

from .common import get_args, restart_after_message


async def install_handler(client: Client, message: Message) -> None:
    fear_client = cast(Any, Module.castUser(client).fear)
    args = get_args(message)

    if len(args) != 1:
        await message.edit("Использование: `.fins <module_id>`")
        return

    module_id = args[0].lower()

    try:
        await fear_client.module_manager.refresh()
        version = await fear_client.module_manager.install(module_id)
    except ModuleInstallError as exc:
        await message.edit(f"Не удалось установить `{module_id}`:\n{exc}")
        return

    await restart_after_message(
        client,
        message,
        f"Модуль `{module_id}@{version}` установлен. Перезапускаю FearClient...",
    )


command = Command("fins", ".", "Install a module from FUR", ClientType.USER)
handler = MessageHandler(install_handler, command.filter & filters.me)
command.add_handler(handler)
