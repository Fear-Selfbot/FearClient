from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

from modules.system.monitoring import (
    _cpu_percent,
    _directory_size,
    _format_bytes,
    _read_meminfo,
)


def test_read_meminfo_converts_kib_to_bytes(tmp_path: Path) -> None:
    path = tmp_path / "meminfo"
    path.write_text(
        "MemTotal:       1024 kB\nMemAvailable:    256 kB\nSwapTotal:      2048 kB\n",
        encoding="ascii",
    )

    assert _read_meminfo(path) == {
        "MemTotal": 1024 * 1024,
        "MemAvailable": 256 * 1024,
        "SwapTotal": 2048 * 1024,
    }


def test_cpu_percent_uses_total_and_idle_deltas() -> None:
    assert _cpu_percent((100, 40), (200, 90)) == 50
    assert _cpu_percent((100, 40), (100, 40)) is None


def test_directory_size_ignores_symlinks(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "modules"
    root.mkdir()

    class Entry:
        def __init__(
            self,
            path: Path,
            *,
            symlink: bool = False,
            size: int = 0,
        ) -> None:
            self.path = str(path)
            self.symlink = symlink
            self.size = size

        def is_symlink(self) -> bool:
            return self.symlink

        def is_dir(self, *, follow_symlinks: bool = True) -> bool:
            return False

        def is_file(self, *, follow_symlinks: bool = True) -> bool:
            return not self.symlink

        def stat(self, *, follow_symlinks: bool = True) -> SimpleNamespace:
            return SimpleNamespace(st_size=self.size)

    entries = [
        Entry(root / "main.py", size=5),
        Entry(root / "external-link", symlink=True, size=100),
    ]
    monkeypatch.setattr(
        "modules.system.monitoring.utils.os.scandir",
        lambda _: nullcontext(entries),
    )

    assert _directory_size(root) == 5


def test_format_bytes_handles_unavailable_and_large_values() -> None:
    assert _format_bytes(None) == "N/A"
    assert _format_bytes(1024) == "1.0 KiB"


def test_format_duration_uses_compact_units() -> None:
    from modules.system.monitoring import _format_duration

    assert _format_duration(90061) == "1d 01h 01m"
    assert _format_duration(65) == "1m 5s"
    assert _format_duration(None) == "N/A"


def test_loader_import_path_containment(tmp_path: Path) -> None:
    from src.loader.imports import ModuleImporter

    root = tmp_path / "module"
    child = root / "package" / "module.py"
    outside = tmp_path / "outside.py"

    assert ModuleImporter._is_relative_to(child, root)
    assert not ModuleImporter._is_relative_to(outside, root)
