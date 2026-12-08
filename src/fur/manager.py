
from pathlib import Path

from .downloader import ModuleDownloader
from .models import Package
from .registry import RegistryClient


class ModuleManager:
    def __init__(
        self,
        modules_dir: Path,
        data_dir: Path,
        registry: RegistryClient | None = None,
        downloader: ModuleDownloader | None = None,
    ) -> None:
        self.modules_dir = modules_dir.resolve()
        self.data_dir = data_dir.resolve()
        self.deps_dir = self.data_dir / "module-deps"

        self.registry = registry or RegistryClient()
        self.downloader = downloader or ModuleDownloader()

    async def refresh(self) -> None:
        """Fetch the latest FUR registry."""
        await self.registry.fetch()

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

    def installed(self) -> dict[str, str]:
        """Return installed modules and their versions."""
        raise NotImplementedError

    async def install(self, module_id: str) -> str:
        """Install the latest version of a module."""
        raise NotImplementedError

    async def update(self, module_id: str) -> str:
        """Update an installed module to the latest version."""
        raise NotImplementedError

    async def remove(self, module_id: str) -> None:
        """Remove an installed module."""
        raise NotImplementedError
