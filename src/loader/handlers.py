from __future__ import annotations

import logging
from typing import Any

from fearModule import Module
from fearModule.client import FearClient
from pyrogram import Client
from pyrogram.handlers import Handler

log = logging.getLogger(__name__)


class ModuleHandlerRegistry:
    """Register and remove handlers owned by a collection of modules."""

    def _handlers_for(
        self,
        fear_client: FearClient,
        modules: list[Module],
    ):
        for module in modules:
            yield fear_client._user, module.user_handlers
            yield fear_client._bot, module.bot_handlers
            yield fear_client._bot, module.secretary_handlers

    def _add_module_handlers(
        self,
        fear_client: FearClient,
        modules: list[Module],
    ) -> None:
        added: list[tuple[Client, Handler[Any]]] = []

        try:
            for client, handlers in self._handlers_for(fear_client, modules):
                for handler in handlers:
                    client.add_handler(handler)
                    added.append((client, handler))
        except Exception:
            for client, handler in reversed(added):
                try:
                    client.remove_handler(handler)
                except Exception:
                    log.exception("Could not roll back a partially added handler")
            raise

    def _remove_module_handlers(
        self,
        fear_client: FearClient,
        modules: list[Module],
    ) -> None:
        for client, handlers in self._handlers_for(fear_client, modules):
            for handler in handlers:
                try:
                    client.remove_handler(handler)
                except ValueError:
                    pass
