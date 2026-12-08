from typing import Any, cast

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.fur.exceptions import ModuleInstallError, ModuleNotInstalledError

from .common import get_args, restart_after_bot_message, restart_after_message
from .list import _owner_filter


async def _remove_handler(
    client: Client,
    message: Message,
    *,
    is_bot: bool,
) -> None:
    fear_client = (
        Module.castBot(client) if is_bot else Module.castUser(client)
    )
    fear_client = cast(Any, fear_client.fear)
    args = get_args(message)
    prefix = "/" if is_bot else "."

    if len(args) != 1:
        await message.edit(f"Использование: `{prefix}frem <module_id>`")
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

    text = f"Модуль `{module_id}` удалён. Перезапускаю FearClient..."
    if is_bot:
        await restart_after_bot_message(client, message, text)
    else:
        await restart_after_message(client, message, text)


async def remove_handler(client: Client, message: Message) -> None:
    await _remove_handler(client, message, is_bot=False)


async def remove_bot_handler(client: Client, message: Message) -> None:
    await _remove_handler(client, message, is_bot=True)


command = Command("frem", ".", "Remove an installed module", ClientType.USER)
command.add_handler(MessageHandler(remove_handler, command.filter & filters.me))

bot_command = Command(
    "frem", "/", "Remove an installed module", ClientType.BOT
)
bot_command.add_handler(
    MessageHandler(remove_bot_handler, bot_command.filter & _owner_filter())
)
