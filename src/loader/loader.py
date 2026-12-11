from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from fearModule import Module
from fearModule.client import FearClient
from fearModule.loader.loader import ModuleLoader as ModuleLoaderInterface

from .handlers import ModuleHandlerRegistry
from .imports import ModuleImporter

if TYPE_CHECKING:
    from src.fur.manager import ModuleManager

log = logging.getLogger(__name__)


class ModuleLoader(ModuleLoaderInterface):
    """Load built-in and FUR modules into one FearClient runtime."""

    def __init__(
        self,
        modules_path: Path,
        dependency_path: Path | None = None,
        module_manager: ModuleManager | None = None,
    ) -> None:
        self.modules_path = Path(modules_path)
        self.module_manager = module_manager
        self.dependency_path = (
            Path(dependency_path)
            if dependency_path is not None
            else self.modules_path.parent / ".data" / "module-deps"
        )

        self.importer = ModuleImporter(
            self.dependency_path,
            self.module_manager,
        )
        self.handler_registry = ModuleHandlerRegistry()

        self.modules: list[Module] = []
        self._loaded_modules: list[Module] = []
        self._loaded_import_names: set[str] = set()
        self._loaded_module_dirs: set[Path] = set()
        self._generation = 0
        self.last_load_duration: float | None = None
        self.last_load_at: str | None = None
        self.last_load_error: str | None = None
        self.module_load_durations: dict[str, float] = {}

    def load(self, client: FearClient) -> list[Module]:
        """Load all module sources and return their instances."""
        modules, import_names, module_dirs = self._load_modules(client)
        self.modules = modules
        self._loaded_modules = modules
        self._loaded_import_names = import_names
        self._loaded_module_dirs = module_dirs
        return modules

    def _load_modules(
        self,
        client: FearClient,
    ) -> tuple[list[Module], set[str], set[Path]]:
        modules: list[Module] = []
        import_names: set[str] = set()
        module_dirs: set[Path] = set()
        self._generation += 1
        generation = self._generation
        load_started = time.perf_counter()
        self.module_load_durations = {}
        self.last_load_error = None

        try:
            self.importer._prepare_dependency_paths()

            installed = (
                self.module_manager.installed()
                if self.module_manager is not None
                else {}
            )
            if self.module_manager is not None:
                module_dirs = {
                    self.module_manager.storage.get_module_dir(
                        module_id,
                        version,
                    ).resolve()
                    for module_id, version in installed.items()
                }

            self.importer._purge_local_module_imports(
                self._loaded_module_dirs | module_dirs
            )

            for main_file in sorted(self.modules_path.glob("*/main.py")):
                module_id = main_file.parent.name

                if module_id.startswith(".") or module_id == "fur":
                    continue

                import_name = f"fear_builtin_{module_id}_g{generation}"
                import_names.add(import_name)

                log.debug("Importing built-in module %s", main_file)
                module_started = time.perf_counter()
                imported = self.importer._import_fur_module(import_name, main_file)
                modules.extend(
                    self.importer._instantiate_modules(
                        imported,
                        client,
                        module_id=module_id,
                    )
                )
                self.module_load_durations[module_id] = (
                    time.perf_counter() - module_started
                )

            if self.module_manager is not None:
                for module_id, version in sorted(installed.items()):
                    module_dir = self.module_manager.storage.get_module_dir(
                        module_id,
                        version,
                    )
                    manifest = self.module_manager.storage.read_manifest(
                        module_id,
                        version,
                    )

                    relative_entrypoint = PurePosixPath(manifest.entrypoint)
                    entrypoint = module_dir.joinpath(*relative_entrypoint.parts)

                    try:
                        entrypoint.resolve(strict=True).relative_to(
                            module_dir.resolve(strict=True)
                        )
                    except (OSError, ValueError) as exc:
                        raise RuntimeError(
                            f"Invalid entrypoint for {module_id}@{version}"
                        ) from exc

                    if entrypoint.is_symlink() or not entrypoint.is_file():
                        raise RuntimeError(
                            f"Module entrypoint is missing: {module_id}@{version}"
                        )

                    import_name = (
                        f"fear_fur_{module_id.replace('-', '_')}_"
                        f"{version.replace('.', '_')}_g{generation}"
                    )

                    self.importer._purge_local_module_imports(module_dirs)

                    log.debug(
                        "Importing FUR module %s@%s from %s",
                        module_id,
                        version,
                        entrypoint,
                    )

                    module_started = time.perf_counter()
                    imported = self.importer._import_fur_module(
                        import_name,
                        entrypoint,
                        module_dir,
                    )
                    import_names.add(import_name)
                    modules.extend(
                        self.importer._instantiate_modules(
                            imported,
                            client,
                            module_id=module_id,
                        )
                    )
                    self.module_load_durations[f"{module_id}@{version}"] = (
                        time.perf_counter() - module_started
                    )

            self.last_load_duration = time.perf_counter() - load_started
            self.last_load_at = (
                datetime.now().astimezone().isoformat(timespec="seconds")
            )
            return modules, import_names, module_dirs

        except Exception as exc:
            self.last_load_duration = time.perf_counter() - load_started
            self.last_load_at = (
                datetime.now().astimezone().isoformat(timespec="seconds")
            )
            self.last_load_error = f"{type(exc).__name__}: {exc}"
            self.importer._unload_instances(modules)
            self.importer._purge_imports(*import_names)
            raise

    # Compatibility delegates keep the loader's former helper surface stable.
    def _prepare_dependency_paths(self) -> None:
        self.importer._prepare_dependency_paths()

    @staticmethod
    def _import_fur_module(
        import_name: str,
        entrypoint: Path,
        module_root: Path | None = None,
    ):
        return ModuleImporter._import_fur_module(import_name, entrypoint, module_root)

    def load_in_client(self, fearClient: FearClient) -> None:
        previous = self._loaded_modules
        previous_import_names = self._loaded_import_names
        clients_connected = any(client.is_connected for client in fearClient.clients)

        try:
            loaded, import_names, module_dirs = self._load_modules(fearClient)
        except Exception:
            if previous and not clients_connected:
                self.handler_registry._add_module_handlers(fearClient, previous)
            raise

        if clients_connected:
            self.handler_registry._remove_module_handlers(fearClient, previous)

        try:
            self.handler_registry._add_module_handlers(fearClient, loaded)
        except Exception:
            self.handler_registry._remove_module_handlers(fearClient, loaded)
            self.importer._unload_instances(loaded)
            self.importer._purge_imports(*import_names)
            if previous:
                self.handler_registry._add_module_handlers(fearClient, previous)
            raise

        self.importer._unload_instances(previous)
        stale_import_names = previous_import_names - import_names
        self.importer._purge_imports(*stale_import_names)

        self.modules = loaded
        self._loaded_modules = loaded
        self._loaded_import_names = import_names
        self._loaded_module_dirs = module_dirs

        log.info("Loaded %d modules", len(loaded))

    async def run_async_load_hooks(self) -> None:
        """Run optional async startup hooks for currently loaded modules."""
        await self.importer._run_async_load_hooks(self._loaded_modules)

    async def run_async_unload_hooks(self) -> None:
        """Run optional async shutdown hooks before replacing loaded modules."""
        for module in reversed(self._loaded_modules):
            hook = getattr(module, "on_unload_async", None)
            if callable(hook):
                try:
                    await hook()
                except Exception:
                    log.exception(
                        "Failed async unload hook for module %s",
                        module.name,
                    )

    async def unload_all_async(self, fearClient: FearClient) -> None:
        """Remove registered handlers and unload all loaded modules safely."""
        if not self._loaded_modules:
            return
        self.handler_registry._remove_module_handlers(fearClient, self._loaded_modules)
        await self.importer._unload_instances_async(self._loaded_modules)
        self.importer._purge_imports(*self._loaded_import_names)
        self.modules = []
        self._loaded_modules = []
        self._loaded_import_names = set()
        self._loaded_module_dirs = set()
