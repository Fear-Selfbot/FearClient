from __future__ import annotations

import asyncio
import logging
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path

from fearModule.fur.transaction import ModuleTransaction as ModuleTransactionInterface

from .archive import ModuleArchive
from .exceptions import ArchiveError, ModuleTransactionError
from .models import Package
from .storage import ModuleStorage

log = logging.getLogger(__name__)

DependencyInstaller = Callable[
    [str, Path, Path],
    Awaitable[None],
]
ProgressCallback = Callable[[str], Awaitable[None]]


class ModuleTransaction(ModuleTransactionInterface):
    """Apply module installations and updates with rollback support."""

    def __init__(
        self,
        storage: ModuleStorage,
        archive: ModuleArchive | None = None,
    ) -> None:
        self.storage = storage
        self.archive = archive or ModuleArchive()
        self._lock = asyncio.Lock()

    async def install(
        self,
        package: Package,
        archive_path: Path,
        install_dependencies: DependencyInstaller,
        progress: ProgressCallback | None = None,
    ) -> str:
        """Install a module that is not currently installed."""
        return await self._apply(
            package=package,
            archive_path=archive_path,
            install_dependencies=install_dependencies,
            expected_previous_version=None,
            progress=progress,
        )

    async def update(
        self,
        package: Package,
        archive_path: Path,
        install_dependencies: DependencyInstaller,
        progress: ProgressCallback | None = None,
    ) -> str:
        """Install a new version while preserving the previous version."""
        previous_version = self.storage.get_installed_version(package.id)

        if previous_version is None:
            raise ModuleTransactionError(
                f"Cannot update a module that is not installed: {package.id}"
            )

        if previous_version == package.version:
            raise ModuleTransactionError(
                f"Module is already at version {package.version}: {package.id}"
            )

        return await self._apply(
            package=package,
            archive_path=archive_path,
            install_dependencies=install_dependencies,
            expected_previous_version=previous_version,
            progress=progress,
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

    async def _apply(
        self,
        package: Package,
        archive_path: Path,
        install_dependencies: DependencyInstaller,
        expected_previous_version: str | None,
        progress: ProgressCallback | None,
    ) -> str:
        async with self._lock:
            current_version = self.storage.get_installed_version(package.id)

            if current_version != expected_previous_version:
                raise ModuleTransactionError(
                    f"Installation state changed for {package.id}: "
                    f"expected {expected_previous_version!r}, "
                    f"got {current_version!r}"
                )

            module_dir = self.storage.get_module_dir(
                package.id,
                package.version,
            )
            dependency_dir = self.storage.get_dependency_dir(
                package.id,
                package.version,
            )

            if module_dir.exists() or module_dir.is_symlink():
                raise ModuleTransactionError(
                    f"Module version already exists: {package.id}@{package.version}"
                )

            if dependency_dir.exists() or dependency_dir.is_symlink():
                raise ModuleTransactionError(
                    f"Dependency environment already exists: "
                    f"{package.id}@{package.version}"
                )

            module_created = False
            dependencies_created = False

            try:
                await self._report_progress(progress, "Проверка архива и распаковка")

                extraction_task = asyncio.create_task(
                    asyncio.to_thread(
                        self.archive.extract,
                        archive_path,
                        module_dir,
                        package,
                    )
                )

                try:
                    await asyncio.shield(extraction_task)
                except asyncio.CancelledError:
                    try:
                        await extraction_task
                    except (ArchiveError, OSError):
                        pass

                    module_created = module_dir.exists()
                    raise

                module_created = True

                dependency_dir.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                await self._report_progress(progress, "Установка зависимостей")

                await install_dependencies(
                    package.id,
                    module_dir,
                    dependency_dir,
                )

                dependencies_created = dependency_dir.exists()

                if not dependency_dir.is_dir() or dependency_dir.is_symlink():
                    raise ModuleTransactionError(
                        f"Dependency installer did not create a valid "
                        f"environment: {dependency_dir}"
                    )

                await self._report_progress(progress, "Активация модуля")
                self.storage.activate(
                    package.id,
                    package.version,
                )

            except asyncio.CancelledError:
                await self._rollback(
                    module_dir=module_dir,
                    dependency_dir=dependency_dir,
                    module_created=module_created,
                    dependencies_created=dependencies_created,
                )
                raise

            except Exception as exc:
                await self._rollback(
                    module_dir=module_dir,
                    dependency_dir=dependency_dir,
                    module_created=module_created,
                    dependencies_created=dependencies_created,
                )

                if isinstance(exc, ModuleTransactionError):
                    raise

                raise ModuleTransactionError(
                    f"Failed to install {package.id}@{package.version}: {exc}"
                ) from exc

            log.info(
                "Installed module %s@%s",
                package.id,
                package.version,
            )

            return package.version

    async def _rollback(
        self,
        module_dir: Path,
        dependency_dir: Path,
        module_created: bool,
        dependencies_created: bool,
    ) -> None:
        """Remove artifacts created by a failed transaction."""
        paths: list[Path] = []

        if dependencies_created or dependency_dir.exists():
            paths.append(dependency_dir)

        if module_created or module_dir.exists():
            paths.append(module_dir)

        for path in paths:
            try:
                await asyncio.to_thread(
                    self._remove_directory,
                    path,
                )
            except OSError:
                log.exception(
                    "Failed to clean up transaction artifact: %s",
                    path,
                )

    @staticmethod
    def _remove_directory(path: Path) -> None:
        if not path.exists() and not path.is_symlink():
            return

        if path.is_symlink():
            raise OSError(f"Refusing to remove symlink: {path}")

        if not path.is_dir():
            raise OSError(f"Expected a directory: {path}")

        shutil.rmtree(path)
