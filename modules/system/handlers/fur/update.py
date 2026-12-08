from typing import Any, cast

from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from fearModule import ClientType, Command, Module
from src.fur.exceptions import ModuleInstallError, ModuleNotInstalledError

from .common import get_args, restart_after_message


async def update_handler(client: Client, message: Message) -> None:
    fear_client = cast(Any, Module.castUser(client).fear)
    manager = fear_client.module_manager
    args = get_args(message)

    if len(args) > 1:
        await message.edit("Использование: `.fupd [module_id]`")
        return

    try:
        await manager.refresh()
    except ModuleInstallError as exc:
        await message.edit(f"Не удалось получить реестр FUR:\n{exc}")
        return

    installed = manager.installed()
    targets = [args[0].lower()] if args else sorted(installed)

    if not targets:
        await message.edit("Нет установленных модулей для обновления.")
        return

    updated: list[str] = []
    unchanged: list[str] = []
    failed: list[str] = []

    for module_id in targets:
        previous_version = installed.get(module_id)

        if previous_version is None:
            failed.append(f"{module_id}: не установлен")
            continue

        try:
            version = await manager.update(module_id)
        except ModuleNotInstalledError:
            failed.append(f"{module_id}: не установлен")
        except ModuleInstallError as exc:
            failed.append(f"{module_id}: {exc}")
        else:
            if version == previous_version:
                unchanged.append(f"{module_id}@{version}")
            else:
                updated.append(f"{module_id}: {previous_version} → {version}")

    lines = ["**Результат обновления FUR**"]
    if updated:
        lines.extend(["", "**Обновлено:**", *[f"• {item}" for item in updated]])
    if unchanged:
        lines.extend(["", "**Без изменений:**", *[f"• {item}" for item in unchanged]])
    if failed:
        lines.extend(["", "**Ошибки:**", *[f"• {item}" for item in failed]])

    if updated:
        await restart_after_message(
            client,
            message,
            "\n".join(lines) + "\n\nПерезапускаю FearClient...",
        )
    else:
        await message.edit("\n".join(lines))


command = Command(
    "fupd",
    ".",
    "Update one module or all installed modules",
    ClientType.USER,
)
handler = MessageHandler(update_handler, command.filter & filters.me)
command.add_handler(handler)
