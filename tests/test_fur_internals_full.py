from __future__ import annotations

import asyncio
import hashlib
import io
import json
import stat
import sys
import urllib.error
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self, cast
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.fur.archive import ModuleArchive
from src.fur.dependencies import DependencyManager
from src.fur.downloader import (
    ModuleDownloader,
    _SafeRedirectHandler,
    _validate_public_https_url,
)
from src.fur.exceptions import (
    ArchiveError,
    DependencyInstallError,
    DownloadError,
    RegistryError,
)
from src.fur.models import Package
from src.fur.registry import RegistryClient
from src.loader.loader import ModuleLoader


def _ns(**kwargs: Any) -> Any:
    return cast(Any, SimpleNamespace(**kwargs))


def _make_manifest(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": "demo-mod",
        "name": "Demo",
        "version": "1.0.0",
        "author": "Dev",
        "description": "Demo module",
        "entrypoint": "main.py",
        "min_fear_version": "0.1.0",
        "license": "MIT",
    }
    data.update(overrides)
    return data


def _build_zip(
    path: Path,
    entries: dict[str, bytes | str],
    *,
    dirs: tuple[str, ...] = (),
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for d in dirs:
            zf.writestr(zipfile.ZipInfo(d), b"")
        for name, content in entries.items():
            raw = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(name, raw)
    data = buf.getvalue()
    path.write_bytes(data)
    return data


# -------------------- RegistryClient --------------------


async def test_registry_client_fetch_and_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = RegistryClient("https://example.com/registry.json?foo=1", timeout=5.0)
    with pytest.raises(RegistryError, match="not been fetched"):
        client.list_modules()

    payload = {
        "schema_version": 1,
        "modules": {
            "demo-mod": {
                "latest": "1.0.0",
                "versions": {
                    "1.0.0": {
                        "archive": "modules/demo-mod/1.0.0.zip",
                        "sha256": "a" * 64,
                    }
                },
            }
        },
    }
    seen_urls: list[str] = []

    class _Resp:
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps(payload).encode("utf-8")

    def fake_urlopen(req: Any, timeout: float = 0.0) -> _Resp:
        seen_urls.append(req.full_url)
        assert req.headers["User-agent"] == "FearClient"
        return _Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    reg = await client.fetch()
    assert "_fear_refresh=" in seen_urls[0] and "foo=1" in seen_urls[0]
    assert "demo-mod" in reg.modules
    assert client.get_module("missing") is None
    assert client.get_latest_version("demo-mod") is not None
    assert client.get_latest_version("missing") is None
    assert "1.0.0" in client.get_versions("demo-mod")
    assert client.get_versions("missing") == {}
    assert list(client.list_modules()) == ["demo-mod"]

    def fail_urlopen(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr("urllib.request.urlopen", fail_urlopen)
    with pytest.raises(RegistryError, match="Failed to fetch FUR registry"):
        await client.fetch()


# -------------------- ModuleArchive --------------------


def test_module_archive_extract_and_validation_edges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    arch = ModuleArchive()
    zip_path = tmp_path / "demo.zip"
    raw = _build_zip(
        zip_path,
        {
            "fear-module.json": json.dumps(_make_manifest()),
            "main.py": "print('hi')\n",
            "pyproject.toml": "[project]\nname='demo-mod'\nversion='1.0.0'\n",
            "uv.lock": "version = 1\n",
            "pkg/sub.py": "VALUE = 1\n",
        },
        dirs=("pkg/",),
    )
    pkg = arch.inspect(zip_path)
    assert pkg.sha256 == hashlib.sha256(raw).hexdigest()

    dest = tmp_path / "out" / "demo-mod" / "1.0.0"
    out_dir = arch.extract(zip_path, dest, pkg)
    assert (out_dir / "pkg" / "sub.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    # Destination validation: non-empty & non-directory
    with pytest.raises(ArchiveError, match="must be empty"):
        arch.extract(zip_path, dest, pkg)
    file_dest = tmp_path / "not-dir"
    file_dest.write_text("x", encoding="utf-8")
    with pytest.raises(ArchiveError, match="not a directory"):
        arch.extract(zip_path, file_dest, pkg)

    # Mismatched package metadata rejects extraction
    wrong_pkg = Package(
        id="other-mod", version="1.0.0", archive=pkg.archive, sha256=pkg.sha256
    )
    with pytest.raises(ArchiveError, match="Module ID mismatch"):
        arch.extract(zip_path, tmp_path / "wrong-id", wrong_pkg)

    wrong_ver = Package(
        id="demo-mod", version="2.0.0", archive=pkg.archive, sha256=pkg.sha256
    )
    with pytest.raises(ArchiveError, match="Module version mismatch"):
        arch.extract(zip_path, tmp_path / "wrong-ver", wrong_ver)

    # Missing entrypoint in extracted tree
    no_entry = tmp_path / "no-entry.zip"
    _build_zip(
        no_entry,
        {
            "fear-module.json": json.dumps(_make_manifest(entrypoint="sub/missing.py")),
            "main.py": "pass\n",
            "pyproject.toml": "[project]\nname='demo-mod'\nversion='1.0.0'\n",
            "uv.lock": "version = 1\n",
        },
    )
    p_ne = arch.inspect(no_entry)
    with pytest.raises(ArchiveError, match="entrypoint does not exist"):
        arch.extract(no_entry, tmp_path / "ne-out", p_ne)

    # Reject empty zip, duplicate entries, missing required files, bad paths, duplicate JSON keys
    empty_zip = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty_zip, "w"):
        pass
    with pytest.raises(ArchiveError, match="empty"):
        arch.extract(empty_zip, tmp_path / "e-out", pkg)

    dup_keys_zip = tmp_path / "dup-keys.zip"
    _build_zip(
        dup_keys_zip,
        {
            "fear-module.json": '{"a":1,"a":2}',
            "main.py": "pass\n",
            "pyproject.toml": "[project]\nname='demo-mod'\nversion='1.0.0'\n",
            "uv.lock": "version = 1\n",
        },
    )
    with pytest.raises(ArchiveError, match="Duplicate JSON key"):
        arch.inspect(dup_keys_zip)

    missing_req = tmp_path / "missing-req.zip"
    _build_zip(missing_req, {"fear-module.json": json.dumps(_make_manifest())})
    with pytest.raises(ArchiveError, match="missing required files"):
        arch.extract(missing_req, tmp_path / "mr-out", pkg)

    with pytest.raises(ArchiveError, match="Reserved path component"):
        arch._validate_path("CON.py")
    with pytest.raises(ArchiveError, match="Invalid path component"):
        arch._validate_path("bad .py ")
    with pytest.raises(ArchiveError, match="Invalid directory path"):
        arch._validate_path("dir", is_directory=True)
    with pytest.raises(ArchiveError, match="Invalid file path"):
        arch._validate_path("dir/", is_directory=False)

    # Symlink & directory-with-nonzero-size inside ZipInfo
    symlink_info = zipfile.ZipInfo("link.py")
    symlink_info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ArchiveError, match="Symlinks are not allowed"):
        arch._validate_file_type(symlink_info, False)

    dir_info = zipfile.ZipInfo("dir/")
    dir_info.file_size = 5
    with pytest.raises(ArchiveError, match="non-zero size"):
        arch._validate_file_type(dir_info, True)

    with pytest.raises(ArchiveError, match="File conflicts with a directory"):
        arch._validate_entry_hierarchy({"pkg": False, "pkg/a.py": False})
    with pytest.raises(ArchiveError, match="File is used as a directory"):
        arch._validate_entry_hierarchy({"pkg/a.py": False, "pkg": False})

    # Oversized archive check
    with pytest.raises(ArchiveError, match="does not exist"):
        arch._validate_archive_file(tmp_path / "nope.zip")
    with pytest.raises(ArchiveError, match="not a regular file"):
        arch._validate_archive_file(tmp_path)

    monkeypatch.setattr("src.fur.archive.MAX_ARCHIVE_SIZE", 4)
    with pytest.raises(ArchiveError, match="too large"):
        ModuleArchive._validate_archive_file(zip_path)


# -------------------- ModuleDownloader --------------------


async def test_downloader_validation_download_and_download_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dl = ModuleDownloader("https://example.com/fur/", timeout=5.0, max_archive_size=16)
    bad_pkg = Package(
        id="mod", version="1.0.0", archive="wrong/path.zip", sha256="a" * 64
    )
    with pytest.raises(DownloadError, match="Invalid archive path"):
        await dl.download(bad_pkg, tmp_path / "a.zip")

    content = b"zip-bytes"
    sha = hashlib.sha256(content).hexdigest()
    good_pkg = Package(
        id="mod", version="1.0.0", archive="modules/mod/1.0.0.zip", sha256=sha
    )

    def _make_response(
        data: bytes,
        *,
        length_header: str | None = None,
        final_url: str = "https://93.184.216.34/mod.zip",
    ) -> Any:
        chunks = [data, b""]

        class _R:
            headers = (
                {"Content-Length": length_header} if length_header is not None else {}
            )

            def __enter__(self) -> Self:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self, n: int = -1) -> bytes:
                return chunks.pop(0) if chunks else b""

            def geturl(self) -> str:
                return final_url

        return _R()

    # Successful download + sha256 match
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=0: _make_response(content, length_header=str(len(content))),
    )
    dest = tmp_path / "ok.zip"
    assert await dl.download(good_pkg, dest) == dest
    assert dest.read_bytes() == content

    # Invalid Content-Length, oversized stream, and sha256 mismatch remove partial file
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=0: _make_response(content, length_header="not-int"),
    )
    with pytest.raises(DownloadError, match="Invalid Content-Length"):
        await dl.download(good_pkg, tmp_path / "bad_len.zip")

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=0: _make_response(b"x" * 32),
    )
    overflow_dest = tmp_path / "overflow.zip"
    with pytest.raises(DownloadError, match="exceeds maximum"):
        await dl.download(good_pkg, overflow_dest)
    assert not overflow_dest.exists()

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=0: _make_response(b"wrong"),
    )
    mismatch_dest = tmp_path / "mismatch.zip"
    with pytest.raises(DownloadError, match="SHA256 mismatch"):
        await dl.download(good_pkg, mismatch_dest)
    assert not mismatch_dest.exists()

    # download_url: invalid sha256, URL validation, redirect blocking, and success
    with pytest.raises(DownloadError, match="64 lowercase"):
        await dl.download_url(
            "https://93.184.216.34/a.zip", tmp_path / "u.zip", sha256="bad"
        )

    with pytest.raises(DownloadError, match="public HTTPS"):
        _validate_public_https_url("https://user:pass@93.184.216.34/a.zip")
    with pytest.raises(DownloadError, match="public HTTPS"):
        _validate_public_https_url("https://93.184.216.34/a.zip#frag")

    redir = _SafeRedirectHandler()
    with pytest.raises(DownloadError, match="public HTTPS"):
        redir.redirect_request(
            _ns(full_url="https://93.184.216.34/a"),
            None,
            302,
            "",
            {},
            "http://127.0.0.1/x",
        )
    with pytest.raises(DownloadError, match="non-public IP"):
        redir.redirect_request(
            _ns(full_url="https://93.184.216.34/a"),
            None,
            302,
            "",
            {},
            "https://127.0.0.1/x",
        )

    monkeypatch.setattr(
        "urllib.request.build_opener",
        lambda *handlers: _ns(
            open=lambda req, timeout=0: _make_response(
                content, length_header=str(len(content))
            )
        ),
    )
    url_dest = tmp_path / "from_url.zip"
    assert (
        await dl.download_url("https://93.184.216.34/mod.zip", url_dest, sha256=sha)
        == url_dest
    )
    assert url_dest.read_bytes() == content

    with pytest.raises(DownloadError, match="SHA256 mismatch for downloaded archive"):
        await dl.download_url(
            "https://93.184.216.34/mod.zip",
            tmp_path / "bad_url_hash.zip",
            sha256="b" * 64,
        )


# -------------------- DependencyManager --------------------


async def test_dependency_manager_paths_uv_and_remove(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        DependencyManager(tmp_path / "deps", timeout=0)

    dm = DependencyManager(tmp_path / "deps", uv_executable="missing-uv-xyz")
    assert dm.get_python_path("demo-mod", "1.0.0").parent.name in {"Scripts", "bin"}

    module_dir = tmp_path / "mod"
    module_dir.mkdir()
    with pytest.raises(DependencyInstallError, match="dependency metadata"):
        dm._validate_runtime_requirements(module_dir, {})

    (module_dir / "pyproject.toml").write_text(
        "[project]\nname='x'\ndependencies=[]\n", encoding="utf-8"
    )
    with pytest.raises(DependencyInstallError, match="dependency lockfile"):
        dm._validate_runtime_requirements(module_dir, {})

    (module_dir / "uv.lock").write_text("version = 1\n", encoding="utf-8")

    # Existing env check
    env_dir = dm.get_environment_path("demo-mod", "1.0.0")
    env_dir.mkdir(parents=True)
    with pytest.raises(DependencyInstallError, match="Environment already exists"):
        await dm.install("demo-mod", "1.0.0", module_dir)

    # remove() removes directory and cleans up empty parent
    await dm.remove("demo-mod", "1.0.0")
    assert not env_dir.exists()
    await dm.remove("demo-mod", "1.0.0")  # idempotent when missing

    # _run_uv missing executable error
    with pytest.raises(DependencyInstallError, match="uv executable not found"):
        await dm._run_uv(module_dir, env_dir, {})

    # _run_uv non-zero exit code & timeout
    monkeypatch.setattr("shutil.which", lambda _: "uv")
    monkeypatch.setattr(
        asyncio,
        "create_subprocess_exec",
        AsyncMock(
            return_value=_ns(
                returncode=2,
                communicate=AsyncMock(return_value=(b"", b"sync failed")),
                kill=MagicMock(),
            )
        ),
    )
    with pytest.raises(DependencyInstallError, match="exit code 2"):
        await dm._run_uv(module_dir, env_dir, {})

    # Full install success path with mocked _run_uv populating valid venv layout
    async def fake_run_uv(
        *, module_dir: Path, environment: Path, runtime_packages: dict[str, str]
    ) -> None:
        py = dm.get_python_path("demo-mod", "1.0.0")
        py.parent.mkdir(parents=True, exist_ok=True)
        py.write_text("", encoding="utf-8")
        (environment / "pyvenv.cfg").write_text("", encoding="utf-8")

    monkeypatch.setattr(dm, "_run_uv", fake_run_uv)
    installed_env = await dm.install("demo-mod", "1.0.0", module_dir)
    assert installed_env == env_dir
    assert dm.is_installed("demo-mod", "1.0.0")


# -------------------- ModuleLoader FUR + errors --------------------


def test_module_loader_fur_modules_and_error_recovery(tmp_path: Path) -> None:
    modules_dir = tmp_path / "modules"
    fur_dir = tmp_path / "fur_store"
    mod_dir = fur_dir / "mod-a" / "1.0.0"
    mod_dir.mkdir(parents=True)
    (modules_dir / ".hidden").mkdir(parents=True)
    (modules_dir / ".hidden" / "main.py").write_text(
        "raise RuntimeError('skip')", encoding="utf-8"
    )
    (mod_dir / "main.py").write_text(
        "from fearModule import Module\n"
        "class FurMod(Module):\n"
        "    name = 'FurMod'\n"
        "    def on_load(self): pass\n"
        "    def on_unload(self): pass\n",
        encoding="utf-8",
    )

    storage = SimpleNamespace(
        dependencies_dir=tmp_path / "deps",
        get_module_dir=lambda module_id, version: fur_dir / module_id / version,
        read_manifest=lambda module_id, version: SimpleNamespace(entrypoint="main.py"),
    )
    manager = _ns(
        storage=storage,
        dependencies=SimpleNamespace(
            get_environment_path=lambda m, v: tmp_path / "deps" / m / v
        ),
        installed=lambda: {"mod-a": "1.0.0"},
    )
    # Create fake site-packages so _prepare_dependency_paths succeeds cleanly
    env_path = tmp_path / "deps" / "mod-a" / "1.0.0"
    site_pkg = (
        env_path / "Lib" / "site-packages"
        if sys.platform == "win32"
        else env_path
        / "lib"
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages"
    )
    site_pkg.mkdir(parents=True)

    loader = ModuleLoader(
        modules_dir, dependency_path=tmp_path / "deps", module_manager=manager
    )
    user_c = SimpleNamespace(
        add_handler=MagicMock(), remove_handler=MagicMock(), is_connected=False
    )
    bot_c = SimpleNamespace(
        add_handler=MagicMock(), remove_handler=MagicMock(), is_connected=False
    )
    fear = _ns(_user=user_c, _bot=bot_c, clients=[user_c, bot_c])

    loaded = loader.load(fear)
    assert len(loaded) == 1
    assert "mod-a@1.0.0" in loader.module_load_durations

    # Missing entrypoint triggers RuntimeError and populates last_load_error
    (mod_dir / "main.py").unlink()
    with pytest.raises(RuntimeError, match="Invalid entrypoint|entrypoint is missing"):
        loader.load(fear)
    assert loader.last_load_error is not None
