from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from fearModule import ClientType, Command, Module


async def test_wait_handler(client: Client, message: Message) -> None:
    client = Module.castUser(client)

    if message.chat and message.chat.id:
        wait_message = await client.send_message_wait(
            message.chat.id, "Жду сообщение от тебя."
        )

        if wait_message:
            await wait_message.reply(f"Ты написал '{wait_message.text}'")


command = Command("test_wait", ".", "Test wait message command", ClientType.USER)

handler = MessageHandler(
    test_wait_handler,
    command.filter & filters.me,
)

command.add_handler(handler)
