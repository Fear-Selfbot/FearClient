import logging

from pyrogram import filters
from pyrogram.types import Message

from ...types import FearUser

log = logging.getLogger(__name__)


@FearUser.on_message(filters.command("reload", "."))
async def reload(client: FearUser, message: Message):

    log.info("Reloading FearClient")

    client.fear.restart_message = await message.edit_text("Reloading started!")

    client.fear.restart()
