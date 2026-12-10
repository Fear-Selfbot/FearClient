from __future__ import annotations

import hashlib
import json
import logging
import shutil
import stat
import tempfile
import unicodedata
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from typing import Any

from fearModule.fur.archive import ModuleArchive as ModuleArchiveInterface
from fearModule.types import ModuleManifest
from pydantic import ValidationError

from .exceptions import ArchiveError
from .models import Package

log = logging.getLogger(__name__)

MAX_ARCHIVE_SIZE = 100 * 1024 * 1024
MAX_FILES = 500
MAX_TOTAL_SIZE = 100 * 1024 * 1024
MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_MANIFEST_SIZE = 1024 * 1024
MAX_COMPRESSION_RATIO = 200

CHUNK_SIZE = 1024 * 1024

REQUIRED_FILES = {
    "fear-module.json",
    "pyproject.toml",
    "uv.lock",
}

ALLOWED_COMPRESSION = {
    zipfile.ZIP_STORED,
    zipfile.ZIP_DEFLATED,
}

MODULE_ID_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SEMVER_PATTERN = r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$"

WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


class ModuleArchive(ModuleArchiveInterface):
    """Validate and safely extract FUR module archives."""

    def inspect(self, archive_path: Path) -> Package:
        """Validate archive structure and read its identity from the manifest."""
        archive_path = self._validate_archive_file(archive_path)

        try:
            with zipfile.ZipFile(archive_path) as archive:
                entries = self._validate_archive(archive)
                manifest_info = next(
                    info
                    for info, path in entries
                    if path.as_posix() == "fear-module.json"
                )
                with archive.open(manifest_info) as manifest_file:
                    manifest_content = manifest_file.read(MAX_MANIFEST_SIZE + 1)

                if (
                    len(manifest_content) > MAX_MANIFEST_SIZE
                    or len(manifest_content) != manifest_info.file_size
                ):
                    raise ArchiveError(
                        "Module manifest size does not match its ZIP metadata"
                    )

                manifest_data = json.loads(
                    manifest_content,
                    object_pairs_hook=self._reject_duplicate_keys,
                )
                manifest = ModuleManifest.model_validate(manifest_data)

        except ArchiveError:
            raise
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValidationError,
            ValueError,
            zipfile.BadZipFile,
            zipfile.LargeZipFile,
            RuntimeError,
            EOFError,
            zlib.error,
        ) as exc:
            raise ArchiveError(f"Invalid module archive: {exc}") from exc

        digest = hashlib.sha256()
        total_size = 0
        try:
            with archive_path.open("rb") as file:
                while chunk := file.read(CHUNK_SIZE):
                    total_size += len(chunk)
                    if total_size > MAX_ARCHIVE_SIZE:
                        raise ArchiveError("Archive file is too large")
                    digest.update(chunk)
        except OSError as exc:
            raise ArchiveError(f"Cannot read module archive: {exc}") from exc

        return Package(
            id=manifest.id,
            version=manifest.version,
            archive=f"modules/{manifest.id}/{manifest.version}.zip",
            sha256=digest.hexdigest(),
        )

    def extract(
        self,
        archive_path: Path,
        destination: Path,
        package: Package,
    ) -> Path:
        archive_path = self._validate_archive_file(archive_path)
        destination = Path(destination).absolute()

        if destination.is_symlink():
            raise ArchiveError("Extraction destination cannot be a symlink")

        if destination.exists():
            if not destination.is_dir():
                raise ArchiveError("Extraction destination is not a directory")

            if any(destination.iterdir()):
                raise ArchiveError("Extraction destination must be empty")

        parent = destination.parent

        try:
            parent.mkdir(parents=True, exist_ok=True)

            staging = Path(
                tempfile.mkdtemp(
                    prefix=f".{destination.name}.",
                    dir=parent,
                )
            )
        except OSError as exc:
            raise ArchiveError(f"Cannot create extraction directory: {exc}") from exc

        try:
            with zipfile.ZipFile(archive_path) as archive:
                entries = self._validate_archive(archive)
                self._extract_entries(archive, entries, staging)

            self._validate_extracted_module(staging, package)

            if destination.exists():
                destination.rmdir()

            staging.rename(destination)

        except ArchiveError:
            raise
        except (
            OSError,
            zipfile.BadZipFile,
            zipfile.LargeZipFile,
            RuntimeError,
            ValueError,
            EOFError,
            zlib.error,
        ) as exc:
            raise ArchiveError(
                f"Failed to extract {package.id}@{package.version}: {exc}"
            ) from exc
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)

        log.debug(
            "Extracted module %s@%s into %s",
            package.id,
            package.version,
            destination,
        )

        return destination

    @staticmethod
    def _validate_archive_file(archive_path: Path) -> Path:
        archive_path = Path(archive_path)

        if archive_path.is_symlink():
            raise ArchiveError("Archive cannot be a symlink")

        try:
            archive_path = archive_path.resolve(strict=True)
        except OSError as exc:
            raise ArchiveError(f"Archive does not exist: {archive_path}") from exc

        if not archive_path.is_file():
            raise ArchiveError("Archive is not a regular file")

        if archive_path.stat().st_size > MAX_ARCHIVE_SIZE:
            raise ArchiveError("Archive file is too large")

        return archive_path

    def _validate_archive(
        self,
        archive: zipfile.ZipFile,
    ) -> list[tuple[zipfile.ZipInfo, PurePosixPath]]:
        infos = archive.infolist()

        if not infos:
            raise ArchiveError("Archive is empty")

        if len(infos) > MAX_FILES:
            raise ArchiveError(f"Archive contains too many entries: {len(infos)}")

        entries: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
        seen: dict[str, bool] = {}
        root_files: set[str] = set()
        total_size = 0

        for info in infos:
            is_directory = info.is_dir()
            path = self._validate_path(info.filename, is_directory)
            normalized = self._normalize_key(path)

            if normalized in seen:
                raise ArchiveError(f"Duplicate archive entry: {info.filename}")

            seen[normalized] = is_directory

            self._validate_file_type(info, is_directory)

            if info.flag_bits & 0x1:
                raise ArchiveError(
                    f"Encrypted entries are not supported: {info.filename}"
                )

            if info.compress_type not in ALLOWED_COMPRESSION:
                raise ArchiveError(f"Unsupported compression method: {info.filename}")

            if info.file_size < 0 or info.compress_size < 0:
                raise ArchiveError(f"Invalid file size: {info.filename}")

            if is_directory:
                entries.append((info, path))
                continue

            if info.file_size > MAX_FILE_SIZE:
                raise ArchiveError(f"File is too large: {info.filename}")

            total_size += info.file_size

            if total_size > MAX_TOTAL_SIZE:
                raise ArchiveError("Archive uncompressed size is too large")

            if info.file_size:
                ratio = info.file_size / max(info.compress_size, 1)

                if ratio > MAX_COMPRESSION_RATIO:
                    raise ArchiveError(f"Suspicious compression ratio: {info.filename}")

            if len(path.parts) == 1:
                root_files.add(path.name)

            entries.append((info, path))

        self._validate_entry_hierarchy(seen)

        missing = REQUIRED_FILES - root_files

        if missing:
            raise ArchiveError(
                "Archive is missing required files: " + ", ".join(sorted(missing))
            )

        manifest_info = next(
            (info for info, path in entries if path.as_posix() == "fear-module.json"),
            None,
        )

        if manifest_info is None:
            raise ArchiveError("Module manifest not found")

        if manifest_info.file_size > MAX_MANIFEST_SIZE:
            raise ArchiveError("Module manifest is too large")

        return entries

    @staticmethod
    def _validate_path(
        filename: str,
        is_directory: bool = False,
    ) -> PurePosixPath:
        if not filename or "\x00" in filename:
            raise ArchiveError("Archive contains an invalid path")

        if "\\" in filename or filename.startswith("/"):
            raise ArchiveError(f"Invalid archive path: {filename}")

        raw_parts = filename.split("/")

        if is_directory:
            if raw_parts[-1] != "":
                raise ArchiveError(f"Invalid directory path: {filename}")
            raw_parts.pop()
        elif raw_parts[-1] == "":
            raise ArchiveError(f"Invalid file path: {filename}")

        if not raw_parts or any(part in {"", ".", ".."} for part in raw_parts):
            raise ArchiveError(f"Unsafe archive path: {filename}")

        normalized_parts: list[str] = []

        for part in raw_parts:
            if ":" in part or part.endswith((" ", ".")):
                raise ArchiveError(f"Invalid path component: {filename}")

            normalized = unicodedata.normalize("NFC", part)

            if not normalized:
                raise ArchiveError(f"Invalid path component: {filename}")

            stem = normalized.split(".", maxsplit=1)[0].upper()

            if stem in WINDOWS_RESERVED_NAMES:
                raise ArchiveError(f"Reserved path component: {filename}")

            normalized_parts.append(normalized)

        return PurePosixPath(*normalized_parts)

    @staticmethod
    def _normalize_key(path: PurePosixPath) -> str:
        return "/".join(part.casefold() for part in path.parts)

    @staticmethod
    def _validate_file_type(
        info: zipfile.ZipInfo,
        is_directory: bool,
    ) -> None:
        mode = info.external_attr >> 16
        file_type = stat.S_IFMT(mode)

        if file_type == stat.S_IFLNK:
            raise ArchiveError(f"Symlinks are not allowed: {info.filename}")

        if file_type:
            expected = stat.S_IFDIR if is_directory else stat.S_IFREG

            if file_type != expected:
                raise ArchiveError(f"Special files are not allowed: {info.filename}")

        if is_directory and info.file_size != 0:
            raise ArchiveError(f"Directory entry has a non-zero size: {info.filename}")

    @staticmethod
    def _validate_entry_hierarchy(
        entries: dict[str, bool],
    ) -> None:
        for path, is_directory in entries.items():
            parts = path.split("/")

            for index in range(1, len(parts)):
                parent = "/".join(parts[:index])

                if parent in entries and not entries[parent]:
                    raise ArchiveError(f"File is used as a directory: {parent}")

            if not is_directory:
                prefix = f"{path}/"

                if any(other.startswith(prefix) for other in entries):
                    raise ArchiveError(f"File conflicts with a directory: {path}")

    def _extract_entries(
        self,
        archive: zipfile.ZipFile,
        entries: list[tuple[zipfile.ZipInfo, PurePosixPath]],
        destination: Path,
    ) -> None:
        destination = destination.resolve()

        for info, relative_path in entries:
            target = destination.joinpath(*relative_path.parts)

            try:
                target.resolve().relative_to(destination)
            except ValueError as exc:
                raise ArchiveError(
                    f"Path escapes extraction directory: {info.filename}"
                ) from exc

            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            target.parent.mkdir(parents=True, exist_ok=True)

            written = 0

            with archive.open(info) as source, target.open("xb") as output:
                while chunk := source.read(CHUNK_SIZE):
                    written += len(chunk)

                    if written > info.file_size:
                        raise ArchiveError(
                            f"Extracted file exceeds declared size: {info.filename}"
                        )

                    if written > MAX_FILE_SIZE:
                        raise ArchiveError(
                            f"Extracted file exceeds size limit: {info.filename}"
                        )

                    output.write(chunk)

            if written != info.file_size:
                raise ArchiveError(f"Extracted file size mismatch: {info.filename}")

    def _validate_extracted_module(
        self,
        destination: Path,
        package: Package,
    ) -> None:
        manifest_path = destination / "fear-module.json"

        if manifest_path.is_symlink() or not manifest_path.is_file():
            raise ArchiveError("Module manifest is not a regular file")

        try:
            manifest_data = json.loads(
                manifest_path.read_text(encoding="utf-8"),
                object_pairs_hook=self._reject_duplicate_keys,
            )
            manifest = ModuleManifest.model_validate(manifest_data)

        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValidationError,
            ValueError,
        ) as exc:
            raise ArchiveError(f"Invalid module manifest: {exc}") from exc

        if manifest.id != package.id:
            raise ArchiveError(
                f"Module ID mismatch: expected {package.id}, got {manifest.id}"
            )

        if manifest.version != package.version:
            raise ArchiveError(
                f"Module version mismatch: expected {package.version}, "
                f"got {manifest.version}"
            )

        entrypoint_path = self._validate_path(manifest.entrypoint)
        entrypoint_file = destination.joinpath(*entrypoint_path.parts)

        self._validate_existing_path(
            destination,
            entrypoint_file,
        )

        if not entrypoint_file.is_file():
            raise ArchiveError(
                f"Module entrypoint does not exist: {manifest.entrypoint}"
            )

        for filename in REQUIRED_FILES:
            file_path = destination / filename

            if file_path.is_symlink() or not file_path.is_file():
                raise ArchiveError(f"Required file is not a regular file: {filename}")

    @staticmethod
    def _validate_existing_path(
        root: Path,
        target: Path,
    ) -> None:
        root = root.resolve()

        try:
            relative = target.relative_to(root)
        except ValueError as exc:
            raise ArchiveError("Entrypoint escapes module directory") from exc

        current = root

        for part in relative.parts:
            current = current / part

            if current.is_symlink():
                raise ArchiveError(f"Symlinks are not allowed: {current}")

        try:
            target.resolve().relative_to(root)
        except ValueError as exc:
            raise ArchiveError("Entrypoint escapes module directory") from exc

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
