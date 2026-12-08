from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Final

from .exceptions import DependencyInstallError

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT: Final = 600.0
OUTPUT_LIMIT: Final = 4000


class DependencyManager:
    """Manage isolated Python environments for Fear modules."""

    def __init__(
        self,
        dependencies_dir: Path,
        uv_executable: str = "uv",
        python: str | Path | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        if timeout <= 0:
            raise ValueError("Timeout must be greater than zero")

        self.dependencies_dir = Path(dependencies_dir).resolve()
        self.uv_executable = uv_executable
        self.python = str(python or sys.executable)
        self.timeout = timeout

    def get_environment_path(self, module_id: str) -> Path:
        self._validate_module_id(module_id)
        return self.dependencies_dir / module_id

    def get_python_path(self, module_id: str) -> Path:
        environment = self.get_environment_path(module_id)

        if sys.platform == "win32":
            return environment / "Scripts" / "python.exe"

        return environment / "bin" / "python"

    def is_installed(self, module_id: str) -> bool:
        environment = self.get_environment_path(module_id)
        python = self.get_python_path(module_id)

        return (
            environment.is_dir()
            and not environment.is_symlink()
            and (environment / "pyvenv.cfg").is_file()
            and python.is_file()
        )

    async def install(
        self,
        module_id: str,
        module_dir: Path,
    ) -> Path:
        """Install locked dependencies into the module's isolated environment."""
        self._validate_module_id(module_id)

        module_dir = self._validate_module_directory(module_dir)
        environment = self.get_environment_path(module_id)

        if environment.is_symlink():
            raise DependencyInstallError(
                f"Environment cannot be a symlink: {environment}"
            )

        if environment.exists() and not environment.is_dir():
            raise DependencyInstallError(
                f"Environment path is not a directory: {environment}"
            )

        try:
            self.dependencies_dir.mkdir(parents=True, exist_ok=True)

            await self._run_uv(
                module_dir=module_dir,
                environment=environment,
            )

        except DependencyInstallError:
            raise
        except OSError as exc:
            raise DependencyInstallError(
                f"Failed to prepare environment for {module_id}: {exc}"
            ) from exc

        log.info("Installed dependencies for module %s", module_id)

        return environment

    async def remove(self, module_id: str) -> None:
        """Remove a module's isolated environment."""
        environment = self.get_environment_path(module_id)

        if not environment.exists() and not environment.is_symlink():
            return

        if environment.is_symlink():
            raise DependencyInstallError(
                f"Refusing to remove symlink environment: {environment}"
            )

        try:
            await asyncio.to_thread(shutil.rmtree, environment)
        except OSError as exc:
            raise DependencyInstallError(
                f"Failed to remove environment for {module_id}: {exc}"
            ) from exc

        log.info("Removed dependency environment for module %s", module_id)

    async def _run_uv(
        self,
        module_dir: Path,
        environment: Path,
    ) -> None:
        executable = shutil.which(self.uv_executable)

        if executable is None:
            candidate = Path(self.uv_executable)

            if candidate.is_file():
                executable = str(candidate.resolve())

        if executable is None:
            raise DependencyInstallError(
                f"uv executable not found: {self.uv_executable}"
            )

        env = os.environ.copy()
        env["UV_PROJECT_ENVIRONMENT"] = str(environment)
        env["UV_NO_PROGRESS"] = "1"

        command = [
            executable,
            "sync",
            "--locked",
            "--no-dev",
            "--no-install-project",
            "--project",
            str(module_dir),
            "--python",
            self.python,
            "--no-progress",
        ]

        log.debug("Installing module dependencies: %s", module_dir)

        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=module_dir,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=self.timeout,
                )
            except TimeoutError:
                process.kill()
                await process.communicate()

                raise DependencyInstallError(
                    f"Dependency installation timed out after {self.timeout:g} seconds"
                )

        except OSError as exc:
            raise DependencyInstallError(f"Failed to execute uv: {exc}") from exc

        if process.returncode != 0:
            output = (
                (stderr or stdout)
                .decode(
                    "utf-8",
                    errors="replace",
                )
                .strip()
            )

            if len(output) > OUTPUT_LIMIT:
                output = output[-OUTPUT_LIMIT:]

            raise DependencyInstallError(
                f"uv sync failed with exit code {process.returncode}:\n"
                f"{output or 'No output'}"
            )

    @staticmethod
    def _validate_module_id(module_id: str) -> None:
        if (
            not module_id
            or len(module_id) > 64
            or not module_id.isascii()
            or any(
                not (char.islower() or char.isdigit() or char == "-")
                for char in module_id
            )
            or module_id.startswith("-")
            or module_id.endswith("-")
            or "--" in module_id
        ):
            raise DependencyInstallError(f"Invalid module ID: {module_id!r}")

    @staticmethod
    def _validate_module_directory(module_dir: Path) -> Path:
        module_dir = Path(module_dir)

        if module_dir.is_symlink():
            raise DependencyInstallError("Module directory cannot be a symlink")

        try:
            module_dir = module_dir.resolve(strict=True)
        except OSError as exc:
            raise DependencyInstallError(
                f"Module directory does not exist: {module_dir}"
            ) from exc

        if not module_dir.is_dir():
            raise DependencyInstallError(
                f"Module path is not a directory: {module_dir}"
            )

        for filename in ("pyproject.toml", "uv.lock"):
            path = module_dir / filename

            if path.is_symlink() or not path.is_file():
                raise DependencyInstallError(f"Module is missing a regular {filename}")

        return module_dir
