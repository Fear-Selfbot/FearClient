from pathlib import Path

from .models import Package


class ModuleManager:
    def __init__(
        self,
        modules_dir: Path,
        data_dir: Path,
    ) -> None:
        self.modules_dir = modules_dir.resolve()
        self.data_dir = data_dir.resolve()
        self.deps_dir = self.data_dir / "module-deps"

        self.registry = ...
        self.downloader = ...
        self.archive = ...
        self.dependencies = ...
        self.storage = ...
        self.transaction = ...

    def list_packages(self) -> list[Package]:
        """Return available packages from FUR."""
        raise NotImplementedError

    def installed(self) -> dict[str, str]:
        """Return installed modules and their versions."""
        raise NotImplementedError

    def install(self, module_id: str) -> str:
        """Install a module from FUR."""
        raise NotImplementedError

    def update(self, module_id: str) -> str:
        """Update an installed module."""
        raise NotImplementedError

    def remove(self, module_id: str) -> None:
        """Remove an installed module."""
        raise NotImplementedError
