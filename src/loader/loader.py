import importlib
import inspect
import logging
import sys
from pathlib import Path

from pyrogram import Client
from pyrogram.handlers import Handler

from fearModule import Module
from fearModule.client import FearClient
from fearModule.loader.loader import ModuleLoader as ModuleLoaderInterface

log = logging.getLogger(__name__)


class ModuleLoader(ModuleLoaderInterface):
    def __init__(self, modules_path: Path, dependency_path: Path | None = None):
        self.modules_path = modules_path
        self.dependency_path = (
            dependency_path or modules_path.parent / ".data" / "module-deps"
        )
        self.modules: list[Module] = []

        self._loaded_modules: list[Module] = []

    def load(self, client: FearClient) -> list[Module]:
        self.modules.clear()

        dependency_root = self.dependency_path

        if dependency_root.is_dir():
            for dependency_path in sorted(dependency_root.glob("*"), reverse=True):
                # Add dependencies to system module search path
                if (
                    dependency_path.is_dir()
                    and not dependency_path.name.startswith(".")
                    and str(dependency_path) not in sys.path
                ):
                    sys.path.insert(0, str(dependency_path))

        # Invalidate cache's to update modules imports & loads
        importlib.invalidate_caches()

        # Get module load candidates
        candidates = [
            *((path, "modules") for path in self.modules_path.glob("*/main.py"))
        ]

        for main_file, package_root in sorted(
            candidates, key=lambda item: str(item[0])
        ):
            module_name = main_file.parent.name

            # skip hidden file's
            if module_name.startswith("."):
                continue

            import_path = f"{package_root}.{module_name}.main"
            log.debug("Importing Fear module entrypoint %s", main_file)

            try:
                # Unload loaded modules
                for loaded_name in tuple(sys.modules):
                    if (
                        loaded_name == f"{package_root}.{module_name}"
                        or loaded_name.startswith(f"{package_root}.{module_name}.")
                    ):
                        del sys.modules[loaded_name]

                # Invalidate cache's to update modules imports & loads
                importlib.invalidate_caches()
                imported = importlib.import_module(import_path)

                for _, cls in inspect.getmembers(imported, inspect.isclass):
                    if (
                        issubclass(cls, Module)
                        and cls is not Module
                        and cls.__module__ == imported.__name__
                    ):
                        module = cls(client)
                        module.on_load()
                        self.modules.append(module)
                        log.info(
                            "Registered Fear module %s v%s", module.name, module.version
                        )

            except Exception:
                log.exception("Failed to load Fear module %s", module_name)
                raise

        if not self.modules:
            log.info("No Fear modules were found in %s", self.modules_path)

        return self.modules

    def _handlers_for(self, fearClient: FearClient, modules: list[Module]):
        for module in modules:
            yield fearClient._user, module.user_handlers
            yield fearClient._bot, module.bot_handlers
            yield fearClient._bot, module.secretary_handlers

    def _add_module_handlers(
        self, fearClient: FearClient, modules: list[Module]
    ) -> None:
        added: list[tuple[Client, Handler]] = []
        try:
            for client, handlers in self._handlers_for(fearClient, modules):
                for handler in handlers:
                    client.add_handler(handler)
                    added.append((client, handler))
        except Exception:
            for client, handler in reversed(added):
                try:
                    client.remove_handler(handler)
                except Exception:
                    log.exception(
                        "Could not roll back a partially added module handler"
                    )
            raise

    def _remove_module_handlers(
        self, fearClient: FearClient, modules: list[Module]
    ) -> None:
        for client, handlers in self._handlers_for(fearClient, modules):
            for handler in handlers:
                client.remove_handler(handler)

    def load_in_client(self, fearClient: FearClient) -> None:
        previous = self._loaded_modules
        clients_connected = any(client.is_connected for client in fearClient.clients)
        try:
            loaded = self.load(fearClient)
        except Exception:
            # stop(clear_handlers=True) removes handlers before a restart reload.
            if previous and not clients_connected:
                self._add_module_handlers(fearClient, previous)
            raise

        if clients_connected:
            self._remove_module_handlers(fearClient, previous)
        try:
            self._add_module_handlers(fearClient, loaded)
        except Exception:
            if previous:
                self._add_module_handlers(fearClient, previous)
            raise

        self._loaded_modules = loaded
        log.info("Loaded %d modules", len(loaded))
