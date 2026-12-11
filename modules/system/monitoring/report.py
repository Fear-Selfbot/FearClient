from __future__ import annotations

import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from fearModule.client import FearClient

from .platform_metrics import (
    _cpu_percent,
    _linux_temperature,
    _read_cpu_times,
    _read_meminfo,
    _windows_cpu_times,
    _windows_handle_count,
    _windows_memory,
    _windows_process_memory,
    _windows_uptime,
)
from .utils import _directory_size, _format_bytes, _format_duration


class SystemMonitor:
    """Collect host, FearClient process, and module storage diagnostics."""

    def __init__(self, client: FearClient) -> None:
        self.client = client
        self._storage_lock = threading.Lock()
        self._storage_checked_at = 0.0
        self._storage_metrics: tuple[int, int, int] | None = None

    def render(self, view: str = "overview") -> str:
        if view == "help":
            return self.render_help()
        if view == "modules":
            return self._render_modules()
        if view == "disk":
            return self._render_disk()
        if view == "memory":
            return self._render_memory()
        if view == "cpu":
            return self._render_cpu()
        if view == "process":
            return self._render_process()
        if view != "overview":
            return self.render_help()

        with ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="fear-sysmon",
        ) as pool:
            cpu_future = pool.submit(self._render_cpu)
            disk_future = pool.submit(self._render_disk)
            memory = self._render_memory()
            process = self._render_process()
            runtime = self._render_runtime()
            cpu = cpu_future.result()
            disk = disk_future.result()

        return (
            f" **FearClient System**\n\n"
            f"{cpu}\n\n"
            f"{memory}\n\n"
            f"{disk}\n\n"
            f"{process}\n\n"
            f"{runtime}"
        )

    @staticmethod
    def render_help() -> str:
        return (
            "**System monitoring**\n"
            ".sys - overview\n"
            ".sys cpu - CPU utilization\n"
            ".sys memory - RAM and swap\n"
            ".sys disk - disk capacity and storage\n"
            ".sys process - FearClient process\n"
            ".sys modules - installed modules and loader diagnostics"
        )

    def _host_cpu(self) -> float | None:
        try:
            if sys.platform.startswith("linux"):
                before = _read_cpu_times()
                time.sleep(0.25)
                return _cpu_percent(before, _read_cpu_times())
            if sys.platform == "win32":
                before = _windows_cpu_times()
                if before is None:
                    return None
                time.sleep(0.25)
                after = _windows_cpu_times()
                return _cpu_percent(before, after) if after is not None else None
        except OSError, ValueError, IndexError:
            return None
        return None

    def _render_cpu(self) -> str:
        host_cpu = self._host_cpu()
        process_cpu = self._process_cpu()
        host_text = f"{host_cpu:.1f}%" if host_cpu is not None else "N/A"
        process_text = (
            f"{process_cpu:.1f}% average since startup"
            if process_cpu is not None
            else "N/A"
        )
        temperature = _linux_temperature() if sys.platform.startswith("linux") else None
        temperature_text = f"{temperature:.1f} °C" if temperature is not None else "N/A"
        return (
            "**CPU**\n"
            f"Host utilization: {host_text}\n"
            f"FearClient process: {process_text}\n"
            f"Temperature: {temperature_text}"
        )

    def _process_cpu(self) -> float | None:
        started_at = getattr(self.client, "started_at", None)
        if not isinstance(started_at, (int, float)):
            return None
        elapsed = time.monotonic() - started_at
        if elapsed <= 0:
            return None
        return time.process_time() * 100 / elapsed

    def _memory(self) -> tuple[int | None, int | None, int | None, int | None]:
        if sys.platform.startswith("linux"):
            try:
                info = _read_meminfo()
                total = info.get("MemTotal")
                available = info.get("MemAvailable")
                swap_total = info.get("SwapTotal")
                swap_free = info.get("SwapFree")
                return (
                    total,
                    max(0, total - available)
                    if total is not None and available is not None
                    else None,
                    swap_total,
                    max(0, swap_total - swap_free)
                    if swap_total is not None and swap_free is not None
                    else None,
                )
            except OSError, ValueError:
                return None, None, None, None

        windows = _windows_memory()
        if windows is not None:
            total, available, swap_total, swap_used = windows
            return total, max(0, total - available), swap_total, swap_used
        return None, None, None, None

    def _render_memory(self) -> str:
        total, used, swap_total, swap_used = self._memory()
        process_memory = self._process_memory()
        ram = (
            f"{_format_bytes(used)} / {_format_bytes(total)}"
            if used is not None and total is not None
            else "N/A"
        )
        swap = (
            f"{_format_bytes(swap_used)} / {_format_bytes(swap_total)}"
            if swap_used is not None and swap_total is not None
            else "N/A"
        )
        return (
            "**Memory**\n"
            f"Host RAM: {ram}\n"
            f"Host swap: {swap}\n"
            f"FearClient RSS: {_format_bytes(process_memory)}"
        )

    def _process_memory(self) -> int | None:
        if sys.platform.startswith("linux"):
            try:
                for line in (
                    Path("/proc/self/status").read_text(encoding="ascii").splitlines()
                ):
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) * 1024
            except OSError, ValueError, IndexError:
                return None
            return None
        return _windows_process_memory()

    def _disk(self) -> tuple[int, int, int]:
        usage = shutil.disk_usage(Path.cwd())
        return usage.total, usage.used, usage.free

    def _render_disk(self) -> str:
        total, used, free = self._disk()
        code_size, dependency_size, _ = self._storage()
        return (
            "**Disk**\n"
            f"Filesystem: {_format_bytes(used)} used / {_format_bytes(total)} total\n"
            f"Free: {_format_bytes(free)}\n"
            f"FUR module code: {_format_bytes(code_size)}\n"
            f"Module environments: {_format_bytes(dependency_size)}"
        )

    def _render_process(self) -> str:
        uptime = self._runtime_uptime()
        if sys.platform.startswith("linux"):
            try:
                status = Path("/proc/self/status").read_text(encoding="ascii")
                thread_line = next(
                    (
                        line
                        for line in status.splitlines()
                        if line.startswith("Threads:")
                    ),
                    None,
                )
                threads = (
                    int(thread_line.split()[1])
                    if thread_line
                    else threading.active_count()
                )
            except OSError, ValueError, IndexError:
                threads = threading.active_count()
            try:
                handles = len(list(Path("/proc/self/fd").iterdir()))
            except OSError:
                handles = None
        else:
            threads = threading.active_count()
            handles = _windows_handle_count()

        return (
            "**FearClient process**\n"
            f"Uptime: {_format_duration(uptime)}\n"
            f"CPU time: {_format_duration(time.process_time())}\n"
            f"Python threads: {threads}\n"
            f"Open file descriptors / handles: "
            f"{handles if handles is not None else 'N/A'}\n"
            "Process network I/O: N/A (not reliably exposed by the current runtime)"
        )

    def _runtime_uptime(self) -> float | None:
        started_at = getattr(self.client, "started_at", None)
        if not isinstance(started_at, (int, float)):
            return None
        return max(0.0, time.monotonic() - started_at)

    def _host_uptime(self) -> float | None:
        if sys.platform.startswith("linux"):
            try:
                return float(
                    Path("/proc/uptime").read_text(encoding="ascii").split()[0]
                )
            except OSError, ValueError, IndexError:
                return None
        return _windows_uptime()

    def _render_runtime(self) -> str:
        loader = self.client.loader
        duration = getattr(loader, "last_load_duration", None)
        error = getattr(loader, "last_load_error", None)
        loaded_at = getattr(loader, "last_load_at", None)
        error_text = error or "None"
        if len(error_text) > 240:
            error_text = error_text[:237] + "..."
        load_text = f"{duration * 1000:.0f} ms" if duration is not None else "N/A"
        return (
            "**Runtime**\n"
            f"Python: {sys.version.split()[0]}\n"
            f"FearClient: {self._client_version()}\n"
            f"Host uptime: {_format_duration(self._host_uptime())}\n"
            f"FearClient uptime: {_format_duration(self._runtime_uptime())}\n"
            f"Last module load: {load_text}\n"
            f"Last load at: {loaded_at or 'N/A'}\n"
            f"Last load error: {error_text}"
        )

    @staticmethod
    def _client_version() -> str:
        try:
            return version("fear-selfbot")
        except PackageNotFoundError:
            return "unknown"

    def _storage(self) -> tuple[int, int, int]:
        with self._storage_lock:
            now = time.monotonic()
            if (
                self._storage_metrics is not None
                and now - self._storage_checked_at < 60
            ):
                return self._storage_metrics

            manager = self.client.module_manager
            installed = manager.installed()
            with ThreadPoolExecutor(
                max_workers=2,
                thread_name_prefix="fear-storage",
            ) as pool:
                code_future = pool.submit(_directory_size, manager.storage.modules_dir)
                dep_future = pool.submit(
                    _directory_size, manager.storage.dependencies_dir
                )
                code_size = code_future.result()
                dependency_size = dep_future.result()

            self._storage_metrics = (code_size, dependency_size, len(installed))
            self._storage_checked_at = time.monotonic()
            return self._storage_metrics

    def _render_modules(self) -> str:
        code_size, dependency_size, installed_count = self._storage()
        loader = self.client.loader
        timings = getattr(loader, "module_load_durations", {})
        timing_text = (
            "\n".join(
                f"- {name}: {duration * 1000:.0f} ms"
                for name, duration in sorted(timings.items())
            )
            if timings
            else "No per-module load timings recorded."
        )
        error = getattr(loader, "last_load_error", None) or "None"
        if len(error) > 240:
            error = error[:237] + "..."
        return (
            "**Modules**\n"
            f"Installed FUR modules: {installed_count}\n"
            f"Stored module code: {_format_bytes(code_size)}\n"
            f"Dependency environments: {_format_bytes(dependency_size)}\n"
            f"Loaded runtime modules: {len(loader.modules)}\n"
            f"Last load error: {error}\n\n"
            "**Last per-module load durations**\n"
            f"{timing_text}"
        )
