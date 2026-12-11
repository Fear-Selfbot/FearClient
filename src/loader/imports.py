from __future__ import annotations

import importlib
import importlib.util
import inspect
import logging
import sys
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

from fearModule import Module
from fearModule.client import FearClient

if TYPE_CHECKING:
    from src.fur.manager import ModuleManager

log = logging.getLogger(__name__)


class ModuleImporter:
    """Own Python import paths, module imports, and module instance lifecycle."""

    def __init__(
        self,
        dependency_path: Path,
        module_manager: ModuleManager | None,
    ) -> None:
        self.dependency_path = Path(dependency_path)
        self.module_manager = module_manager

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
                self._is_relative_to(path, dependency_root) for path in imported_paths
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
                python_version = (
                    f"python{sys.version_info.major}.{sys.version_info.minor}"
                )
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
        except OSError, ValueError:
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
            ModuleImporter._purge_imports(import_name)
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
            ModuleImporter._unload_instances(instances)
            raise

        return instances

    @staticmethod
    def _purge_imports(*package_names: str) -> None:
        for package_name in package_names:
            for loaded_name in tuple(sys.modules):
                if loaded_name == package_name or loaded_name.startswith(
                    f"{package_name}."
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
