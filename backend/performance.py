"""Low-overhead, on-demand development counters (no sampling thread)."""

from __future__ import annotations

from collections import deque
import ctypes
import os
import sys
from threading import Lock
from time import monotonic, perf_counter
from typing import Any, Callable, TypeVar

T = TypeVar("T")
_lock = Lock()
_durations: dict[str, dict[str, float | int]] = {}
_websocket_sends: deque[float] = deque(maxlen=1000)
_last_process_cpu: tuple[float, float] | None = None


class _FileTime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_uint32), ("page_fault_count", ctypes.c_uint32),
        ("peak_working_set_size", ctypes.c_size_t), ("working_set_size", ctypes.c_size_t),
        ("quota_peak_paged_pool_usage", ctypes.c_size_t), ("quota_paged_pool_usage", ctypes.c_size_t),
        ("quota_peak_non_paged_pool_usage", ctypes.c_size_t), ("quota_non_paged_pool_usage", ctypes.c_size_t),
        ("pagefile_usage", ctypes.c_size_t), ("peak_pagefile_usage", ctypes.c_size_t),
    ]


def _windows_process_resources() -> dict[str, Any]:
    global _last_process_cpu
    if sys.platform != "win32":
        return {"working_set_mb": None, "cpu_percent_sample": None, "gpu_percent": None, "note": "Windows process counters are available in the desktop build; GPU requires external measurement."}
    try:
        # Preserve the full pointer width of the Windows pseudo-handle on x64.
        current_process = ctypes.windll.kernel32.GetCurrentProcess
        current_process.restype = ctypes.c_void_p
        process = ctypes.c_void_p(current_process())
        memory = _ProcessMemoryCounters()
        memory.cb = ctypes.sizeof(memory)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(process, ctypes.byref(memory), memory.cb):
            raise OSError("GetProcessMemoryInfo failed")
        creation, exit_time, kernel, user = _FileTime(), _FileTime(), _FileTime(), _FileTime()
        if not ctypes.windll.kernel32.GetProcessTimes(process, ctypes.byref(creation), ctypes.byref(exit_time), ctypes.byref(kernel), ctypes.byref(user)):
            raise OSError("GetProcessTimes failed")
        cpu_ticks = ((kernel.high << 32) | kernel.low) + ((user.high << 32) | user.low)
        now = monotonic()
        cpu_seconds = cpu_ticks / 10_000_000
        with _lock:
            prior = _last_process_cpu
            _last_process_cpu = (now, cpu_seconds)
        cpu_percent = None
        if prior and now > prior[0]:
            cpu_percent = max(0.0, (cpu_seconds - prior[1]) / (now - prior[0]) * 100 / max(1, os.cpu_count() or 1))
        return {
            "working_set_mb": round(memory.working_set_size / (1024 * 1024), 2),
            "cpu_percent_sample": round(cpu_percent, 3) if cpu_percent is not None else None,
            "gpu_percent": None,
            "note": "CPU is the normalized average since the prior on-demand snapshot; GPU requires Windows performance-counter sampling.",
        }
    except (AttributeError, OSError, ValueError) as exc:
        return {"working_set_mb": None, "cpu_percent_sample": None, "gpu_percent": None, "note": f"Process resource counters unavailable: {exc}"}


def measure(name: str, operation: Callable[[], T]) -> T:
    started = perf_counter()
    try:
        return operation()
    finally:
        elapsed_ms = (perf_counter() - started) * 1000
        with _lock:
            metric = _durations.setdefault(name, {"count": 0, "total_ms": 0.0, "max_ms": 0.0})
            metric["count"] = int(metric["count"]) + 1
            metric["total_ms"] = float(metric["total_ms"]) + elapsed_ms
            metric["max_ms"] = max(float(metric["max_ms"]), elapsed_ms)


def record_websocket_send() -> None:
    with _lock:
        _websocket_sends.append(monotonic())


def record_duration(name: str, elapsed_ms: float) -> None:
    with _lock:
        metric = _durations.setdefault(name, {"count": 0, "total_ms": 0.0, "max_ms": 0.0})
        metric["count"] = int(metric["count"]) + 1
        metric["total_ms"] = float(metric["total_ms"]) + max(0.0, elapsed_ms)
        metric["max_ms"] = max(float(metric["max_ms"]), elapsed_ms)


def snapshot() -> dict[str, Any]:
    now = monotonic()
    with _lock:
        durations = {name: dict(values) for name, values in _durations.items()}
        recent_sends = sum(1 for sent_at in _websocket_sends if now - sent_at <= 60)
        total_sends = len(_websocket_sends)
    for metric in durations.values():
        count = int(metric["count"])
        metric["average_ms"] = round(float(metric["total_ms"]) / count, 3) if count else 0.0
        metric["total_ms"] = round(float(metric["total_ms"]), 3)
        metric["max_ms"] = round(float(metric["max_ms"]), 3)
    return {
        "process": _windows_process_resources(),
        "local_recommendation": durations.get("local_recommendation", {"count": 0, "average_ms": 0, "max_ms": 0}),
        "recommendation_calculation": durations.get("recommendation", {"count": 0, "average_ms": 0, "max_ms": 0}),
        "event_processing": durations.get("event_processing", {"count": 0, "average_ms": 0, "max_ms": 0}),
        "event_to_websocket": durations.get("event_to_websocket", {"count": 0, "average_ms": 0, "max_ms": 0}),
        "websocket": {"recent_messages_per_minute": recent_sends, "tracked_send_count": total_sends},
        "sampling": "on demand; no background sampler",
    }
