from typing import BinaryIO

from fearModule.mixins.user import UserMethods as UserMethodsInterface
from pyrogram import Client
from pyrogram.types import Message

from ..utils.botFather import BotFather
from ..utils.botSetup import BotSetup
from ..utils.waiter import MessageWaiter, WaitMessage


class UserMethods(UserMethodsInterface):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.message_waiter = MessageWaiter()
        self.botfather = BotFather(self, self.message_waiter)
        self.bot_setup = BotSetup(self)

    @property
    def message_pool(self) -> dict[str | int, WaitMessage]:
        return self.message_waiter.message_pool

    @property
    def botname(self) -> str:
        return self.botfather.botname

    async def send_videonote_wait(
        self,
        chat_id: str | int,
        video_note: str | BinaryIO,
        wait_from: str | int | None = None,
        delete: bool = False,
        timeout: float = 30,
    ) -> Message | None:
        return await self.message_waiter.send_videonote_wait(
            self,
            chat_id,
            video_note,
            wait_from,
            delete,
            timeout,
        )

    async def send_voice_wait(
        self,
        chat_id: str | int,
        voice: str | BinaryIO,
        wait_from: str | int | None = None,
        delete: bool = False,
        timeout: float = 30,
    ) -> Message | None:
        return await self.message_waiter.send_voice_wait(
            self,
            chat_id,
            voice,
            wait_from,
            delete,
            timeout,
        )

    async def send_message_wait(
        self,
        chat_id: str | int,
        text: str,
        wait_from: str | int | None = None,
        delete: bool = False,
        timeout: float = 30,
    ) -> Message | None:
        return await self.message_waiter.send_message_wait(
            self,
            chat_id,
            text,
            wait_from,
            delete,
            timeout,
        )

    async def get_bot_token(self) -> tuple[str, bool]:
        if self.is_connected:
            return await self.botfather.get_token()

        async with self:
            return await self.botfather.get_token()

    async def setup_bot_settings(self, bot: Client) -> None:
        await self.bot_setup.setup(bot)
