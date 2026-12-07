from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from fearModule import ClientType, Command, Module


async def test_handler(client: Client, message: Message) -> None:
    client = Module.castUser(client)

    if message.chat:
        await message.edit("**Заглушка для .fins**", parse_mode=ParseMode.MARKDOWN)


command = Command("fins", ".", "Install a Fear module", ClientType.USER)

handler = MessageHandler(
    test_handler,
    command.filter & filters.me,
)

command.add_handler(handler)
