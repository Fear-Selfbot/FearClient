import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import BinaryIO

from fearModule.types import WaitMessage
from pyrogram import Client
from pyrogram.types import Message

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30


class MessageWaiter:
    def __init__(self):
        self.message_pool: dict[str | int, WaitMessage] = {}

    async def _send_and_wait(
        self,
        chat_id: str | int,
        sender: Callable[[], Awaitable[Message | None]],
        wait_from: str | int | None = None,
        delete: bool = False,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Message | None:
        if chat_id in self.message_pool:
            raise RuntimeError(f"Already waiting for a message in chat {chat_id}")

        waiter = WaitMessage(
            event=asyncio.Event(),
            from_chat=chat_id,
            wait_from=wait_from,
            is_waiting=True,
        )
        self.message_pool[chat_id] = waiter
        sent_message = None

        try:
            sent_message = await sender()
            await asyncio.wait_for(waiter.event.wait(), timeout=timeout)
            return waiter.message
        except TimeoutError:
            return None
        finally:
            if sent_message and delete:
                try:
                    await sent_message.delete()
                except Exception:
                    log.exception("Could not delete outgoing message")

            self.message_pool.pop(chat_id, None)

    async def send_videonote_wait(
        self,
        client: Client,
        chat_id: str | int,
        video_note: str | BinaryIO,
        wait_from: str | int | None = None,
        delete: bool = False,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Message | None:
        return await self._send_and_wait(
            chat_id,
            lambda: client.send_video_note(chat_id, video_note),
            wait_from=wait_from,
            delete=delete,
            timeout=timeout,
        )

    async def send_voice_wait(
        self,
        client: Client,
        chat_id: str | int,
        voice: str | BinaryIO,
        wait_from: str | int | None = None,
        delete: bool = False,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Message | None:
        return await self._send_and_wait(
            chat_id,
            lambda: client.send_voice(chat_id, voice),
            wait_from=wait_from,
            delete=delete,
            timeout=timeout,
        )

    async def send_message_wait(
        self,
        client: Client,
        chat_id: str | int,
        text: str,
        wait_from: str | int | None = None,
        delete: bool = False,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Message | None:
        return await self._send_and_wait(
            chat_id,
            lambda: client.send_message(chat_id, text),
            wait_from=wait_from,
            delete=delete,
            timeout=timeout,
        )
