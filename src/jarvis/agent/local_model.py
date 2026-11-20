"""Ollama, the model on this computer: Jarvis starts it when it isn't running.

It is the last model on every route (config/settings.toml), the one with no daily limit and no internet,
so it has to be there when the free cloud models are out. On 3 Nov they all were (both Groq models at their
daily tokens, OpenRouter at its 50 requests, Gemini overloaded) and Ollama wasn't running, so every turn
said "I can't reach any language model".

    ensure("http://localhost:11434/v1", path="", models_dir="", log_dir=Path("logs"))
        -> "running" (it already was), "started", "not_installed", "failed", or "remote" (not this computer)

`ollama serve` runs in the background with no window; its output goes to logs/ollama.log.
ManagedOllama retains ownership of a server it starts, so Jarvis can stop that process on exit
without stopping an independently running Ollama instance.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def server_root(base_url: str) -> str | None:
    """'http://localhost:11434/v1' -> 'http://127.0.0.1:11434'; None for a model on another computer."""
    u = urlparse(base_url)
    if u.hostname not in LOCAL_HOSTS:
        return None
    return f"http://127.0.0.1:{u.port or 11434}"


def running(root: str, timeout_s: float = 0.7) -> bool:
    try:
        with urllib.request.urlopen(f"{root}/api/version", timeout=timeout_s) as answer:
            return answer.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def find(path: str = "") -> str | None:
    """ollama.exe: the configured path, else on PATH, else where Ollama's installer puts it by default."""
    if path:
        return path if Path(path).is_file() else None
    found = shutil.which("ollama")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    candidates = [Path(local) / "Programs" / "Ollama" / "ollama.exe"] if local else []
    return next((str(c) for c in candidates if c.is_file()), None)


def start(exe: str, models_dir: str = "", log_dir: Path | None = None) -> subprocess.Popen:
    env = dict(os.environ)
    if models_dir and not env.get("OLLAMA_MODELS"):
        env["OLLAMA_MODELS"] = models_dir
    out = subprocess.DEVNULL
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        out = open(log_dir / "ollama.log", "ab")  # noqa: SIM115 - closed after Popen duplicates the handle
    # CREATE_NO_WINDOW is ignored with DETACHED_PROCESS: use it alone to suppress the console.
    extra: dict = ({"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32"
                   else {"start_new_session": True})
    try:
        return subprocess.Popen([exe, "serve"], env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out, **extra)
    finally:
        if log_dir is not None:
            out.close()  # the child has its own handle; the parent must not keep this file open


def ensure(base_url: str, path: str = "", models_dir: str = "", log_dir: Path | None = None,
           wait_s: float = 15.0, *, is_running=running, finder=find, starter=start, sleep=time.sleep,
           cancelled=lambda: False) -> str:
    """Start Ollama if it's installed and not running; wait until it answers (at most `wait_s`)."""
    root = server_root(base_url)
    if root is None:
        return "remote"
    if cancelled():
        return "stopped"
    if is_running(root):
        return "stopped" if cancelled() else "running"
    exe = finder(path)
    if exe is None:
        return "not_installed"
    if cancelled():
        return "stopped"
    try:
        proc = starter(exe, models_dir, log_dir)
    except OSError:
        return "failed"
    waited = 0.0
    while waited < wait_s:
        if cancelled():
            return "stopped"
        poll = getattr(proc, "poll", None)
        if poll is not None and poll() is not None:
            return "failed"
        sleep(0.5)
        waited += 0.5
        if cancelled():
            return "stopped"
        if is_running(root):
            return "stopped" if cancelled() else "started"
    return "stopped" if cancelled() else "failed"


def _stop_process(proc) -> None:
    """Stop the captured process and its runner children, never a process found by name/port."""
    try:
        if proc.poll() is not None:
            return
        if sys.platform == "win32":
            pid = proc.pid
            if isinstance(pid, int) and pid > 0:
                try:
                    result = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                                            stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=False,
                                            creationflags=subprocess.CREATE_NO_WINDOW)
                    if result.returncode == 0:
                        proc.wait(timeout=3)
                        return
                except (OSError, subprocess.SubprocessError):
                    pass
            # Fall back to the owned handle if taskkill isn't available or failed.
            if proc.poll() is not None:
                return
            proc.terminate()
        else:
            # start() creates a new session, whose process group belongs to this server.
            kill_group = getattr(os, "killpg", None)
            if kill_group is None:
                proc.terminate()
            else:
                try:
                    kill_group(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    return
                except OSError:
                    proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            kill_group = getattr(os, "killpg", None) if sys.platform != "win32" else None
            if kill_group is not None:
                try:
                    kill_group(proc.pid, signal.SIGKILL)
                except OSError:
                    proc.kill()
            else:
                proc.kill()
            proc.wait(timeout=3)
    except (OSError, subprocess.SubprocessError):
        pass  # Already exited or inaccessible: never search for a different server to kill.


class _StartStopped(Exception):
    pass


class ManagedOllama:
    """Own only the server this Jarvis instance starts, including startup/exit races."""

    def __init__(self):
        self._lock = threading.Lock()
        self._close_lock = threading.Lock()
        self._stopping = threading.Event()
        self._leave_running = False
        self._process = None

    def ensure(self, base_url: str, path: str = "", models_dir: str = "", log_dir: Path | None = None,
               wait_s: float = 15.0, **testdeps) -> str:
        if self._stopping.is_set():
            return "stopped"
        deps = dict(testdeps)
        starter = deps.pop("starter", start)
        external_cancelled = deps.pop("cancelled", lambda: False)

        def cancelled():
            return self._stopping.is_set() or external_cancelled()

        def owned_start(exe, model_folder, logs):
            # close() signals before taking this lock. A process created during close
            # is always registered before close can collect and terminate it.
            with self._lock:
                if cancelled():
                    raise _StartStopped
                if self._process is not None and self._process.poll() is None:
                    return self._process
                self._process = starter(exe, model_folder, logs)
                return self._process

        deps.setdefault("sleep", self._stopping.wait)
        try:
            status = ensure(base_url, path, models_dir, log_dir, wait_s,
                            starter=owned_start, cancelled=cancelled, **deps)
        except _StartStopped:
            status = "stopped"
        except BaseException:
            self._stop_owned()
            raise
        if cancelled():
            status = "stopped"
        if status in ("failed", "stopped"):
            self._stop_owned()
        return status

    def _stop_owned(self) -> None:
        with self._lock:
            if self._leave_running:
                return
            proc, self._process = self._process, None
        if proc is not None:
            _stop_process(proc)

    def close(self, stop_on_exit: bool = True) -> None:
        # A separate short lock fixes the policy before publishing the stop signal,
        # including close(False) racing with the worker's readiness polling.
        with self._close_lock:
            if self._stopping.is_set():
                return
            self._leave_running = not stop_on_exit
            self._stopping.set()
        self._stop_owned()


__all__ = ["ManagedOllama", "ensure", "find", "running", "server_root", "start"]
