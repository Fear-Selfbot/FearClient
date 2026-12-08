from typing import Any, cast

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.fur.exceptions import ModuleInstallError, ModuleNotInstalledError

from .common import get_args, restart_after_bot_message, restart_after_message
from .list import _owner_filter


async def _update_handler(
    client: Client,
    message: Message,
    *,
    is_bot: bool,
) -> None:
    fear_client = Module.castBot(client) if is_bot else Module.castUser(client)
    manager = cast(Any, fear_client.fear).module_manager
    args = get_args(message)
    prefix = "/" if is_bot else "."

    if len(args) > 1:
        error = f"Использование: `{prefix}fupd [module_id]`"
        await message.reply_text(error) if is_bot else await message.edit(error)
        return

    try:
        await manager.refresh()
    except ModuleInstallError as exc:
        error = f"Не удалось получить реестр FUR:\n{exc}"
        await message.reply_text(error) if is_bot else await message.edit(error)
        return

    installed = manager.installed()
    targets = [args[0].lower()] if args else sorted(installed)
    if not targets:
        text = "Нет установленных модулей для обновления."
        await message.reply_text(text) if is_bot else await message.edit(text)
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
        text = "\n".join(lines) + "\n\nПерезапускаю FearClient..."
        if is_bot:
            status = await message.reply_text(text)
            await restart_after_bot_message(client, status, text)
        else:
            await restart_after_message(client, message, text)
    else:
        text = "\n".join(lines)
        await message.reply_text(text) if is_bot else await message.edit(text)


async def update_handler(client: Client, message: Message) -> None:
    await _update_handler(client, message, is_bot=False)


async def update_bot_handler(client: Client, message: Message) -> None:
    await _update_handler(client, message, is_bot=True)


command = Command(
    "fupd", ".", "Update one module or all installed modules", ClientType.USER
)
command.add_handler(MessageHandler(update_handler, command.filter & filters.me))

bot_command = Command(
    "fupd", "/", "Update one module or all installed modules", ClientType.BOT
)
bot_command.add_handler(
    MessageHandler(update_bot_handler, bot_command.filter & _owner_filter())
)
