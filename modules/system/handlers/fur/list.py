import asyncio

from fearModule import Command, FearBot, Module, safe_edit
from fearModule.fur.manager import ModuleManager
from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from src.fur.exceptions import ModuleInstallError

from ..responses import respond


def _version_key(version: str) -> tuple[int, int, int]:
    major, minor, patch = version.split(".")
    return int(major), int(minor), int(patch)


command = Command.secretary("flist", "List modules available in FUR")
bot_command = Command.bot("flist", "List modules available in FUR")
_CALLBACK_FILTER = filters.regex(r"^(?:[a-z0-9-]{1,64}|v:[0-9.]+|v:latest|b)$")


def _modules_keyboard(manager: ModuleManager) -> InlineKeyboardMarkup:
    registry = manager.registry.list_modules()
    buttons = [
        [InlineKeyboardButton(module_id, callback_data=module_id)]
        for module_id in sorted(registry)
    ]
    return InlineKeyboardMarkup(buttons)


async def _show_modules(
    message: Message,
    manager: ModuleManager,
    *,
    fetch_registry: bool = True,
) -> None:
    if fetch_registry:
        await safe_edit(message, "⏳ Загружаю каталог FUR...")
        try:
            installed, _ = await asyncio.gather(
                asyncio.to_thread(manager.installed),
                manager.registry.fetch(),
            )
        except ModuleInstallError as exc:
            await safe_edit(message, f"Не удалось получить реестр FUR:\n{exc}")
            return
    else:
        installed = await asyncio.to_thread(manager.installed)

    registry = manager.registry.list_modules()

    if not registry:
        text = "В FUR пока нет опубликованных модулей."
        await message.edit(text, reply_markup=None)
        return

    text = (
        "**Fear User Repository**\n\n"
        "Выбери модуль, чтобы посмотреть доступные версии.\n\n"
        f"Опубликовано модулей: **{len(registry)}**\n"
        f"Установлено: **{len(installed)}**"
    )
    await message.edit(text, reply_markup=_modules_keyboard(manager))


async def _show_versions(
    callback: CallbackQuery,
    manager: ModuleManager,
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
        buttons.append([InlineKeyboardButton(label, callback_data=f"v:{version}")])

    buttons.append(
        [InlineKeyboardButton(f"latest ({entry.latest})", callback_data="v:latest")]
    )
    buttons.append([InlineKeyboardButton("← Назад", callback_data="b")])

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


@command.on_business_message(owner_only=True)
async def list_handler(client: Client, message: Message) -> None:
    manager = Module.castUser(client).fear.module_manager
    await _show_modules(message, manager)


@bot_command.on_message(owner_only=True)
async def list_bot_handler(client: Client, message: Message) -> None:
    manager = Module.castBot(client).fear.module_manager
    status = await respond(message, "⏳ Загружаю каталог FUR...", is_bot=True)
    if status:
        await _show_modules(status, manager)


async def _list_callback(
    client: Client,
    callback: CallbackQuery,
) -> None:
    message = callback.message
    if message is None or client.me is None:
        await callback.answer("Сообщение недоступно.", show_alert=True)
        return

    is_bot = bool(client.me.is_bot)
    typed_client = Module.castBot(client) if is_bot else Module.castUser(client)
    owner_id = (
        typed_client.owner_id if isinstance(typed_client, FearBot) else client.me.id
    )

    if callback.from_user is None or callback.from_user.id != owner_id:
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    manager = typed_client.fear.module_manager
    data = callback.data

    if not isinstance(data, str):
        await callback.answer("Некорректные данные кнопки.", show_alert=True)
        return

    if data == "b" and (message.text or "").startswith("Модуль: "):
        await _show_modules(message, manager)
        await callback.answer()
        return

    if data.startswith("v:"):
        message_lines = (message.text or "").splitlines()

        if not message_lines or not message_lines[0].startswith("Модуль: "):
            await callback.answer("Не удалось определить модуль.", show_alert=True)
            return

        module_id = message_lines[0].removeprefix("Модуль: ").strip()
        version = data.removeprefix("v:")
        prefix = "/" if is_bot else "."

        if is_bot:
            await callback.answer("Команда подготовлена.")
            await message.answer(
                f"Отправь эту команду для установки:\n"
                f"{prefix}fins {module_id}@{version}",
                parse_mode=ParseMode.MARKDOWN,
            )
        else:
            await callback.answer("Команда отправлена сообщением.")
            await message.answer(f"{prefix}fins {module_id}@{version}")

        if message.business_connection_id:
            await client.delete_business_messages(
                business_connection_id=message.business_connection_id,
                message_ids=message.id,
            )
        else:
            await message.delete()
        return

    await _show_versions(callback, manager, data)


@command.on_callback(_CALLBACK_FILTER, owner_only=True)
async def list_callback(client: Client, callback: CallbackQuery) -> None:
    await _list_callback(client, callback)


@bot_command.on_callback(_CALLBACK_FILTER, owner_only=True)
async def list_bot_callback(client: Client, callback: CallbackQuery) -> None:
    await _list_callback(client, callback)
