"""Make faster-whisper find CUDA on Windows without a manual CUDA install.

faster-whisper runs on CTranslate2, which needs the CUDA 12 cuBLAS and
cuDNN 9 DLLs. The easy route is `pip install nvidia-cublas-cu12
"nvidia-cudnn-cu12==9.*"` (the `gpu` extra in pyproject.toml). Those wheels put
the DLLs inside site-packages/nvidia/*/bin, which Windows doesn't search by
default. Call `prepare_cuda()` before importing faster_whisper.

`GpuEnergy` reads how much energy the card has used (for the joules-per-reply
column of the M8 report). It talks to nvml.dll, which comes with the NVIDIA
driver, through ctypes, so it needs no extra package.
Adapted from OpenJarvis (Apache-2.0): src/openjarvis/telemetry/energy_nvidia.py (reading the
card's total-energy counter at the start and end and taking the difference, and checking once
that the card has the counter).
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path


def nvidia_dll_dirs() -> list[Path]:
    """Every site-packages/nvidia/<library>/bin (or lib) folder.

    All of them, not a fixed list: onnxruntime also needs cufft and curand,
    and cuDNN 9 loads helper DLLs (cudnn_engines_tensor_ir64_9.dll ...) by
    name only when it first runs, so their folder must be searchable.
    """
    dirs: list[Path] = []
    for entry in sys.path:
        base = Path(entry) / "nvidia"
        if not base.is_dir():
            continue
        for sub in sorted(base.iterdir()):
            for folder in ("bin", "lib"):
                d = sub / folder
                if d.is_dir() and d not in dirs:
                    dirs.append(d)
    return dirs


def prepare_cuda() -> list[Path]:
    """Add pip-installed NVIDIA DLL folders to the search path (Windows only)."""
    if sys.platform != "win32":
        return []
    added = []
    for d in nvidia_dll_dirs():
        try:
            os.add_dll_directory(str(d))
        except (OSError, AttributeError):
            continue
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
        added.append(d)
    return added


def gpu_memory_mb() -> tuple[int, int] | None:
    """(used, total) MB on the first NVIDIA card, from nvidia-smi; None without one."""
    import shutil
    import subprocess

    exe = shutil.which("nvidia-smi")
    if exe is None:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, check=True).stdout
        used, total = (int(x) for x in out.splitlines()[0].split(","))
        return used, total
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return None


def cuda_device_count() -> int:
    """Number of CUDA devices CTranslate2 can see (0 if none or not installed)."""
    prepare_cuda()
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count()
    except Exception:
        return 0


# ---- energy ------------------------------------------------------------------------------------
NVML_ERROR_NOT_SUPPORTED = 3


class NvmlError(RuntimeError):
    def __init__(self, call: str, code: int):
        super().__init__(f"{call} returned NVML error {code}")
        self.call, self.code = call, code


def _nvml_paths() -> list[str]:
    """Where the driver puts NVML (the same places nvidia-ml-py looks)."""
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        return [os.path.join(windir, "System32", "nvml.dll"),
                os.path.join(program_files, "NVIDIA Corporation", "NVSMI", "nvml.dll")]
    return ["libnvidia-ml.so.1"]


class Nvml:
    """The four NVML calls GpuEnergy needs, through ctypes. Raises OSError without a driver."""

    def __init__(self, paths: list[str] | None = None):
        import ctypes

        self._ctypes = ctypes
        problems = []
        for path in paths or _nvml_paths():
            try:
                self._lib = ctypes.CDLL(path)
                break
            except OSError as exc:
                problems.append(f"{path}: {exc}")
        else:
            raise OSError("no NVIDIA driver library (" + "; ".join(problems) + ")")

    def _check(self, call: str, code: int) -> None:
        if code != 0:
            raise NvmlError(call, code)

    def init(self) -> None:
        self._check("nvmlInit_v2", self._lib.nvmlInit_v2())

    def handle(self, index: int):
        handle = self._ctypes.c_void_p()
        self._check("nvmlDeviceGetHandleByIndex_v2",
                    self._lib.nvmlDeviceGetHandleByIndex_v2(self._ctypes.c_uint(index),
                                                            self._ctypes.byref(handle)))
        return handle

    def energy_mj(self, handle) -> int:
        """Millijoules the card has used since the driver last loaded (Volta and newer)."""
        energy = self._ctypes.c_ulonglong()
        self._check("nvmlDeviceGetTotalEnergyConsumption",
                    self._lib.nvmlDeviceGetTotalEnergyConsumption(handle, self._ctypes.byref(energy)))
        return int(energy.value)

    def shutdown(self) -> None:
        self._check("nvmlShutdown", self._lib.nvmlShutdown())


class GpuEnergy:
    """The card's energy counter, read at the start and end of a turn.

    It counts the whole card: if a game or another program uses the GPU during a
    turn, that counts too. Turns that run at the same time each see all of it.

    On the RTX 4050 Laptop (driver 591.44, 4 Dec 2026) the counter agreed with the
    power readings within 5% while the card worked (48 W against 45 W under Whisper),
    but when the card woke from deep sleep both jumped to impossible values (up to
    590 W). `plausible()` drops a reading whose average is above what the card can draw.
    """

    def __init__(self, nvml, handle, *, max_watts: float | None = 150.0):
        self._nvml, self._handle = nvml, handle
        self.max_watts = max_watts
        self._lock = threading.Lock()
        self._closed = False

    def read_mj(self) -> int | None:
        """The counter now, in millijoules; None if the read fails or after close()."""
        with self._lock:
            if self._closed:
                return None
            try:
                return int(self._nvml.energy_mj(self._handle))
            except Exception:
                return None

    @staticmethod
    def joules(start_mj: int | None, end_mj: int | None) -> float | None:
        """Joules between two readings; None if one is missing or the counter went back
        (the driver reloaded in between, so the difference means nothing)."""
        if start_mj is None or end_mj is None or end_mj < start_mj:
            return None
        return round((end_mj - start_mj) / 1000, 2)

    def plausible(self, joules: float, seconds: float) -> bool:
        """False when the average power is more than the card can draw. The counter moves
        in steps of about 0.1 s, so shorter spans count as 0.1 s."""
        if self.max_watts is None:
            return True
        return joules / max(seconds, 0.1) <= self.max_watts

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._nvml.shutdown()
            except Exception:
                pass


def open_gpu_energy(index: int = 0, *, nvml=None,
                    max_watts: float | None = 150.0) -> tuple[GpuEnergy | None, str]:
    """(GpuEnergy, "") when the card has an energy counter, else (None, why not).
    `nvml` is for tests; by default the driver's library is loaded."""
    try:
        nvml = nvml if nvml is not None else Nvml()
    except OSError:
        return None, "no NVIDIA driver"
    try:
        nvml.init()
    except Exception as exc:
        return None, f"NVML didn't start ({exc})"
    try:
        handle = nvml.handle(index)
        nvml.energy_mj(handle)                          # one test read: older cards have no counter
    except NvmlError as exc:
        _quiet_shutdown(nvml)
        if exc.code == NVML_ERROR_NOT_SUPPORTED:
            return None, "this card has no energy counter (it needs Volta or newer)"
        return None, f"couldn't read card {index} ({exc})"
    except Exception as exc:
        _quiet_shutdown(nvml)
        return None, f"couldn't read card {index} ({type(exc).__name__})"
    return GpuEnergy(nvml, handle, max_watts=max_watts), ""


def _quiet_shutdown(nvml) -> None:
    try:
        nvml.shutdown()
    except Exception:
        pass
