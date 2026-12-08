from typing import Any, cast

from fearModule import Module
from pyrogram import Client
from pyrogram.types import Message


def get_args(message: Message) -> list[str]:
    command = message.command or []
    return command[1:]


async def restart_after_message(
    client: Client,
    message: Message,
    text: str,
) -> None:
    fear_client = cast(Any, Module.castUser(client).fear)
    fear_client.restart_message = await message.edit(text)
    fear_client.restart()


async def restart_after_bot_message(
    client: Client,
    message: Message,
    text: str,
) -> None:
    fear_client = cast(Any, Module.castBot(client).fear)
    fear_client.restart_message = await message.edit(text)
    fear_client.restart()
