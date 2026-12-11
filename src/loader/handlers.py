from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from fearModule import Module
from fearModule.client import FearClient
from pyrogram import Client
from pyrogram.handlers import Handler

log = logging.getLogger(__name__)


class ModuleHandlerRegistry:
    """Register and remove handlers owned by a collection of modules."""

    @staticmethod
    def _module_entries(
        module: Module,
        group_attr: str,
        flat_attr: str,
    ) -> list[tuple[Handler[Any], int]]:
        grouped = getattr(module, group_attr, None)
        if grouped:
            return list(grouped)
        return [(handler, 0) for handler in getattr(module, flat_attr, ())]

    def _handlers_for(
        self,
        fear_client: FearClient,
        modules: list[Module],
    ) -> Iterator[tuple[Client, list[tuple[Handler[Any], int]]]]:
        for module in modules:
            yield (
                fear_client._user,
                self._module_entries(module, "user_handler_groups", "user_handlers"),
            )
            yield (
                fear_client._bot,
                self._module_entries(module, "bot_handler_groups", "bot_handlers"),
            )
            yield (
                fear_client._bot,
                self._module_entries(
                    module,
                    "secretary_handler_groups",
                    "secretary_handlers",
                ),
            )

    def _add_module_handlers(
        self,
        fear_client: FearClient,
        modules: list[Module],
    ) -> None:
        added: list[tuple[Client, Handler[Any], int]] = []

        try:
            for client, entries in self._handlers_for(fear_client, modules):
                for handler, group in entries:
                    if group == 0:
                        client.add_handler(handler)
                    else:
                        client.add_handler(handler, group)
                    added.append((client, handler, group))
        except Exception:
            for client, handler, group in reversed(added):
                try:
                    if group == 0:
                        client.remove_handler(handler)
                    else:
                        client.remove_handler(handler, group)
                except Exception:
                    log.exception("Could not roll back a partially added handler")
            raise

    def _remove_module_handlers(
        self,
        fear_client: FearClient,
        modules: list[Module],
    ) -> None:
        for client, entries in self._handlers_for(fear_client, modules):
            for handler, group in entries:
                try:
                    if group == 0:
                        client.remove_handler(handler)
                    else:
                        client.remove_handler(handler, group)
                except ValueError:
                    pass
