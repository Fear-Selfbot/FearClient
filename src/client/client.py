import logging

from pyrogram import Client

from .types import FearBot, FearUser
from .utils.createInstance import create_bot, create_user

log = logging.getLogger(__name__)


class FearClient:
    def __init__(
        self, name: str, api_id: int, api_hash: str, phone: str, password: str
    ) -> None:
        self.name = name
        self.api_id = api_id
        self.api_hash = api_hash
        self.phone = phone
        self.password = password

        self.bot_token: str

        self.startup: bool = True

        self._user: FearUser
        self._bot: FearBot

    @property
    def clients(self) -> list[Client]:
        return [self._user, self._bot]

    async def setup(self) -> None:
        self.startup = True
        log.info("Setting up the user Telegram client")

        self._user = create_user(self)
        await self._user.start(use_qr=True)

        try:
            log.info("Requesting the linked bot token from BotFather")
            self.bot_token = await self._user.get_bot_token()

            self._bot = create_bot(self)

            log.info("Setting up the linked bot client")

            async with self._bot:
                await self._user.setup_bot_settings(self._bot)

        finally:
            await self._user.stop()
            self.startup = False
