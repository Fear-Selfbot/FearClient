from typing import Any, cast

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.fur.exceptions import ModuleInstallError, ModuleNotInstalledError

from .common import get_args, restart_after_message


async def remove_handler(client: Client, message: Message) -> None:
    fear_client = cast(Any, Module.castUser(client).fear)
    args = get_args(message)

    if len(args) != 1:
        await message.edit("Использование: `.frem <module_id>`")
        return

    module_id = args[0].lower()

    try:
        await fear_client.module_manager.remove(module_id)
    except ModuleNotInstalledError:
        await message.edit(f"Модуль `{module_id}` не установлен.")
        return
    except ModuleInstallError as exc:
        await message.edit(f"Не удалось удалить `{module_id}`:\n{exc}")
        return

    await restart_after_message(
        client,
        message,
        f"Модуль `{module_id}` удалён. Перезапускаю FearClient...",
    )


command = Command("frem", ".", "Remove an installed module", ClientType.USER)
handler = MessageHandler(remove_handler, command.filter & filters.me)
command.add_handler(handler)
