import asyncio

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from src.client.filters import owner_only_filter
from src.fur.exceptions import ModuleInstallError, ModuleNotInstalledError

from .common import (
    get_args,
    respond,
    restart_after_bot_message,
    restart_after_message,
)


async def _update_handler(
    client: Client,
    message: Message,
    *,
    is_bot: bool,
) -> None:
    client = Module.castBot(client) if is_bot else Module.castUser(client)
    manager = client.fear.module_manager
    args = get_args(message)
    prefix = "/" if is_bot else "."

    if len(args) > 1:
        await respond(
            message,
            f"Использование: `{prefix}fupd [module_id]`",
            is_bot=is_bot,
        )
        return

    try:
        installed, _ = await asyncio.gather(
            asyncio.to_thread(manager.installed),
            manager.refresh(),
        )
    except ModuleInstallError as exc:
        await respond(
            message,
            f"Не удалось получить реестр FUR:\n{exc}",
            is_bot=is_bot,
        )
        return

    targets = [args[0].lower()] if args else sorted(installed)
    if not targets:
        await respond(
            message,
            "Нет установленных модулей для обновления.",
            is_bot=is_bot,
        )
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
        status = await respond(message, text, is_bot=is_bot)
        if status:
            if is_bot:
                await restart_after_bot_message(client, status, text)
            else:
                await restart_after_message(client, status, text)
    else:
        await respond(message, "\n".join(lines), is_bot=is_bot)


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
    MessageHandler(update_bot_handler, bot_command.filter & owner_only_filter())
)
