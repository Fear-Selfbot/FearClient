from __future__ import annotations

import asyncio
import importlib.metadata
import logging
import os
import re
import shutil
import sys
import tomllib
from pathlib import Path
from typing import Final

from fearModule.fur.dependencies import DependencyManager as DependencyManagerInterface
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from .exceptions import DependencyInstallError

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT: Final = 600.0
OUTPUT_LIMIT: Final = 4000
RUNTIME_PACKAGE_ROOTS: Final = frozenset(
    {"fearmodule", "kurigram", "packaging", "sqlalchemy"}
)

_VERSION_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


class DependencyManager(DependencyManagerInterface):
    """Manage isolated environments for individual module versions."""

    def __init__(
        self,
        dependencies_dir: Path,
        uv_executable: str = "uv",
        python: str | Path | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        if timeout <= 0:
            raise ValueError("Timeout must be greater than zero")

        dependencies_dir = Path(dependencies_dir)

        if dependencies_dir.is_symlink():
            raise DependencyInstallError("Dependencies directory cannot be a symlink")

        self.dependencies_dir = dependencies_dir.resolve()
        self.uv_executable = uv_executable
        self.python = str(python or sys.executable)
        self.timeout = timeout

    def get_environment_path(
        self,
        module_id: str,
        version: str,
    ) -> Path:
        self._validate_module_id(module_id)
        self._validate_version(version)

        module_root = self.dependencies_dir / module_id

        if module_root.is_symlink():
            raise DependencyInstallError(
                f"Module environment directory cannot be a symlink: {module_root}"
            )

        return module_root / version

    def get_python_path(
        self,
        module_id: str,
        version: str,
    ) -> Path:
        environment = self.get_environment_path(module_id, version)

        if sys.platform == "win32":
            return environment / "Scripts" / "python.exe"

        return environment / "bin" / "python"

    def is_installed(
        self,
        module_id: str,
        version: str,
    ) -> bool:
        environment = self.get_environment_path(module_id, version)
        python = self.get_python_path(module_id, version)
        config = environment / "pyvenv.cfg"

        return (
            environment.is_dir()
            and not environment.is_symlink()
            and config.is_file()
            and not config.is_symlink()
            and python.is_file()
        )

    async def install(
        self,
        module_id: str,
        version: str,
        module_dir: Path,
    ) -> Path:
        """Install module-specific dependencies into a version-specific env."""
        self._validate_module_id(module_id)
        self._validate_version(version)

        module_dir = self._validate_module_directory(module_dir)
        runtime_packages = self._runtime_packages()
        self._validate_runtime_requirements(module_dir, runtime_packages)
        environment = self.get_environment_path(module_id, version)

        if environment.exists() or environment.is_symlink():
            raise DependencyInstallError(f"Environment already exists: {environment}")

        try:
            environment.parent.mkdir(parents=True, exist_ok=True)

            await self._run_uv(
                module_dir=module_dir,
                environment=environment,
                runtime_packages=runtime_packages,
            )

        except DependencyInstallError:
            raise
        except OSError as exc:
            raise DependencyInstallError(
                f"Failed to prepare environment for {module_id}@{version}: {exc}"
            ) from exc

        if not self.is_installed(module_id, version):
            raise DependencyInstallError(
                f"uv did not create a valid environment: {environment}"
            )

        log.info(
            "Installed module-specific dependencies for %s@%s",
            module_id,
            version,
        )

        return environment

    @staticmethod
    def _runtime_packages() -> dict[str, str]:
        """Return runtime-provided distributions and their installed versions.

        Include installed dependencies of the runtime roots as well. This keeps
        the SDK/Kurigram/SQLAlchemy dependency chain in the FearClient
        environment instead of copying it into every FUR environment.
        """
        packages: dict[str, str] = {}
        pending = list(RUNTIME_PACKAGE_ROOTS)

        while pending:
            name = canonicalize_name(pending.pop())

            if name in packages:
                continue

            try:
                distribution = importlib.metadata.distribution(name)
            except importlib.metadata.PackageNotFoundError:
                continue

            packages[name] = distribution.version

            for raw_requirement in distribution.requires or ():
                requirement = Requirement(raw_requirement)
                dependency = canonicalize_name(requirement.name)

                try:
                    importlib.metadata.distribution(dependency)
                except importlib.metadata.PackageNotFoundError:
                    continue

                pending.append(dependency)

        return packages

    @staticmethod
    def _validate_runtime_requirements(
        module_dir: Path,
        runtime_packages: dict[str, str],
    ) -> None:
        """Reject module requirements that cannot use the runtime packages."""
        pyproject = module_dir / "pyproject.toml"

        try:
            project = tomllib.loads(pyproject.read_text(encoding="utf-8")).get(
                "project", {}
            )
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise DependencyInstallError(
                f"Cannot read module dependency metadata: {exc}"
            ) from exc

        for raw_requirement in project.get("dependencies", []):
            try:
                requirement = Requirement(raw_requirement)
            except Exception as exc:
                raise DependencyInstallError(
                    f"Invalid project dependency {raw_requirement!r}: {exc}"
                ) from exc

            if requirement.marker is not None and not requirement.marker.evaluate():
                continue

            name = canonicalize_name(requirement.name)
            if name not in RUNTIME_PACKAGE_ROOTS and name not in runtime_packages:
                continue

            installed_version = runtime_packages.get(name)
            if installed_version is None:
                raise DependencyInstallError(
                    f"Module requires runtime-provided package {name}, but it is "
                    "not installed in the FearClient environment"
                )

            if requirement.specifier and not requirement.specifier.contains(
                installed_version,
                prereleases=True,
            ):
                raise DependencyInstallError(
                    f"Module requires {requirement}, but FearClient provides "
                    f"{name}=={installed_version}. Update the module requirement "
                    "or FearClient runtime before installing this module."
                )

        # Git-based SDK pins often have no PEP 440 specifier in pyproject.toml.
        # Compare the resolved lock version too, so a module locked against a
        # newer FearModule API cannot silently run on the older runtime SDK.
        try:
            lock = tomllib.loads((module_dir / "uv.lock").read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise DependencyInstallError(
                f"Cannot read module dependency lockfile: {exc}"
            ) from exc

        # Every runtime-owned distribution in the dependency chain must
        # resolve to the exact version already loaded by FearClient. Checking
        # only the root packages would still allow transitive packages to be
        # duplicated or shadowed by a module environment.
        for package in lock.get("package", []):
            name = canonicalize_name(package.get("name", ""))
            if name not in runtime_packages and name not in RUNTIME_PACKAGE_ROOTS:
                continue

            locked_version = package.get("version")
            runtime_version = runtime_packages.get(name)

            if runtime_version is None:
                raise DependencyInstallError(
                    f"Module lockfile includes runtime package {name}=="
                    f"{locked_version}, but it is not installed in FearClient."
                )

            if locked_version != runtime_version:
                raise DependencyInstallError(
                    f"Module lockfile resolves runtime dependency "
                    f"{name}=={locked_version}, but FearClient provides "
                    f"{name}=={runtime_version}. The module must be locked "
                    "against the FearClient runtime dependency versions."
                )

    async def remove(
        self,
        module_id: str,
        version: str,
    ) -> None:
        """Remove a specific module version environment."""
        environment = self.get_environment_path(module_id, version)

        if not environment.exists() and not environment.is_symlink():
            return

        if environment.is_symlink():
            raise DependencyInstallError(
                f"Refusing to remove symlink environment: {environment}"
            )

        if not environment.is_dir():
            raise DependencyInstallError(
                f"Environment is not a directory: {environment}"
            )

        try:
            await asyncio.to_thread(shutil.rmtree, environment)
        except OSError as exc:
            raise DependencyInstallError(
                f"Failed to remove environment for {module_id}@{version}: {exc}"
            ) from exc

        try:
            environment.parent.rmdir()
        except OSError:
            pass

        log.info(
            "Removed dependency environment for %s@%s",
            module_id,
            version,
        )

    async def _run_uv(
        self,
        module_dir: Path,
        environment: Path,
        runtime_packages: dict[str, str],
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

        command = self._build_uv_command(
            executable=executable,
            module_dir=module_dir,
            runtime_packages=runtime_packages,
        )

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
            except asyncio.CancelledError:
                process.kill()
                await process.communicate()
                raise

        except DependencyInstallError:
            raise
        except asyncio.CancelledError:
            raise
        except OSError as exc:
            raise DependencyInstallError(f"Failed to execute uv: {exc}") from exc

        if process.returncode != 0:
            output = (stderr or stdout).decode("utf-8", errors="replace").strip()

            if len(output) > OUTPUT_LIMIT:
                output = output[-OUTPUT_LIMIT:]

            raise DependencyInstallError(
                f"uv sync failed with exit code {process.returncode}:\n"
                f"{output or 'No output'}"
            )

    def _build_uv_command(
        self,
        executable: str,
        module_dir: Path,
        runtime_packages: dict[str, str],
    ) -> list[str]:
        command = [
            executable,
            "sync",
            "--locked",
            "--no-dev",
            "--no-install-project",
            "--project",
            str(module_dir),
            "--python",
            self.python or sys.executable,
            "--no-progress",
        ]

        runtime_names = RUNTIME_PACKAGE_ROOTS | runtime_packages.keys()
        for package in sorted(runtime_names):
            command.extend(["--no-install-package", package])

        return [str(item) for item in command]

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
    def _validate_version(version: str) -> None:
        if not _VERSION_PATTERN.fullmatch(version):
            raise DependencyInstallError(f"Invalid module version: {version!r}")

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
