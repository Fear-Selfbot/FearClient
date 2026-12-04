import asyncio
import logging
from collections.abc import Awaitable, Callable
from io import BytesIO
from typing import TypeVar

from pyrogram import Client
from pyrogram.errors import FloodWait
from pyrogram.types import InputChatPhotoStatic

T = TypeVar("T")

log = logging.getLogger(__name__)

FLOOD_WAIT_ATTEMPTS = 3
BOT_DESCRIPTION = 'This is bot controlled by "Fear" selfbot'


class BotSetup:
    def __init__(self, client: Client):
        self.client = client

    async def _retry(
        self,
        operation: Callable[[], Awaitable[T]],
        label: str,
    ) -> T:
        for attempt in range(FLOOD_WAIT_ATTEMPTS):
            try:
                return await operation()

            except FloodWait as error:
                if attempt + 1 == FLOOD_WAIT_ATTEMPTS:
                    raise

                value = error.value

                if isinstance(value, int):
                    delay = max(1, value)
                elif isinstance(value, str):
                    try:
                        delay = max(1, int(value))
                    except ValueError:
                        delay = 1
                else:
                    delay = 1

                log.warning(
                    "FloodWait during %s; retrying in %s seconds",
                    label,
                    delay,
                )

                await asyncio.sleep(delay)

        raise RuntimeError(f"{label} did not complete")

    async def setup(self, bot: Client) -> None:
        if not self.client.is_connected or not bot.is_connected:
            return

        operations = (
            ("profile photo", self._set_photo),
            ("bot name", self._set_name),
            ("bot description", self._set_description),
            ("bot short description", self._set_about),
        )

        for label, operation in operations:
            await self._retry(
                lambda op=operation: op(bot),
                label,
            )

    async def _set_photo(self, bot: Client) -> None:
        if not self.client.me or not bot.me or not self.client.me.photo:
            return

        photo = await self.client.download_media(
            self.client.me.photo,
            in_memory=True,
        )

        if isinstance(photo, BytesIO):
            photo.seek(0)
            await bot.set_profile_photo(InputChatPhotoStatic(photo))

    async def _set_name(self, bot: Client) -> None:
        if not self.client.me or not bot.me or not self.client.me.username:
            return

        name = f"FearClient ({self.client.me.username})"

        if bot.me.full_name != name:
            await bot.set_bot_name(name)

    async def _set_description(self, bot: Client) -> None:
        if not self.client.me or not bot.me or not self.client.me.username:
            return

        if await bot.get_bot_info_description() != BOT_DESCRIPTION:
            await bot.set_bot_info_description(BOT_DESCRIPTION)

    async def _set_about(self, bot: Client) -> None:
        if not self.client.me or not bot.me or not self.client.me.username:
            return

        if await bot.get_bot_info_short_description() != BOT_DESCRIPTION:
            await bot.set_bot_info_short_description(BOT_DESCRIPTION)
