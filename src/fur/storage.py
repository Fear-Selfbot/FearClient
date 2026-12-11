from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

from fearModule.fur.storage import ModuleStorage as ModuleStorageInterface

from .archive import ModuleManifest
from .exceptions import ModuleTransactionError

log = logging.getLogger(__name__)

_MODULE_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_VERSION_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")

STATE_SCHEMA_VERSION = 1


class ModuleStorage(ModuleStorageInterface):
    """Manage installed module files, environments and installation state."""

    def __init__(
        self,
        modules_dir: Path,
        data_dir: Path,
    ) -> None:
        modules_dir = Path(modules_dir)
        data_dir = Path(data_dir)

        if modules_dir.is_symlink():
            raise ModuleTransactionError("Modules directory cannot be a symlink")

        if data_dir.is_symlink():
            raise ModuleTransactionError("Data directory cannot be a symlink")

        self.modules_dir = modules_dir.resolve()
        self.data_dir = data_dir.resolve()

        self.dependencies_dir = self.data_dir / "module-deps"
        self.fur_dir = self.data_dir / "fur"
        self.state_path = self.fur_dir / "installed.json"

        self._lock = threading.RLock()

        self.modules_dir.mkdir(parents=True, exist_ok=True)
        self.dependencies_dir.mkdir(parents=True, exist_ok=True)
        self.fur_dir.mkdir(parents=True, exist_ok=True)

        self._ensure_regular_directory(self.modules_dir)
        self._ensure_regular_directory(self.dependencies_dir)
        self._ensure_regular_directory(self.fur_dir)

    # ------------------------------------------------------------------
    # Paths
    # ------------------------------------------------------------------

    def get_module_dir(
        self,
        module_id: str,
        version: str,
    ) -> Path:
        """Return the directory containing a specific module version."""
        self._validate_module_id(module_id)
        self._validate_version(version)

        module_root = self.modules_dir / module_id

        if module_root.is_symlink():
            raise ModuleTransactionError(
                f"Module directory cannot be a symlink: {module_root}"
            )

        return module_root / version

    def get_dependency_dir(
        self,
        module_id: str,
        version: str,
    ) -> Path:
        """Return the virtual environment directory for a module version."""
        self._validate_module_id(module_id)
        self._validate_version(version)

        module_root = self.dependencies_dir / module_id

        if module_root.is_symlink():
            raise ModuleTransactionError(
                f"Dependency directory cannot be a symlink: {module_root}"
            )

        return module_root / version

    def get_dependency_root(self, module_id: str) -> Path:
        """Return the directory containing all environments for a module."""
        self._validate_module_id(module_id)

        return self.dependencies_dir / module_id

    # ------------------------------------------------------------------
    # Installed state
    # ------------------------------------------------------------------

    def installed(self) -> dict[str, str]:
        """Return installed modules and their active versions."""
        with self._lock:
            state = self._read_state()

            return {
                module_id: entry["version"]
                for module_id, entry in state["modules"].items()
            }

    def get_installed_version(self, module_id: str) -> str | None:
        """Return the active version of a module, if installed."""
        self._validate_module_id(module_id)

        with self._lock:
            state = self._read_state()
            entry = state["modules"].get(module_id)

            if entry is None:
                return None

            return entry["version"]

    def is_installed(self, module_id: str) -> bool:
        """Check whether a module has an active installation."""
        return self.get_installed_version(module_id) is not None

    def activate(self, module_id: str, version: str) -> None:
        """Make an already extracted module version active."""
        module_dir = self.get_module_dir(module_id, version)

        self._ensure_existing_directory(module_dir)

        with self._lock:
            state = self._read_state()
            state["modules"][module_id] = {"version": version}
            self._write_state(state)

        log.info("Activated module %s@%s", module_id, version)

    def deactivate(self, module_id: str) -> None:
        """Remove a module from the active installation state."""
        self._validate_module_id(module_id)

        with self._lock:
            state = self._read_state()

            if module_id not in state["modules"]:
                return

            del state["modules"][module_id]
            self._write_state(state)

        log.info("Deactivated module %s", module_id)

    # ------------------------------------------------------------------
    # Module metadata
    # ------------------------------------------------------------------

    def read_manifest(
        self,
        module_id: str,
        version: str | None = None,
    ) -> ModuleManifest:
        """Read and validate a module manifest."""
        with self._lock:
            selected_version = version or self.get_installed_version(module_id)

            if selected_version is None:
                raise ModuleTransactionError(f"Module is not installed: {module_id}")

            module_dir = self.get_module_dir(module_id, selected_version)
            self._ensure_existing_directory(module_dir)

            manifest_path = module_dir / "fear-module.json"

            if manifest_path.is_symlink() or not manifest_path.is_file():
                raise ModuleTransactionError(
                    f"Module manifest is missing or invalid: {manifest_path}"
                )

            try:
                data = json.loads(
                    manifest_path.read_text(encoding="utf-8"),
                    object_pairs_hook=self._reject_duplicate_keys,
                )
                manifest = ModuleManifest.model_validate(data)

            except (
                OSError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                ValueError,
            ) as exc:
                raise ModuleTransactionError(
                    f"Cannot read manifest for {module_id}@{selected_version}: {exc}"
                ) from exc

            if manifest.id != module_id or manifest.version != selected_version:
                raise ModuleTransactionError(
                    f"Manifest identity mismatch for {module_id}@{selected_version}"
                )

            return manifest

    # ------------------------------------------------------------------
    # Version management
    # ------------------------------------------------------------------

    def list_versions(self, module_id: str) -> list[str]:
        """Return all locally stored versions of a module."""
        self._validate_module_id(module_id)

        with self._lock:
            module_root = self.modules_dir / module_id

            if module_root.is_symlink():
                raise ModuleTransactionError(
                    f"Module directory cannot be a symlink: {module_root}"
                )

            if not module_root.exists():
                return []

            self._ensure_existing_directory(module_root)

            versions = [
                path.name
                for path in module_root.iterdir()
                if path.is_dir()
                and not path.is_symlink()
                and _VERSION_PATTERN.fullmatch(path.name)
            ]

            return sorted(
                versions,
                key=lambda value: tuple(int(part) for part in value.split(".")),
            )

    def remove_module_version(
        self,
        module_id: str,
        version: str,
    ) -> None:
        """Remove an inactive module version and its environment."""
        module_dir = self.get_module_dir(module_id, version)
        dependency_dir = self.get_dependency_dir(module_id, version)

        with self._lock:
            active_version = self.get_installed_version(module_id)

            if active_version == version:
                raise ModuleTransactionError(
                    f"Cannot remove active version: {module_id}@{version}"
                )

            self._remove_directory(module_dir)
            self._remove_directory(dependency_dir)

            self._remove_empty_parent(module_dir.parent)
            self._remove_empty_parent(dependency_dir.parent)

        log.info("Removed module version %s@%s", module_id, version)

    def remove_module(self, module_id: str) -> None:
        """Remove all versions and deactivate a module."""
        self._validate_module_id(module_id)

        with self._lock:
            state = self._read_state()
            state["modules"].pop(module_id, None)
            self._write_state(state)

            self._remove_directory(self.modules_dir / module_id)
            self._remove_directory(self.dependencies_dir / module_id)

        log.info("Removed module %s", module_id)

    # ------------------------------------------------------------------
    # State persistence
    # ------------------------------------------------------------------

    def _read_state(self) -> dict[str, Any]:
        if self.state_path.is_symlink():
            raise ModuleTransactionError(
                f"Invalid installation state file: {self.state_path}"
            )

        if not self.state_path.exists():
            return self._empty_state()

        if not self.state_path.is_file():
            raise ModuleTransactionError(
                f"Invalid installation state file: {self.state_path}"
            )

        try:
            state = json.loads(
                self.state_path.read_text(encoding="utf-8"),
                object_pairs_hook=self._reject_duplicate_keys,
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise ModuleTransactionError(
                f"Cannot read installation state: {exc}"
            ) from exc

        if not isinstance(state, dict):
            raise ModuleTransactionError("Installation state must be an object")

        if set(state) != {"schema_version", "modules"}:
            raise ModuleTransactionError("Invalid installation state structure")

        if state["schema_version"] != STATE_SCHEMA_VERSION:
            raise ModuleTransactionError(
                f"Unsupported installation state schema: {state['schema_version']}"
            )

        modules = state["modules"]

        if not isinstance(modules, dict):
            raise ModuleTransactionError("Installed modules must be an object")

        for module_id, entry in modules.items():
            try:
                self._validate_module_id(module_id)
            except ValueError as exc:
                raise ModuleTransactionError(str(exc)) from exc

            if (
                not isinstance(entry, dict)
                or set(entry) != {"version"}
                or not isinstance(entry["version"], str)
                or not _VERSION_PATTERN.fullmatch(entry["version"])
            ):
                raise ModuleTransactionError(f"Invalid installation entry: {module_id}")

        return state

    def _write_state(self, state: dict[str, Any]) -> None:
        """Atomically replace the installation state file."""
        self.fur_dir.mkdir(parents=True, exist_ok=True)

        temporary_path: Path | None = None

        try:
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=".installed.",
                suffix=".tmp",
                dir=self.fur_dir,
            )
            temporary_path = Path(temporary_name)

            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                json.dump(
                    state,
                    file,
                    indent=2,
                    ensure_ascii=False,
                )
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())

            os.replace(temporary_path, self.state_path)

        except OSError as exc:
            raise ModuleTransactionError(
                f"Cannot save installation state: {exc}"
            ) from exc

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _empty_state() -> dict[str, Any]:
        return {
            "schema_version": STATE_SCHEMA_VERSION,
            "modules": {},
        }

    # ------------------------------------------------------------------
    # Filesystem safety
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_module_id(module_id: str) -> None:
        if not _MODULE_ID_PATTERN.fullmatch(module_id):
            raise ValueError(f"Invalid module ID: {module_id}")

    @staticmethod
    def _validate_version(version: str) -> None:
        if not _VERSION_PATTERN.fullmatch(version):
            raise ValueError(f"Invalid module version: {version}")

    @staticmethod
    def _ensure_regular_directory(path: Path) -> None:
        if path.is_symlink():
            raise ModuleTransactionError(f"Directory cannot be a symlink: {path}")

        if not path.is_dir():
            raise ModuleTransactionError(f"Expected a directory: {path}")

    @classmethod
    def _ensure_existing_directory(cls, path: Path) -> None:
        if not path.exists():
            raise ModuleTransactionError(f"Directory does not exist: {path}")

        cls._ensure_regular_directory(path)

    @classmethod
    def _remove_directory(cls, path: Path) -> None:
        if not path.exists() and not path.is_symlink():
            return

        if path.is_symlink():
            raise ModuleTransactionError(f"Refusing to remove a symlink: {path}")

        if not path.is_dir():
            raise ModuleTransactionError(f"Expected a directory: {path}")

        try:
            shutil.rmtree(path)
        except OSError as exc:
            raise ModuleTransactionError(
                f"Cannot remove directory {path}: {exc}"
            ) from exc

    @staticmethod
    def _remove_empty_parent(path: Path) -> None:
        try:
            path.rmdir()
        except OSError:
            pass

    @staticmethod
    def _reject_duplicate_keys(
        pairs: list[tuple[str, Any]],
    ) -> dict[str, Any]:
        result: dict[str, Any] = {}

        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")

            result[key] = value

        return result
