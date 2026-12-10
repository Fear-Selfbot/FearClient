import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from src.fur.archive import ModuleArchive
from src.fur.exceptions import ArchiveError

MODULE_ID = "music-searcher"
VERSION = "1.2.3"


def _write_module_archive(path: Path) -> None:
    manifest = {
        "id": MODULE_ID,
        "name": "Music Searcher",
        "version": VERSION,
        "author": "tests",
        "description": "Archive inspection fixture",
        "entrypoint": "main.py",
        "min_fear_version": "0.1.0",
        "license": "MIT",
    }

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("fear-module.json", json.dumps(manifest))
        archive.writestr("pyproject.toml", "[project]\nname = 'music-searcher'\n")
        archive.writestr("uv.lock", "version = 1\n")
        archive.writestr("main.py", "class MusicSearcher:\n    pass\n")


def test_inspect_returns_manifest_identity_and_archive_hash(tmp_path: Path) -> None:
    archive_path = tmp_path / "module.zip"
    _write_module_archive(archive_path)

    package = ModuleArchive().inspect(archive_path)

    assert package.id == MODULE_ID
    assert package.version == VERSION
    assert package.archive == f"modules/{MODULE_ID}/{VERSION}.zip"
    assert package.sha256 == hashlib.sha256(archive_path.read_bytes()).hexdigest()


def test_inspect_rejects_unsafe_archive_paths(tmp_path: Path) -> None:
    archive_path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../outside.py", "malicious")
        archive.writestr("fear-module.json", "{}")
        archive.writestr("pyproject.toml", "")
        archive.writestr("uv.lock", "")

    with pytest.raises(ArchiveError, match="Unsafe archive path"):
        ModuleArchive().inspect(archive_path)


def test_inspect_rejects_invalid_manifest(tmp_path: Path) -> None:
    archive_path = tmp_path / "invalid-manifest.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("fear-module.json", '{"id": "invalid"}')
        archive.writestr("pyproject.toml", "")
        archive.writestr("uv.lock", "")

    with pytest.raises(ArchiveError, match="Invalid module archive"):
        ModuleArchive().inspect(archive_path)
