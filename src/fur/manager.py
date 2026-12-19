from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path

from fearModule.fur.manager import ModuleManager as ModuleManagerInterface
from fearModule.types import ProgressCallback

from .archive import ModuleArchive
from .dependencies import DependencyManager
from .downloader import ModuleDownloader
from .exceptions import (
    ModuleAlreadyInstalledError,
    ModuleNotFoundError,
    ModuleNotInstalledError,
    ModuleTransactionError,
)
from .models import Package
from .registry import RegistryClient
from .storage import ModuleStorage
from .transaction import ModuleTransaction

log = logging.getLogger(__name__)


class ModuleManager(ModuleManagerInterface):
    """Manage FUR modules and their installation lifecycle."""

    def __init__(
        self,
        modules_dir: Path,
        data_dir: Path,
        registry: RegistryClient | None = None,
        downloader: ModuleDownloader | None = None,
        archive: ModuleArchive | None = None,
        dependencies: DependencyManager | None = None,
        storage: ModuleStorage | None = None,
    ) -> None:
        self.storage = storage or ModuleStorage(
            modules_dir=modules_dir,
            data_dir=data_dir,
        )

        self.modules_dir = self.storage.modules_dir
        self.data_dir = self.storage.data_dir
        self.deps_dir = self.storage.dependencies_dir

        self.registry = registry or RegistryClient()
        self.downloader = downloader or ModuleDownloader()
        self.archive = archive or ModuleArchive()

        self.dependencies = dependencies or DependencyManager(
            dependencies_dir=self.storage.dependencies_dir,
        )

        self.transaction = ModuleTransaction(
            storage=self.storage,
            archive=self.archive,
        )

        self._module_locks: dict[str, asyncio.Lock] = {}
        self._registry_lock = asyncio.Lock()

    def _module_lock(self, module_id: str) -> asyncio.Lock:
        return self._module_locks.setdefault(module_id, asyncio.Lock())

    # ---------------------------------------------------------
    # Registry
    # ---------------------------------------------------------

    async def refresh(self) -> None:
        """Fetch the latest FUR registry."""
        await self.registry.fetch()

    async def _ensure_registry(self) -> None:
        async with self._registry_lock:
            if self.registry.registry is None:
                await self.refresh()

    def list_packages(self) -> list[Package]:
        """Return all available package versions."""
        modules = self.registry.list_modules()
        packages: list[Package] = []

        for module_id, module in modules.items():
            for version, release in module.versions.items():
                packages.append(
                    Package(
                        id=module_id,
                        version=version,
                        archive=release.archive,
                        sha256=release.sha256,
                    )
                )

        return packages

    def get_package(
        self,
        module_id: str,
        version: str | None = None,
    ) -> Package | None:
        """Return a specific package version or the latest one."""
        module = self.registry.get_module(module_id)

        if module is None:
            return None

        selected_version = version or module.latest
        release = module.versions.get(selected_version)

        if release is None:
            return None

        return Package(
            id=module_id,
            version=selected_version,
            archive=release.archive,
            sha256=release.sha256,
        )

    # ---------------------------------------------------------
    # Installed modules
    # ---------------------------------------------------------

    def installed(self) -> dict[str, str]:
        """Return installed modules and their active versions."""
        return self.storage.installed()

    def is_installed(self, module_id: str) -> bool:
        """Check whether a module is installed."""
        return self.storage.is_installed(module_id)

    def get_installed_version(self, module_id: str) -> str | None:
        """Return the active version of a module."""
        return self.storage.get_installed_version(module_id)

    # ---------------------------------------------------------
    # Dependency installation
    # ---------------------------------------------------------

    async def _install_dependencies(
        self,
        module_id: str,
        module_dir: Path,
        dependency_dir: Path,
    ) -> None:
        """Install dependencies into the transaction's target environment."""
        version = module_dir.name

        expected_environment = self.dependencies.get_environment_path(
            module_id,
            version,
        )

        if dependency_dir != expected_environment:
            raise ModuleTransactionError(
                f"Unexpected dependency environment path: {dependency_dir}"
            )

        await self.dependencies.install(
            module_id=module_id,
            version=version,
            module_dir=module_dir,
        )

    async def _report_progress(
        self,
        progress: ProgressCallback | None,
        stage: str,
    ) -> None:
        if progress is None:
            return

        try:
            await progress(stage)
        except Exception:
            log.exception("Failed to report FUR installation progress")

    def _prepare_package_version(self, package: Package) -> None:
        """Remove stale artifacts for an inactive version before reinstalling it."""
        module_dir = self.storage.get_module_dir(package.id, package.version)
        dependency_dir = self.storage.get_dependency_dir(
            package.id,
            package.version,
        )

        has_module = module_dir.exists() or module_dir.is_symlink()
        has_dependencies = dependency_dir.exists() or dependency_dir.is_symlink()

        if not has_module and not has_dependencies:
            return

        self.storage.remove_module_version(package.id, package.version)

    async def _install_downloaded_package(
        self,
        package: Package,
        archive_path: Path,
        progress: ProgressCallback | None = None,
    ) -> str:
        """Install a validated package archive using the shared transaction."""
        previous_version = self.storage.get_installed_version(package.id)

        if previous_version == package.version:
            raise ModuleAlreadyInstalledError(
                f"Module is already installed at version "
                f"{package.version}: {package.id}"
            )

        operation = "Installing" if previous_version is None else "Switching"
        log.info(
            "%s module %s%s",
            operation,
            package.id,
            f" from {previous_version}" if previous_version else "",
        )

        self._prepare_package_version(package)

        if previous_version is None:
            installed_version = await self.transaction.install(
                package=package,
                archive_path=archive_path,
                install_dependencies=self._install_dependencies,
                progress=progress,
            )
        else:
            installed_version = await self.transaction.update(
                package=package,
                archive_path=archive_path,
                install_dependencies=self._install_dependencies,
                progress=progress,
            )

        log.info(
            "Successfully installed %s@%s",
            package.id,
            installed_version,
        )
        return installed_version

    # ---------------------------------------------------------
    # Install
    # ---------------------------------------------------------

    async def install(
        self,
        module_id: str,
        version: str | None = None,
        progress: ProgressCallback | None = None,
    ) -> str:
        """Install a module version or switch an installed module to another version."""
        async with self._module_lock(module_id):
            await self._ensure_registry()

            package = self.get_package(module_id, version)

            if package is None:
                requested = f"{module_id}@{version}" if version else module_id
                raise ModuleNotFoundError(
                    f"Module version not found in FUR: {requested}"
                )

            if self.storage.get_installed_version(module_id) == package.version:
                raise ModuleAlreadyInstalledError(
                    f"Module is already installed at version "
                    f"{package.version}: {module_id}"
                )

            with tempfile.TemporaryDirectory(
                prefix="fur-download-",
                dir=self.storage.fur_dir,
            ) as temporary_dir:
                archive_path = (
                    Path(temporary_dir) / f"{package.id}-{package.version}.zip"
                )

                await self._report_progress(
                    progress,
                    "Скачивание архива и проверка SHA256",
                )

                await self.downloader.download(
                    package,
                    archive_path,
                )

                return await self._install_downloaded_package(
                    package,
                    archive_path,
                    progress,
                )

    async def install_archive(
        self,
        archive_path: Path,
        progress: ProgressCallback | None = None,
    ) -> Package:
        """Install a local ZIP archive after validating its manifest and contents."""
        package = await asyncio.to_thread(self.archive.inspect, archive_path)
        async with self._module_lock(package.id):
            await self._install_downloaded_package(
                package,
                archive_path,
                progress,
            )
            return package

    async def install_url(
        self,
        url: str,
        sha256: str | None = None,
        progress: ProgressCallback | None = None,
    ) -> Package:
        """Download and install a direct ZIP URL using the normal FUR transaction."""
        with tempfile.TemporaryDirectory(
            prefix="fur-url-",
            dir=self.storage.fur_dir,
        ) as temporary_dir:
            archive_path = Path(temporary_dir) / "module.zip"

            await self._report_progress(
                progress,
                "Скачивание архива и проверка SHA256",
            )
            await self.downloader.download_url(
                url,
                archive_path,
                sha256=sha256,
            )

            package = await asyncio.to_thread(
                self.archive.inspect,
                archive_path,
            )
            async with self._module_lock(package.id):
                await self._install_downloaded_package(
                    package,
                    archive_path,
                    progress,
                )
                return package

    # ---------------------------------------------------------
    # Update
    # ---------------------------------------------------------

    async def update(self, module_id: str) -> str:
        """Update an installed module to the latest version."""
        async with self._module_lock(module_id):
            await self._ensure_registry()

            previous_version = self.storage.get_installed_version(module_id)

            if previous_version is None:
                raise ModuleNotInstalledError(f"Module is not installed: {module_id}")

            package = self.get_package(module_id)

            if package is None:
                raise ModuleNotFoundError(f"Module not found in FUR: {module_id}")

            if package.version == previous_version:
                log.info(
                    "Module %s is already up to date",
                    module_id,
                )
                return previous_version

            log.info(
                "Updating module %s from %s to %s",
                module_id,
                previous_version,
                package.version,
            )

            with tempfile.TemporaryDirectory(
                prefix="fur-download-",
                dir=self.storage.fur_dir,
            ) as temporary_dir:
                archive_path = (
                    Path(temporary_dir) / f"{package.id}-{package.version}.zip"
                )

                await self.downloader.download(
                    package,
                    archive_path,
                )

                version = await self._update_downloaded_package(
                    package,
                    archive_path,
                )

            log.info(
                "Successfully updated %s to %s",
                module_id,
                version,
            )

            return version

    async def _update_downloaded_package(
        self,
        package: Package,
        archive_path: Path,
    ) -> str:
        self._prepare_package_version(package)

        return await self.transaction.update(
            package=package,
            archive_path=archive_path,
            install_dependencies=self._install_dependencies,
        )

    # ---------------------------------------------------------
    # Remove
    # ---------------------------------------------------------

    async def remove(self, module_id: str) -> None:
        """Remove an installed module and all its versions."""
        async with self._module_lock(module_id):
            if not self.storage.is_installed(module_id):
                raise ModuleNotInstalledError(f"Module is not installed: {module_id}")

            log.info("Removing module %s", module_id)

            await asyncio.to_thread(
                self.storage.remove_module,
                module_id,
            )

            log.info("Successfully removed module %s", module_id)
