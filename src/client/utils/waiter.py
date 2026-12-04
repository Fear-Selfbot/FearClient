import asyncio
import logging
from dataclasses import dataclass

from pyrogram.types import Message

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30


@dataclass
class WaitMessage:
    event: asyncio.Event
    message: Message | None = None
    is_waiting: bool = False
    from_chat: str | int | None = None
    wait_from: str | int | None = None


class MessageWaiter:
    def __init__(self):
        self.message_pool: dict[str | int, WaitMessage] = {}

    async def send_message_wait(
        self,
        client,
        chat_id: str | int,
        text: str,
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
            sent_message = await client.send_message(chat_id, text)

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
