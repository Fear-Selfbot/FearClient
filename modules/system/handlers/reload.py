import logging

from fearModule.command import Command
from fearModule.module import Module
from fearModule.types import ClientType
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

log = logging.getLogger(__name__)


async def reload_handler(client: Client, message: Message) -> None:
    client = Module.castUser(client)

    log.info("Reloading FearClient")

    client.fear.restart_message = await message.edit_text("Reloading started!")

    client.fear.restart()


command = Command("reload", ".", "Reloads all modules", ClientType.USER)
handler = MessageHandler(reload_handler, command.filter & filters.me)

command.add_handler(handler)
