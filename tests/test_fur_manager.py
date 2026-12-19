from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import cast

import pytest
from fearModule.types import ModuleEntry, ModuleVersion, Package, Registry

from src.fur.archive import ModuleArchive
from src.fur.dependencies import DependencyManager
from src.fur.downloader import ModuleDownloader
from src.fur.exceptions import (
    ModuleAlreadyInstalledError,
    ModuleNotFoundError,
    ModuleNotInstalledError,
    ModuleTransactionError,
)
from src.fur.manager import ModuleManager
from src.fur.registry import RegistryClient

MODULE_ID = "music-searcher"
VERSION_1 = "1.0.0"
VERSION_2 = "1.1.0"
SHA256 = "0" * 64


class FakeDownloader:
    def __init__(self) -> None:
        self.downloaded: list[Package] = []
        self.downloaded_urls: list[tuple[str, str | None]] = []
        self.fail = False

    async def download(self, package: Package, destination: Path) -> Path:
        self.downloaded.append(package)

        if self.fail:
            raise OSError("simulated download failure")

        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"fake archive")
        return destination

    async def download_url(
        self,
        url: str,
        destination: Path,
        sha256: str | None = None,
    ) -> Path:
        self.downloaded_urls.append((url, sha256))

        if self.fail:
            raise OSError("simulated download failure")

        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"fake URL archive")
        return destination


class FakeArchive:
    def __init__(self) -> None:
        self.extracted: list[Package] = []
        self.inspected_package = Package(
            id=MODULE_ID,
            version=VERSION_1,
            archive=f"modules/{MODULE_ID}/{VERSION_1}.zip",
            sha256=SHA256,
        )

    def inspect(self, archive_path: Path) -> Package:
        assert archive_path.is_file()
        return self.inspected_package

    def extract(
        self,
        archive_path: Path,
        destination: Path,
        package: Package,
    ) -> Path:
        self.extracted.append(package)
        destination.mkdir(parents=True)

        manifest = {
            "id": package.id,
            "name": "Music Searcher",
            "version": package.version,
            "author": "tests",
            "description": "Test module",
            "entrypoint": "main.py",
            "min_fear_version": "0.1.0",
            "license": "MIT",
        }
        (destination / "fear-module.json").write_text(
            json.dumps(manifest),
            encoding="utf-8",
        )
        (destination / "main.py").write_text("def setup(): pass\n", encoding="utf-8")
        (destination / "pyproject.toml").write_text(
            "[project]\nname = 'test-module'\nversion = '0.1.0'\n",
            encoding="utf-8",
        )
        (destination / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        return destination


class FakeDependencies:
    def __init__(self, dependencies_dir: Path) -> None:
        self.dependencies_dir = dependencies_dir.resolve()
        self.installed: list[tuple[str, str]] = []
        self.fail_version: str | None = None

    def get_environment_path(self, module_id: str, version: str) -> Path:
        return self.dependencies_dir / module_id / version

    async def install(
        self,
        module_id: str,
        version: str,
        module_dir: Path,
    ) -> Path:
        environment = self.get_environment_path(module_id, version)
        environment.mkdir(parents=True)
        self.installed.append((module_id, version))

        if version == self.fail_version:
            raise RuntimeError("simulated dependency installation failure")

        (environment / "pyvenv.cfg").write_text("home = fake\n", encoding="utf-8")
        return environment


def make_registry(latest: str = VERSION_1) -> Registry:
    versions = {
        VERSION_1: ModuleVersion(
            archive=f"modules/{MODULE_ID}/{VERSION_1}.zip",
            sha256=SHA256,
        ),
        VERSION_2: ModuleVersion(
            archive=f"modules/{MODULE_ID}/{VERSION_2}.zip",
            sha256=SHA256,
        ),
    }
    return Registry(
        schema_version=1,
        modules={
            MODULE_ID: ModuleEntry(
                latest=latest,
                versions=versions,
            )
        },
    )


@pytest.fixture
def manager(tmp_path: Path) -> ModuleManager:
    data_dir = tmp_path / ".data"
    registry = RegistryClient()
    registry.registry = make_registry()

    downloader = FakeDownloader()
    archive = FakeArchive()
    dependencies = FakeDependencies(data_dir / "module-deps")

    instance = ModuleManager(
        modules_dir=tmp_path / "modules",
        data_dir=data_dir,
        registry=registry,
        downloader=cast(ModuleDownloader, downloader),
        archive=cast(ModuleArchive, archive),
        dependencies=cast(DependencyManager, dependencies),
    )
    return instance


def test_registry_package_lookup(manager: ModuleManager) -> None:
    packages = manager.list_packages()

    assert {(item.id, item.version) for item in packages} == {
        (MODULE_ID, VERSION_1),
        (MODULE_ID, VERSION_2),
    }
    assert manager.get_package(MODULE_ID) == Package(
        id=MODULE_ID,
        version=VERSION_1,
        archive=f"modules/{MODULE_ID}/{VERSION_1}.zip",
        sha256=SHA256,
    )
    assert manager.get_package(MODULE_ID, "9.9.9") is None
    assert manager.get_package("missing-module") is None


async def test_install_creates_module_environment_and_state(
    manager: ModuleManager,
) -> None:
    version = await manager.install(MODULE_ID)

    assert version == VERSION_1
    assert manager.installed() == {MODULE_ID: VERSION_1}
    assert manager.is_installed(MODULE_ID)
    assert manager.get_installed_version(MODULE_ID) == VERSION_1

    module_dir = manager.storage.get_module_dir(MODULE_ID, VERSION_1)
    dependency_dir = manager.storage.get_dependency_dir(MODULE_ID, VERSION_1)

    assert (module_dir / "main.py").is_file()
    assert manager.storage.read_manifest(MODULE_ID).version == VERSION_1
    assert (dependency_dir / "pyvenv.cfg").is_file()

    # The temporary download directory must not survive the transaction.
    assert sorted(path.name for path in manager.storage.fur_dir.iterdir()) == [
        "installed.json"
    ]


async def test_install_rejects_duplicate_module(manager: ModuleManager) -> None:
    await manager.install(MODULE_ID)

    with pytest.raises(ModuleAlreadyInstalledError):
        await manager.install(MODULE_ID)

    assert len(cast(FakeDownloader, manager.downloader).downloaded) == 1


async def test_install_rejects_unknown_module(manager: ModuleManager) -> None:
    with pytest.raises(ModuleNotFoundError):
        await manager.install("unknown-module")

    assert manager.installed() == {}
    assert cast(FakeDownloader, manager.downloader).downloaded == []


async def test_failed_download_does_not_change_storage(
    manager: ModuleManager,
) -> None:
    cast(FakeDownloader, manager.downloader).fail = True

    with pytest.raises(OSError, match="simulated download failure"):
        await manager.install(MODULE_ID)

    assert manager.installed() == {}
    assert manager.storage.list_versions(MODULE_ID) == []


async def test_update_keeps_previous_version_and_activates_new_one(
    manager: ModuleManager,
) -> None:
    await manager.install(MODULE_ID)
    manager.registry.registry = make_registry(latest=VERSION_2)

    version = await manager.update(MODULE_ID)

    assert version == VERSION_2
    assert manager.get_installed_version(MODULE_ID) == VERSION_2
    assert manager.storage.list_versions(MODULE_ID) == [VERSION_1, VERSION_2]
    assert manager.storage.get_module_dir(MODULE_ID, VERSION_1).is_dir()
    assert manager.storage.get_dependency_dir(MODULE_ID, VERSION_1).is_dir()
    assert manager.storage.get_module_dir(MODULE_ID, VERSION_2).is_dir()
    assert manager.storage.get_dependency_dir(MODULE_ID, VERSION_2).is_dir()


async def test_update_current_version_is_noop(manager: ModuleManager) -> None:
    await manager.install(MODULE_ID)
    download_count = len(cast(FakeDownloader, manager.downloader).downloaded)

    assert await manager.update(MODULE_ID) == VERSION_1
    assert len(cast(FakeDownloader, manager.downloader).downloaded) == download_count


async def test_update_rejects_uninstalled_module(manager: ModuleManager) -> None:
    with pytest.raises(ModuleNotInstalledError):
        await manager.update(MODULE_ID)


async def test_failed_update_rolls_back_only_new_version(
    manager: ModuleManager,
) -> None:
    await manager.install(MODULE_ID)
    manager.registry.registry = make_registry(latest=VERSION_2)
    cast(FakeDependencies, manager.dependencies).fail_version = VERSION_2

    with pytest.raises(ModuleTransactionError, match="simulated dependency"):
        await manager.update(MODULE_ID)

    assert manager.get_installed_version(MODULE_ID) == VERSION_1
    assert manager.storage.get_module_dir(MODULE_ID, VERSION_1).is_dir()
    assert manager.storage.get_dependency_dir(MODULE_ID, VERSION_1).is_dir()
    assert not manager.storage.get_module_dir(MODULE_ID, VERSION_2).exists()
    assert not manager.storage.get_dependency_dir(MODULE_ID, VERSION_2).exists()


async def test_remove_deletes_module_environments_and_state(
    manager: ModuleManager,
) -> None:
    await manager.install(MODULE_ID)
    manager.registry.registry = make_registry(latest=VERSION_2)
    await manager.update(MODULE_ID)

    await manager.remove(MODULE_ID)

    assert manager.installed() == {}
    assert not manager.is_installed(MODULE_ID)
    assert manager.storage.list_versions(MODULE_ID) == []
    assert not manager.storage.get_dependency_root(MODULE_ID).exists()


async def test_remove_rejects_uninstalled_module(manager: ModuleManager) -> None:
    with pytest.raises(ModuleNotInstalledError):
        await manager.remove(MODULE_ID)


async def test_concurrent_install_is_serialized(manager: ModuleManager) -> None:
    results = await asyncio.gather(
        manager.install(MODULE_ID),
        manager.install(MODULE_ID),
        return_exceptions=True,
    )

    assert results.count(VERSION_1) == 1
    errors = [result for result in results if isinstance(result, Exception)]
    assert len(errors) == 1
    assert isinstance(errors[0], ModuleAlreadyInstalledError)
    assert len(cast(FakeDownloader, manager.downloader).downloaded) == 1


async def test_independent_module_installs_download_concurrently(
    manager: ModuleManager,
) -> None:
    second_id = "video-searcher"
    manager.registry.registry = Registry(
        schema_version=1,
        modules={
            module_id: ModuleEntry(
                latest=VERSION_1,
                versions={
                    VERSION_1: ModuleVersion(
                        archive=f"modules/{module_id}/{VERSION_1}.zip",
                        sha256=SHA256,
                    )
                },
            )
            for module_id in (MODULE_ID, second_id)
        },
    )
    both_started = asyncio.Event()
    release_downloads = asyncio.Event()

    class GatedDownloader(FakeDownloader):
        async def download(self, package: Package, destination: Path) -> Path:
            self.downloaded.append(package)
            if len(self.downloaded) == 2:
                both_started.set()
            await release_downloads.wait()
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"fake archive")
            return destination

    manager.downloader = cast(ModuleDownloader, GatedDownloader())
    installs = [
        asyncio.create_task(manager.install(module_id))
        for module_id in (MODULE_ID, second_id)
    ]
    try:
        await asyncio.wait_for(both_started.wait(), timeout=5)
    finally:
        release_downloads.set()

    assert await asyncio.gather(*installs) == [VERSION_1, VERSION_1]
    assert set(manager.installed()) == {MODULE_ID, second_id}


async def test_install_archive_uses_manifest_identity_and_transaction(
    manager: ModuleManager,
    tmp_path: Path,
) -> None:
    archive_path = tmp_path / "uploaded.zip"
    archive_path.write_bytes(b"uploaded archive")

    package = await manager.install_archive(archive_path)

    assert package.id == MODULE_ID
    assert package.version == VERSION_1
    assert manager.installed() == {MODULE_ID: VERSION_1}
    assert manager.storage.get_module_dir(MODULE_ID, VERSION_1).is_dir()


async def test_install_url_downloads_then_uses_archive_transaction(
    manager: ModuleManager,
) -> None:
    package = await manager.install_url(
        "https://downloads.example.test/module.zip",
        sha256=SHA256,
    )

    downloader = cast(FakeDownloader, manager.downloader)
    assert downloader.downloaded_urls == [
        ("https://downloads.example.test/module.zip", SHA256)
    ]
    assert package.id == MODULE_ID
    assert package.version == VERSION_1
    assert manager.installed() == {MODULE_ID: VERSION_1}


async def test_install_archive_switches_existing_module_version(
    manager: ModuleManager,
    tmp_path: Path,
) -> None:
    await manager.install(MODULE_ID)

    archive = cast(FakeArchive, manager.archive)
    archive.inspected_package = Package(
        id=MODULE_ID,
        version=VERSION_2,
        archive=f"modules/{MODULE_ID}/{VERSION_2}.zip",
        sha256=SHA256,
    )
    archive_path = tmp_path / "uploaded-v2.zip"
    archive_path.write_bytes(b"uploaded archive v2")

    await manager.install_archive(archive_path)

    assert manager.get_installed_version(MODULE_ID) == VERSION_2
    assert manager.storage.get_module_dir(MODULE_ID, VERSION_1).is_dir()
    assert manager.storage.get_module_dir(MODULE_ID, VERSION_2).is_dir()
