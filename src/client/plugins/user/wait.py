import logging

from pyrogram import types

from ...types import FearUser
from ...utils.waiter import WaitMessage

log = logging.getLogger(__name__)


def is_from_chat(wait: WaitMessage, message: types.Message) -> bool:
    chat = message.chat
    user = message.from_user

    return bool(
        (chat and chat.id == wait.from_chat)
        or (user and user.username == wait.from_chat)
    )


def is_from_user(wait: WaitMessage, message: types.Message) -> bool:
    if not wait.wait_from:
        return True

    user = message.from_user
    if not user:
        return False

    expected = str(wait.wait_from).removeprefix("@")

    return user.username == expected or user.id == wait.wait_from


@FearUser.on_message()
async def waiter(client: FearUser, message: types.Message):
    chat = message.chat
    user = message.from_user

    wait_message = None

    if chat:
        wait_message = client.message_pool.get(chat.id)

    if wait_message is None and user and user.username:
        wait_message = client.message_pool.get(user.username)

    if (
        wait_message is not None
        and wait_message.is_waiting
        and is_from_chat(wait_message, message)
        and is_from_user(wait_message, message)
    ):
        log.info(
            f"Got waited message from chat {message.chat.id if message.chat else 0}"
        )
        wait_message.message = message
        wait_message.event.set()
        message.stop_propagation()
