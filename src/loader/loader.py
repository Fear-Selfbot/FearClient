from __future__ import annotations

import importlib
import importlib.util
import inspect
import logging
import sys
import time
from datetime import datetime
from pathlib import Path, PurePosixPath
from types import ModuleType
from typing import TYPE_CHECKING, Any

from fearModule import Module
from fearModule.client import FearClient
from fearModule.loader.loader import ModuleLoader as ModuleLoaderInterface
from pyrogram import Client
from pyrogram.handlers import Handler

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
            self._prepare_dependency_paths()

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

            self._purge_local_module_imports(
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
                imported = self._import_fur_module(import_name, main_file)
                modules.extend(self._instantiate_modules(imported, client))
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

                    self._purge_local_module_imports(module_dirs)

                    log.debug(
                        "Importing FUR module %s@%s from %s",
                        module_id,
                        version,
                        entrypoint,
                    )

                    module_started = time.perf_counter()
                    imported = self._import_fur_module(
                        import_name,
                        entrypoint,
                        module_dir,
                    )
                    import_names.add(import_name)
                    modules.extend(self._instantiate_modules(imported, client))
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
            self.last_load_at = datetime.now().astimezone().isoformat(
                timespec="seconds"
            )
            self.last_load_error = f"{type(exc).__name__}: {exc}"
            self._unload_instances(modules)
            self._purge_imports(*import_names)
            raise

    def _prepare_dependency_paths(self) -> None:
        """Expose active module environments to the shared Python runtime."""
        if self.module_manager is None:
            if self.dependency_path.is_dir():
                self._add_legacy_dependency_paths(self.dependency_path)
            return

        dependency_root = self.module_manager.storage.dependencies_dir.resolve()

        # A restart reloads modules inside the same interpreter. Remove cached
        # imports that came from old FUR environments before exposing new ones.
        for name, imported in tuple(sys.modules.items()):
            imported_paths: list[Path] = []
            file_path = getattr(imported, "__file__", None)
            if file_path:
                imported_paths.append(Path(file_path))

            package_path = getattr(imported, "__path__", None)
            if package_path:
                imported_paths.extend(Path(value) for value in package_path)

            if any(
                self._is_relative_to(path, dependency_root)
                for path in imported_paths
            ):
                del sys.modules[name]

        sys.path[:] = [
            entry
            for entry in sys.path
            if not self._is_relative_to(Path(entry or ".").resolve(), dependency_root)
        ]

        site_packages: list[Path] = []

        for module_id, version in sorted(self.module_manager.installed().items()):
            environment = self.module_manager.dependencies.get_environment_path(
                module_id,
                version,
            )

            if sys.platform == "win32":
                path = environment / "Lib" / "site-packages"
            else:
                python_version = f"python{sys.version_info.major}.{sys.version_info.minor}"
                path = environment / "lib" / python_version / "site-packages"

            if not path.is_dir() or path.is_symlink():
                raise RuntimeError(
                    f"Dependency environment is missing for {module_id}@{version}: "
                    f"{path}"
                )

            site_packages.append(path.resolve())

        # Runtime site-packages already precede these paths. Appending module
        # environments keeps their private copies from shadowing FearClient's
        # SDK and shared runtime dependencies while still exposing module-only
        # packages to imports.
        for path in site_packages:
            value = str(path)
            if value not in sys.path:
                sys.path.append(value)

        importlib.invalidate_caches()

    @classmethod
    def _purge_local_module_imports(cls, module_roots: set[Path]) -> None:
        if not module_roots:
            return

        for name, imported in tuple(sys.modules.items()):
            if name.startswith("fear_fur_"):
                continue

            imported_paths: list[Path] = []
            file_path = getattr(imported, "__file__", None)
            if file_path:
                imported_paths.append(Path(file_path))

            package_path = getattr(imported, "__path__", None)
            if package_path:
                imported_paths.extend(Path(value) for value in package_path)

            if any(
                cls._is_relative_to(path, root)
                for path in imported_paths
                for root in module_roots
            ):
                del sys.modules[name]

        importlib.invalidate_caches()

    @staticmethod
    def _is_relative_to(path: Path, parent: Path) -> bool:
        try:
            path.resolve().relative_to(parent)
        except (OSError, ValueError):
            return False
        return True

    @staticmethod
    def _add_legacy_dependency_paths(dependency_root: Path) -> None:
        for path in sorted(dependency_root.glob("*"), reverse=True):
            if path.is_dir() and not path.name.startswith("."):
                value = str(path)
                if value not in sys.path:
                    sys.path.append(value)

    @staticmethod
    def _import_fur_module(
        import_name: str,
        entrypoint: Path,
        module_root: Path | None = None,
    ) -> ModuleType:
        spec = importlib.util.spec_from_file_location(
            import_name,
            entrypoint,
            submodule_search_locations=[str(entrypoint.parent)],
        )

        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot create module spec for {entrypoint}")

        imported = importlib.util.module_from_spec(spec)
        imported.__package__ = import_name
        imported.__path__ = [str(entrypoint.parent)]  # type: ignore[attr-defined]
        sys.modules[import_name] = imported

        search_path = str(module_root or entrypoint.parent)
        # Keep runtime and installed dependency paths ahead of the module
        # source root. The root is still available for absolute local imports,
        # but cannot shadow a package supplied by FearClient.
        sys.path.append(search_path)

        try:
            spec.loader.exec_module(imported)
        except Exception:
            ModuleLoader._purge_imports(import_name)
            raise
        finally:
            try:
                sys.path.remove(search_path)
            except ValueError:
                pass

        return imported

    @staticmethod
    def _instantiate_modules(
        imported: ModuleType,
        client: FearClient,
    ) -> list[Module]:
        instances: list[Module] = []

        try:
            for _, cls in inspect.getmembers(imported, inspect.isclass):
                if (
                    issubclass(cls, Module)
                    and cls is not Module
                    and cls.__module__ == imported.__name__
                ):
                    instance = cls(client)
                    try:
                        instance.on_load()
                    except Exception:
                        try:
                            instance.on_unload()
                        except Exception:
                            log.exception(
                                "Failed to clean up partially loaded module %s",
                                cls.__name__,
                            )
                        raise

                    instances.append(instance)
                    log.info(
                        "Loaded module %s v%s",
                        instance.name,
                        instance.version,
                    )

        except Exception:
            ModuleLoader._unload_instances(instances)
            raise

        return instances

    @staticmethod
    def _purge_imports(*package_names: str) -> None:
        for package_name in package_names:
            for loaded_name in tuple(sys.modules):
                if (
                    loaded_name == package_name
                    or loaded_name.startswith(f"{package_name}.")
                ):
                    del sys.modules[loaded_name]

        importlib.invalidate_caches()

    @staticmethod
    def _unload_instances(modules: list[Module]) -> None:
        for module in reversed(modules):
            try:
                module.on_unload()
            except Exception:
                log.exception("Failed to unload module %s", type(module).__name__)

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

    def load_in_client(self, fearClient: FearClient) -> None:
        previous = self._loaded_modules
        previous_import_names = self._loaded_import_names
        clients_connected = any(client.is_connected for client in fearClient.clients)

        try:
            loaded, import_names, module_dirs = self._load_modules(fearClient)
        except Exception:
            if previous and not clients_connected:
                self._add_module_handlers(fearClient, previous)
            raise

        if clients_connected:
            self._remove_module_handlers(fearClient, previous)

        try:
            self._add_module_handlers(fearClient, loaded)
        except Exception:
            self._remove_module_handlers(fearClient, loaded)
            self._unload_instances(loaded)
            self._purge_imports(*import_names)
            if previous:
                self._add_module_handlers(fearClient, previous)
            raise

        self._unload_instances(previous)
        stale_import_names = previous_import_names - import_names
        self._purge_imports(*stale_import_names)

        self.modules = loaded
        self._loaded_modules = loaded
        self._loaded_import_names = import_names
        self._loaded_module_dirs = module_dirs

        log.info("Loaded %d modules", len(loaded))
