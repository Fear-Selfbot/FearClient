from __future__ import annotations

import ctypes
import sys
from pathlib import Path


def _read_meminfo(path: Path = Path("/proc/meminfo")) -> dict[str, int]:
    values: dict[str, int] = {}
    for line in path.read_text(encoding="ascii").splitlines():
        key, separator, raw_value = line.partition(":")
        if not separator:
            continue
        parts = raw_value.split()
        if not parts:
            continue
        value = int(parts[0])
        values[key] = value * 1024 if len(parts) > 1 and parts[1] == "kB" else value
    return values


def _read_cpu_times(path: Path = Path("/proc/stat")) -> tuple[int, int]:
    line = path.read_text(encoding="ascii").splitlines()[0]
    values = [int(value) for value in line.split()[1:9]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return sum(values), idle


def _windows_cpu_times() -> tuple[int, int] | None:
    if sys.platform != "win32":
        return None

    class FileTime(ctypes.Structure):
        _fields_ = [("low", ctypes.c_ulong), ("high", ctypes.c_ulong)]

    def as_int(value: FileTime) -> int:
        return (value.high << 32) | value.low

    idle, kernel, user = FileTime(), FileTime(), FileTime()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_system_times = kernel32.GetSystemTimes
    get_system_times.argtypes = [
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
    ]
    get_system_times.restype = ctypes.c_int
    if not get_system_times(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        return None
    return as_int(kernel) + as_int(user), as_int(idle)


def _cpu_percent(before: tuple[int, int], after: tuple[int, int]) -> float | None:
    total_delta = after[0] - before[0]
    idle_delta = after[1] - before[1]
    if total_delta <= 0 or idle_delta < 0:
        return None
    return max(0.0, min(100.0, (total_delta - idle_delta) * 100 / total_delta))


def _linux_temperature() -> float | None:
    paths = list(Path("/sys/class/thermal").glob("thermal_zone*/temp"))
    paths.extend(Path("/sys/class/hwmon").glob("hwmon*/temp*_input"))
    readings: list[float] = []
    for path in paths:
        try:
            value = int(path.read_text(encoding="ascii").strip())
        except OSError, ValueError:
            continue
        temperature = value / 1000
        if 0 < temperature < 150:
            readings.append(temperature)
    return max(readings) if readings else None


def _windows_memory() -> tuple[int, int, int | None, int | None] | None:
    if sys.platform != "win32":
        return None

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return (
        int(status.ullTotalPhys),
        int(status.ullAvailPhys),
        None,
        None,
    )


def _windows_process_memory() -> int | None:
    if sys.platform != "win32":
        return None

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    process = kernel32.GetCurrentProcess()
    get_memory_info = psapi.GetProcessMemoryInfo
    get_memory_info.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ProcessMemoryCounters),
        ctypes.c_ulong,
    ]
    get_memory_info.restype = ctypes.c_int
    if not get_memory_info(process, ctypes.byref(counters), counters.cb):
        return None
    return int(counters.WorkingSetSize)


def _windows_handle_count() -> int | None:
    if sys.platform != "win32":
        return None
    count = ctypes.c_ulong()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    get_handle_count = kernel32.GetProcessHandleCount
    get_handle_count.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    get_handle_count.restype = ctypes.c_int
    if not get_handle_count(kernel32.GetCurrentProcess(), ctypes.byref(count)):
        return None
    return int(count.value)


def _windows_uptime() -> float | None:
    if sys.platform != "win32":
        return None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    return kernel32.GetTickCount64() / 1000
