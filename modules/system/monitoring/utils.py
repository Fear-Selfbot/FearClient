from __future__ import annotations

import os
from pathlib import Path


def _directory_size(path: Path) -> int:
    total = 0
    if not path.is_dir() or path.is_symlink():
        return total
    for root, directories, files in os.walk(path, followlinks=False):
        directories[:] = [
            name for name in directories if not (Path(root) / name).is_symlink()
        ]
        for name in files:
            file_path = Path(root) / name
            try:
                if not file_path.is_symlink() and file_path.is_file():
                    total += file_path.stat().st_size
            except OSError:
                continue
    return total


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "N/A"
    amount = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return f"{amount:.1f} {unit}" if unit != "B" else f"{int(amount)} B"
        amount /= 1024
    return f"{amount:.1f} TiB"


def _format_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "N/A"
    total = int(seconds)
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)
    if days:
        return f"{days}d {hours:02}h {minutes:02}m"
    if hours:
        return f"{hours}h {minutes:02}m {secs:02}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"
