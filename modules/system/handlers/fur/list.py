from typing import Any, cast

from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from fearModule import ClientType, Command, Module
from src.fur.exceptions import ModuleInstallError


async def list_handler(client: Client, message: Message) -> None:
    fear_client = cast(Any, Module.castUser(client).fear)
    manager = fear_client.module_manager

    try:
        await manager.refresh()
    except ModuleInstallError as exc:
        await message.edit(f"Не удалось получить реестр FUR:\n{exc}")
        return

    installed = manager.installed()
    registry = manager.registry.list_modules()

    if not registry:
        await message.edit("В FUR пока нет опубликованных модулей.")
        return

    lines = ["**Fear User Repository**", ""]

    for module_id, entry in sorted(registry.items()):
        active_version = installed.get(module_id)
        status = f"установлен: `{active_version}`" if active_version else "не установлен"
        lines.append(f"• `{module_id}` `{entry.latest}` · {status}")

    lines.extend(["", f"Установлено модулей: **{len(installed)}**"])
    await message.edit("\n".join(lines))


command = Command("flist", ".", "List modules available in FUR", ClientType.USER)
handler = MessageHandler(list_handler, command.filter & filters.me)
command.add_handler(handler)
