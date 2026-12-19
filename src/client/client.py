import asyncio
import logging
import os
import sys
import time
from asyncio.tasks import Task

from fearModule.client import FearClient as BaseFearClient
from pyrogram import Client, compose
from pyrogram.enums import ParseMode
from pyrogram.types import Message

from config import config
from src.database import ModuleDatabaseManager
from src.fur.manager import ModuleManager
from src.loader.loader import ModuleLoader

from .utils.createInstance import create_bot, create_user

log = logging.getLogger(__name__)


class FearClient(BaseFearClient):
    loader: ModuleLoader  # ty: ignore[incompatible-mutable-override]
    module_manager: ModuleManager  # ty: ignore[incompatible-mutable-override]

    def __init__(self, name: str, api_id: int, api_hash: str, phone: str) -> None:
        self.started_at = time.monotonic()
        self.name = name
        self.api_id = api_id
        self.api_hash = api_hash
        self.phone = phone

        self.bot_token: str
        self.startup: bool = True

        self.restart_message: Message | None = None
        self.restart_task: Task | None = None

        self.module_manager = ModuleManager(
            modules_dir=config.MODULES_DIR / "fur",
            data_dir=config.DATA_DIR,
        )
        self.database_manager = ModuleDatabaseManager(config.DATA_DIR)
        self.loader = ModuleLoader(
            modules_path=config.MODULES_DIR,
            module_manager=self.module_manager,
            database_manager=self.database_manager,
        )

    @property
    def clients(self) -> list[Client]:
        return [self._user, self._bot]

    async def setup(self) -> None:
        self.startup = True
        log.info("Setting up the user Telegram client")

        self._user = create_user(self)

        if not self.restart_message:
            await self._user.start(use_qr=True)

            try:
                log.info("Requesting the linked bot token from BotFather")
                self.bot_token, is_cached = await self._user.get_bot_token()

                self._bot = create_bot(self)

                if not is_cached:
                    log.info("Setting up the linked bot client")

                    async with self._bot:
                        try:
                            await self._user.setup_bot_settings(self._bot)
                        except asyncio.CancelledError:
                            pass
                else:
                    log.info("Setting up skipped. Token & bot settings cached.")

            finally:
                await self._user.stop()
                self.startup = False

        self.loader.load_in_client(self)
        await self.loader.run_async_load_hooks()

    async def start(self) -> None:
        await self.setup()

        log.info("Starting Telegram clients")
        try:
            await compose(self.clients)
        except Exception:
            log.exception("Telegram clients stopped with an error")
            raise
        finally:
            log.info("Fear has stopped")

    async def _scheduled_restart(self) -> None:
        await asyncio.gather(
            *(client.stop(block=True, clear_handlers=True) for client in self.clients)
        )
        await self.loader.run_async_unload_hooks()
        self.loader.prepare_reload(self)

        try:
            self.loader.load_in_client(self)
        except Exception:
            log.exception("Module reload failed; restoring the previous generation")
            await self.loader.restore_previous_generation()
            await asyncio.gather(*(client.start() for client in self.clients))

            if self.restart_message:
                await self.restart_message.edit(
                    "**FearClient** reload failed; previous modules were restored "
                    "where possible.",
                    parse_mode=ParseMode.MARKDOWN,
                )
                self.restart_message = None
            return

        try:
            await self.loader.run_async_load_hooks()
        except Exception:
            log.exception(
                "Replacement module startup failed; previous generation restored"
            )
            await asyncio.gather(*(client.start() for client in self.clients))
            if self.restart_message:
                await self.restart_message.edit(
                    "**FearClient** reload failed; previous modules were restored "
                    "where possible.",
                    parse_mode=ParseMode.MARKDOWN,
                )
                self.restart_message = None
            return

        await asyncio.gather(*(client.start() for client in self.clients))

        if self.restart_message:
            await self.restart_message.edit(
                f"**FearClient** reloaded. Loaded **{len(self.loader.modules)}** modules.",
                parse_mode=ParseMode.MARKDOWN,
            )
            self.restart_message = None

    def _create_restart_task(self) -> None:
        if self.restart_task is None or self.restart_task.done():
            self.restart_task = asyncio.create_task(self._scheduled_restart())

    def restart(self) -> None:
        asyncio.get_running_loop().call_soon(self._create_restart_task)

    def restart_process(self) -> None:
        """Replace the current process with a fresh FearClient process."""
        loop = asyncio.get_running_loop()
        loop.call_later(2.0, self._exec_process_restart)

    @staticmethod
    def _exec_process_restart() -> None:
        try:
            os.execv(sys.executable, [sys.executable, *sys.argv])
        except OSError:
            log.exception("Could not restart the FearClient process")
