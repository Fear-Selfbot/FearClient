import re

from pyrogram import Client
from pyrogram.types import Message

from src.client.utils.botCache import BotTokenCache

from .waiter import MessageWaiter

BOTFATHER = "BotFather"
BOTFATHER_ATTEMPTS = 3

TOKEN_PATTERN = re.compile(r"(?m)^\d+:[A-Za-z0-9_-]+$")
NO_BOTS_PATTERN = re.compile(
    r"\bno bots?\b|don't have any bots",
    re.IGNORECASE,
)


class BotFather:
    def __init__(self, client: Client, waiter: MessageWaiter):
        self.client = client
        self.waiter = waiter
        self.cache = BotTokenCache(client.name)

    @property
    def botname(self) -> str:
        return f"@FearClient{self.client.name}_bot"

    async def _send(self, text: str) -> Message | None:
        return await self.waiter.send_message_wait(
            self.client,
            BOTFATHER,
            text,
            wait_from=BOTFATHER,
            delete=True,
        )

    async def _request(
        self,
        text: str,
        replies: list[Message],
        error_message: str,
    ) -> Message:
        reply = await self._send(text)

        if reply is None:
            raise TimeoutError(error_message)

        replies.append(reply)
        return reply

    async def _cleanup(self, messages: list[Message]) -> None:
        message_ids = [message.id for message in messages if message.id]

        if not message_ids:
            return

        try:
            await self.client.delete_messages(BOTFATHER, message_ids)
        except Exception:
            import logging

            logging.getLogger(__name__).exception(
                "Could not clean up BotFather messages"
            )

    async def create_bot(self) -> None:
        replies: list[Message] = []

        try:
            for text in (
                "/newbot",
                f"FearClient ({self.client.name})",
                self.botname,
            ):
                await self._request(
                    text,
                    replies,
                    f"BotFather did not answer {text!r}",
                )

            await self.client.start_bot(self.botname)

        finally:
            await self._cleanup(replies)

    @staticmethod
    def parse_token(message: Message) -> str:
        match = TOKEN_PATTERN.search(message.content or "")

        if match is None:
            raise ValueError("BotFather response did not contain a valid bot token")

        return match.group(0)

    async def get_token(self) -> tuple[str, bool]:
        created_bot = False

        cached_token = self.cache.get()

        if cached_token is not None:
            return cached_token, True

        for _ in range(BOTFATHER_ATTEMPTS):
            replies: list[Message] = []

            try:
                await self._request(
                    "/start",
                    replies,
                    "BotFather timed out while starting the chat",
                )

                token_prompt = await self._request(
                    "/token",
                    replies,
                    "BotFather timed out while listing bot tokens",
                )

                if not token_prompt.reply_markup:
                    content = token_prompt.content or ""

                    if not NO_BOTS_PATTERN.search(content):
                        raise RuntimeError(
                            "BotFather returned an unrecognized response to /token"
                        )

                    if created_bot:
                        raise RuntimeError(
                            "BotFather did not list the newly created bot"
                        )

                    await self.create_bot()
                    created_bot = True
                    continue

                selection = await self._request(
                    self.botname,
                    replies,
                    "BotFather timed out while selecting the bot",
                )

                if "invalid bot selected" in (selection.content or "").casefold():
                    if created_bot:
                        raise RuntimeError("BotFather rejected the newly created bot")

                    await self.create_bot()
                    created_bot = True
                    continue

                token = self.parse_token(selection)
                self.cache.set(token)
                return token, False

            finally:
                await self._cleanup(replies)

        raise RuntimeError(
            f"Could not retrieve a bot token after {BOTFATHER_ATTEMPTS} attempts"
        )
