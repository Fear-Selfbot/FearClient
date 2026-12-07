from pyrogram import Client, filters, types
from pyrogram.handlers import BusinessMessageHandler, CallbackQueryHandler
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from fearModule import ClientType, Command, Module

kb = InlineKeyboardMarkup(
    [
        [
            InlineKeyboardButton("Тест", callback_data="test"),
        ]
    ]
)


async def test_business_handler(
    client: Client,
    message: types.Message,
) -> None:
    client = Module.castUser(client)

    await message.edit(
        "Тестовая бизнес кнопка",
        reply_markup=kb,
    )


async def test_business_callback(
    client: Client,
    callback: types.CallbackQuery,
) -> None:
    await callback.answer("Нажал!")

    if callback.message:
        await callback.message.answer(f"{callback.from_user.full_name}, ты нажал!")


command = Command(
    "testb",
    ".",
    "Test business message",
    ClientType.SECRETARY,
)

command.add_handler(
    BusinessMessageHandler(
        test_business_handler,
        command.filter & filters.me,
    )
)

command.add_handler(
    CallbackQueryHandler(
        test_business_callback,
        filters.regex("^test$"),
    )
)
