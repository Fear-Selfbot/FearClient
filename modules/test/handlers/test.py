from fearModule import ClientType, Command, Module
from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message


async def test_handler(client: Client, message: Message) -> None:
    client = Module.castUser(client)

    if message.chat:
        await message.edit(
            f"**Chat type:** {message.chat.type}", parse_mode=ParseMode.MARKDOWN
        )


command = Command("test", ".", "Test command", ClientType.USER)

handler = MessageHandler(
    test_handler,
    command.filter & filters.me,
)

command.add_handler(handler)
