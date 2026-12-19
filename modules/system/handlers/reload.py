import logging

from fearModule import Command, Module
from pyrogram import Client
from pyrogram.types import Message

log = logging.getLogger(__name__)


command = Command.user("reload", "Reloads all modules")


@command.on_message(me_only=True)
async def reload_handler(client: Client, message: Message) -> None:
    client = Module.castUser(client)

    log.info("Reloading FearClient")

    client.fear.restart_message = await message.edit_text("Reloading started!")

    client.fear.restart()
