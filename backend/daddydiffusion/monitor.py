"""Samples GPU / CPU / RAM / disk once per second and broadcasts it."""

from __future__ import annotations

import asyncio
import collections
import logging
import platform
import shutil
import time

import psutil

from .config import Paths
from .events import hub

log = logging.getLogger(__name__)

try:
    import pynvml

    pynvml.nvmlInit()
    _NVML = True
except Exception:  # no NVIDIA driver / library
    _NVML = False


def _gpu_static() -> list[dict]:
    if not _NVML:
        return []
    gpus = []
    for i in range(pynvml.nvmlDeviceGetCount()):
        h = pynvml.nvmlDeviceGetHandleByIndex(i)
        name = pynvml.nvmlDeviceGetName(h)
        gpus.append({
            "index": i,
            "name": name.decode() if isinstance(name, bytes) else name,
            "vram_total": pynvml.nvmlDeviceGetMemoryInfo(h).total,
        })
    return gpus


def _gpu_sample() -> list[dict]:
    if not _NVML:
        return []
    out = []
    for i in range(pynvml.nvmlDeviceGetCount()):
        h = pynvml.nvmlDeviceGetHandleByIndex(i)
        mem = pynvml.nvmlDeviceGetMemoryInfo(h)
        util = pynvml.nvmlDeviceGetUtilizationRates(h)
        d = {"index": i, "util": util.gpu, "vram_used": mem.used, "vram_total": mem.total, "temp": None, "power": None, "power_limit": None, "clock_sm": None, "fan": None}
        for key, fn in (
            ("temp", lambda: pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU)),
            ("power", lambda: pynvml.nvmlDeviceGetPowerUsage(h) / 1000.0),
            ("power_limit", lambda: pynvml.nvmlDeviceGetEnforcedPowerLimit(h) / 1000.0),
            ("clock_sm", lambda: pynvml.nvmlDeviceGetClockInfo(h, pynvml.NVML_CLOCK_SM)),
            ("fan", lambda: pynvml.nvmlDeviceGetFanSpeed(h)),
        ):
            try:
                d[key] = fn()
            except pynvml.NVMLError:
                pass
        out.append(d)
    return out


class Monitor:
    def __init__(self, paths: Paths, history_seconds: int = 300):
        self.paths = paths
        self.history: collections.deque[dict] = collections.deque(maxlen=history_seconds)
        self.static = {
            "gpus": _gpu_static(),
            "cpu_name": platform.processor() or platform.machine(),
            "cpu_cores": psutil.cpu_count(logical=False),
            "cpu_threads": psutil.cpu_count(),
            "ram_total": psutil.virtual_memory().total,
            "os": f"{platform.system()} {platform.release()}",
            "nvml": _NVML,
        }
        psutil.cpu_percent()  # prime

    def sample(self) -> dict:
        vm = psutil.virtual_memory()
        disk = shutil.disk_usage(self.paths.data)
        return {
            "t": time.time(),
            "cpu": psutil.cpu_percent(),
            "ram_used": vm.total - vm.available,
            "ram_total": vm.total,
            "disk_free": disk.free,
            "disk_total": disk.total,
            "gpus": _gpu_sample(),
        }

    async def run(self) -> None:
        while True:
            try:
                s = await asyncio.to_thread(self.sample)
                self.history.append(s)
                hub.publish("system.sample", s)
            except Exception:
                log.exception("monitor sample failed")
            await asyncio.sleep(1.0)
