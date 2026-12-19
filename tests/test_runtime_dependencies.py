from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from src.fur.dependencies import DependencyManager
from src.fur.exceptions import DependencyInstallError
from src.loader.loader import ModuleLoader


def make_module(tmp_path: Path, dependencies: list[str]) -> Path:
    module_dir = tmp_path / "module"
    module_dir.mkdir()
    (module_dir / "pyproject.toml").write_text(
        "[project]\nname = 'test-module'\nversion = '1.0.0'\n"
        + "dependencies = "
        + repr(dependencies)
        + "\n",
        encoding="utf-8",
    )
    (module_dir / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    return module_dir


def test_runtime_requirements_accept_compatible_versions(tmp_path: Path) -> None:
    module_dir = make_module(
        tmp_path,
        ["fearmodule>=0.4.0", "kurigram[fast]>=2.2.28"],
    )

    DependencyManager._validate_runtime_requirements(
        module_dir,
        {"fearmodule": "0.4.4", "kurigram": "2.2.28"},
    )


def test_runtime_requirements_reject_incompatible_versions(
    tmp_path: Path,
) -> None:
    module_dir = make_module(tmp_path, ["fearmodule>=0.5.0"])

    with pytest.raises(DependencyInstallError, match="FearClient provides"):
        DependencyManager._validate_runtime_requirements(
            module_dir,
            {"fearmodule": "0.4.4"},
        )


def test_runtime_requirements_reject_missing_runtime_package(
    tmp_path: Path,
) -> None:
    module_dir = make_module(tmp_path, ["sqlalchemy>=2.1.10"])

    with pytest.raises(DependencyInstallError, match="not installed"):
        DependencyManager._validate_runtime_requirements(module_dir, {})


def test_loader_keeps_runtime_site_packages_ahead_of_module_environments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dependency_root = tmp_path / "module-deps"
    environment = dependency_root / "example" / "1.0.0"
    if sys.platform == "win32":
        module_site_packages = environment / "Lib" / "site-packages"
    else:
        module_site_packages = (
            environment
            / "lib"
            / f"python{sys.version_info.major}.{sys.version_info.minor}"
            / "site-packages"
        )
    module_site_packages.mkdir(parents=True)

    runtime_site_packages = tmp_path / "runtime-site-packages"
    runtime_site_packages.mkdir()

    storage = SimpleNamespace(dependencies_dir=dependency_root)
    dependencies = SimpleNamespace(
        get_environment_path=lambda module_id, version: environment
    )
    manager = SimpleNamespace(
        storage=storage,
        dependencies=dependencies,
        installed=lambda: {"example": "1.0.0"},
    )

    monkeypatch.setattr(
        sys,
        "path",
        [str(runtime_site_packages), str(module_site_packages)],
    )

    loader = ModuleLoader(
        modules_path=tmp_path / "modules",
        module_manager=cast(Any, manager),
    )
    loader._prepare_dependency_paths()

    assert sys.path.index(str(runtime_site_packages)) < sys.path.index(
        str(module_site_packages.resolve())
    )


def test_uv_install_plan_skips_runtime_provided_distributions(
    tmp_path: Path,
) -> None:
    manager = DependencyManager(tmp_path / "module-deps")
    command = manager._build_uv_command(
        executable="uv",
        module_dir=tmp_path,
        runtime_packages={
            "fearmodule": "0.4.4",
            "kurigram": "2.2.28",
            "pydantic": "2.14.4",
        },
    )

    skipped = {
        command[index + 1]
        for index, value in enumerate(command[:-1])
        if value == "--no-install-package"
    }

    assert skipped == {
        "aiosqlite",
        "fearmodule",
        "kurigram",
        "packaging",
        "pydantic",
        "sqlalchemy",
    }


def test_runtime_requirements_reject_different_locked_sdk_version(
    tmp_path: Path,
) -> None:
    module_dir = make_module(tmp_path, ["fearmodule"])
    (module_dir / "uv.lock").write_text(
        'version = 1\n\n[[package]]\nname = "fearmodule"\nversion = "0.5.0"\n',
        encoding="utf-8",
    )

    with pytest.raises(DependencyInstallError, match="lockfile resolves"):
        DependencyManager._validate_runtime_requirements(
            module_dir,
            {"fearmodule": "0.4.4"},
        )


def test_runtime_requirements_reject_different_locked_kurigram_version(
    tmp_path: Path,
) -> None:
    module_dir = make_module(tmp_path, ["kurigram>=2.2.28"])
    (module_dir / "uv.lock").write_text(
        'version = 1\n\n[[package]]\nname = "kurigram"\nversion = "2.2.29"\n',
        encoding="utf-8",
    )

    with pytest.raises(DependencyInstallError, match="must be locked"):
        DependencyManager._validate_runtime_requirements(
            module_dir,
            {"kurigram": "2.2.28"},
        )


def test_runtime_requirements_reject_locked_missing_sqlalchemy(
    tmp_path: Path,
) -> None:
    module_dir = make_module(tmp_path, ["other-package>=1.0"])
    (module_dir / "uv.lock").write_text(
        'version = 1\n\n[[package]]\nname = "sqlalchemy"\nversion = "2.1.10"\n',
        encoding="utf-8",
    )

    with pytest.raises(DependencyInstallError, match="not installed in FearClient"):
        DependencyManager._validate_runtime_requirements(module_dir, {})


def test_runtime_requirements_reject_transitive_lock_version_mismatch(
    tmp_path: Path,
) -> None:
    module_dir = make_module(tmp_path, ["fearmodule"])
    (module_dir / "uv.lock").write_text(
        "version = 1\n"
        '\n[[package]]\nname = "fearmodule"\nversion = "0.4.4"\n'
        '\n[[package]]\nname = "pydantic"\nversion = "2.15.0"\n',
        encoding="utf-8",
    )

    with pytest.raises(DependencyInstallError, match="pydantic==2.15.0"):
        DependencyManager._validate_runtime_requirements(
            module_dir,
            {"fearmodule": "0.4.4", "pydantic": "2.14.4"},
        )


def test_module_source_root_cannot_shadow_runtime_package(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime"
    module_root = tmp_path / "module"
    runtime_root.mkdir()
    module_root.mkdir()
    (runtime_root / "runtime_probe.py").write_text("SOURCE = 'runtime'\n")
    (module_root / "runtime_probe.py").write_text("SOURCE = 'module'\n")
    entrypoint = module_root / "main.py"
    entrypoint.write_text(
        "import runtime_probe\nselected_source = runtime_probe.SOURCE\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(sys, "path", [str(runtime_root)])

    imported = ModuleLoader._import_fur_module(
        "fear_fur_import_precedence_test",
        entrypoint,
        module_root,
    )

    assert imported.selected_source == "runtime"
    assert str(module_root) not in sys.path
