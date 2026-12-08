from typing import Any, cast

from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.handlers import BusinessMessageHandler, CallbackQueryHandler
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    User,
)

from src.fur.exceptions import ModuleInstallError

user: Client | None = None

def _version_key(version: str) -> tuple[int, int, int]:
    major, minor, patch = version.split(".")
    return int(major), int(minor), int(patch)


def _modules_keyboard(manager: Any) -> InlineKeyboardMarkup:
    registry = manager.registry.list_modules()

    buttons = [
        [InlineKeyboardButton(module_id, callback_data=module_id)]
        for module_id in sorted(registry)
    ]

    return InlineKeyboardMarkup(buttons)


async def _show_modules(message: Message, manager: Any) -> None:
    installed = manager.installed()
    registry = manager.registry.list_modules()

    if not registry:
        await message.edit(
            "В FUR пока нет опубликованных модулей.",
            reply_markup=None,
        )
        return

    text = (
        "**Fear User Repository**\n\n"
        "Выбери модуль, чтобы посмотреть доступные версии.\n\n"
        f"Опубликовано модулей: **{len(registry)}**\n"
        f"Установлено: **{len(installed)}**"
    )

    await message.edit(
        text,
        reply_markup=_modules_keyboard(manager),
    )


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
                    callback_data=f"v:{version}",
                )
            ]
        )

    buttons.append(
        [
            InlineKeyboardButton(
                f"latest ({entry.latest})",
                callback_data="v:latest",
            )
        ]
    )
    buttons.append(
        [
            InlineKeyboardButton(
                "← Назад",
                callback_data="b",
            )
        ]
    )

    status = (
        f"Установлена версия: {installed_version}"
        if installed_version
        else "Модуль не установлен"
    )

    await callback.message.edit(
        f"Модуль: {module_id}\n\n"
        f"Последняя версия: {entry.latest}\n"
        f"{status}\n\n"
        "Выбери версию. Нажатие отправит готовую команду установки.",
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    await callback.answer()


async def list_handler(client: Client, message: Message) -> None:
    client = Module.castUser(client)
    fear_client = client.fear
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

    if not isinstance(data, str):
        return

    if (
        data == "b"
        and callback.message is not None
        and (callback.message.text or "").startswith("Модуль: ")
    ):
        await _show_modules(callback.message, manager)
        await callback.answer()
        return

    if data.startswith("v:"):
        if callback.message is None:
            await callback.answer("Сообщение недоступно.", show_alert=True)
            return

        message_lines = (callback.message.text or "").splitlines()
        if not message_lines or not message_lines[0].startswith("Модуль: "):
            await callback.answer("Не удалось определить модуль.", show_alert=True)
            return

        first_line = message_lines[0]

        module_id = first_line.removeprefix("Модуль: ").strip()
        version = data.removeprefix("v:")
        command_text = f".fins {module_id}@{version}"

        await callback.answer("Команда отправлена сообщением.")
        await callback.message.reply_text(command_text)
        return

    await _show_versions(callback, manager, data)

def get_user() -> User:
    if user and user.me:
        return user.me
    raise NotImplementedError("Define user client in 'on_load()' method")

def command() -> Command:
    _command = Command(
        "flist", ".", "List modules available in FUR", ClientType.SECRETARY
    )
    _command.add_handler(
        BusinessMessageHandler(list_handler, _command.filter & filters.me)
    )
    _command.add_handler(
        CallbackQueryHandler(
            list_callback,
            filters.regex(r"^(?:[a-z0-9-]{1,64}|v:[0-9.]+|v:latest|b)$"),
        )
    )
    return _command
