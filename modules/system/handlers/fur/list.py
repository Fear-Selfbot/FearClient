from typing import Any, cast

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import CallbackQueryHandler, MessageHandler
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from src.fur.exceptions import ModuleInstallError


def _version_key(version: str) -> tuple[int, int, int]:
    major, minor, patch = version.split(".")
    return int(major), int(minor), int(patch)


def _modules_keyboard(manager: Any) -> InlineKeyboardMarkup:
    registry = manager.registry.list_modules()

    buttons = [
        [InlineKeyboardButton(module_id, callback_data=f"fur:module:{module_id}")]
        for module_id in sorted(registry)
    ]

    return InlineKeyboardMarkup(buttons)


async def _show_modules(
    message: Message,
    manager: Any,
    *,
    edit: bool = True,
) -> None:
    installed = manager.installed()
    registry = manager.registry.list_modules()

    if not registry:
        text = "В FUR пока нет опубликованных модулей."
        if edit:
            await message.edit(text, reply_markup=None)
        else:
            await message.reply_text(text)
        return

    text = (
        "**Fear User Repository**\n\n"
        "Выбери модуль, чтобы посмотреть доступные версии.\n\n"
        f"Опубликовано модулей: **{len(registry)}**\n"
        f"Установлено: **{len(installed)}**"
    )
    keyboard = _modules_keyboard(manager)

    if edit:
        await message.edit(text, reply_markup=keyboard)
    else:
        await message.reply_text(text, reply_markup=keyboard)


async def _show_versions(
    callback: CallbackQuery,
    manager: Any,
    module_id: str,
) -> None:
    if callback.message is None:
        await callback.answer("Сообщение недоступно.", show_alert=True)
        return

    entry = manager.registry.get_module(module_id)

    if entry is None:
        await callback.answer("Модуль больше не найден в реестре.", show_alert=True)
        return

    installed_version = manager.get_installed_version(module_id)
    buttons = []

    for version in sorted(entry.versions, key=_version_key, reverse=True):
        label = f"{version} [установлена]" if version == installed_version else version
        buttons.append(
            [
                InlineKeyboardButton(
                    label,
                    callback_data=f"fur:version:{module_id}:{version}",
                )
            ]
        )

    buttons.append(
        [
            InlineKeyboardButton(
                f"latest ({entry.latest})",
                callback_data=f"fur:version:{module_id}:latest",
            )
        ]
    )
    buttons.append(
        [
            InlineKeyboardButton(
                "← Назад",
                callback_data="fur:back",
            )
        ]
    )

    status = (
        f"Установлена версия: {installed_version}"
        if installed_version
        else "Модуль не установлен"
    )

    await callback.message.edit(
        f"**Модуль {module_id}**\n\n"
        f"Последняя версия: {entry.latest}\n"
        f"{status}\n\n"
        "Выбери версию. Нажатие отправит готовую команду установки.",
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    await callback.answer()


async def list_handler(client: Client, message: Message) -> None:
    fear_client = cast(Any, Module.castUser(client).fear)
    manager = fear_client.module_manager

    try:
        await manager.refresh()
    except ModuleInstallError as exc:
        await message.edit(f"Не удалось получить реестр FUR:\n{exc}")
        return

    await _show_modules(message, manager)


async def list_callback(client: Client, callback: CallbackQuery) -> None:
    fear_client = cast(Any, Module.castUser(client).fear)
    manager = fear_client.module_manager
    data = callback.data or ""

    if data == "fur:back":
        if callback.message is None:
            await callback.answer("Сообщение недоступно.", show_alert=True)
            return

        await _show_modules(callback.message, manager)
        await callback.answer()
        return

    if data.startswith("fur:module:"):
        module_id = data.removeprefix("fur:module:")
        await _show_versions(callback, manager, module_id)
        return

    if data.startswith("fur:version:"):
        _, _, module_id, version = data.split(":", maxsplit=3)
        if callback.message is None:
            await callback.answer("Сообщение недоступно.", show_alert=True)
            return

        command_text = f".fins {module_id}@{version}"
        await callback.answer("Команда отправлена сообщением.")
        await callback.message.reply_text(command_text)


command = Command("flist", ".", "List modules available in FUR", ClientType.USER)
command.add_handler(
    MessageHandler(list_handler, command.filter & filters.me)
)
command.add_handler(
    CallbackQueryHandler(list_callback, filters.regex(r"^fur:"))
)
