
from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path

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


class ModuleManager:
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

        self._lock = asyncio.Lock()

    # ---------------------------------------------------------
    # Registry
    # ---------------------------------------------------------

    async def refresh(self) -> None:
        """Fetch the latest FUR registry."""
        await self.registry.fetch()

    async def _ensure_registry(self) -> None:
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

    # ---------------------------------------------------------
    # Download
    # ---------------------------------------------------------

    async def _download_package(self, package: Package) -> str:
        """Download a package into a temporary directory."""
        with tempfile.TemporaryDirectory(
            prefix="fur-download-",
            dir=self.storage.fur_dir,
        ) as temporary_dir:
            archive_path = Path(temporary_dir) / f"{package.id}-{package.version}.zip"

            await self.downloader.download(
                package,
                archive_path,
            )

            # The caller must complete its transaction before this
            # temporary directory is cleaned up.
            return await self._install_downloaded_package(
                package,
                archive_path,
            )

    async def _install_downloaded_package(
        self,
        package: Package,
        archive_path: Path,
    ) -> str:
        return await self.transaction.install(
            package=package,
            archive_path=archive_path,
            install_dependencies=self._install_dependencies,
        )

    async def _update_downloaded_package(
        self,
        package: Package,
        archive_path: Path,
    ) -> str:
        return await self.transaction.update(
            package=package,
            archive_path=archive_path,
            install_dependencies=self._install_dependencies,
        )

    # ---------------------------------------------------------
    # Install
    # ---------------------------------------------------------

    async def install(self, module_id: str) -> str:
        """Install the latest version of a module."""
        async with self._lock:
            await self._ensure_registry()

            if self.storage.is_installed(module_id):
                raise ModuleAlreadyInstalledError(
                    f"Module is already installed: {module_id}"
                )

            package = self.get_package(module_id)

            if package is None:
                raise ModuleNotFoundError(f"Module not found in FUR: {module_id}")

            log.info(
                "Installing module %s@%s",
                package.id,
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

                version = await self._install_downloaded_package(
                    package,
                    archive_path,
                )

            log.info(
                "Successfully installed %s@%s",
                module_id,
                version,
            )

            return version

    # ---------------------------------------------------------
    # Update
    # ---------------------------------------------------------

    async def update(self, module_id: str) -> str:
        """Update an installed module to the latest version."""
        async with self._lock:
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

    # ---------------------------------------------------------
    # Remove
    # ---------------------------------------------------------

    async def remove(self, module_id: str) -> None:
        """Remove an installed module and all its versions."""
        async with self._lock:
            if not self.storage.is_installed(module_id):
                raise ModuleNotInstalledError(f"Module is not installed: {module_id}")

            log.info("Removing module %s", module_id)

            await asyncio.to_thread(
                self.storage.remove_module,
                module_id,
            )

            log.info("Successfully removed module %s", module_id)
