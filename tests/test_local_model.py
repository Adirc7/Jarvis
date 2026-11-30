"""Ollama, the model on this computer, started by Jarvis when it isn't running (agent/local_model.py)."""

from __future__ import annotations

import os
import subprocess
import threading
from types import SimpleNamespace as NS

import pytest

from jarvis.agent import local_model
from jarvis.agent.local_model import ManagedOllama, ensure, find, server_root


def test_only_a_model_on_this_computer_is_started():
    assert server_root("http://localhost:11434/v1") == "http://127.0.0.1:11434"
    assert server_root("http://127.0.0.1:9999/v1") == "http://127.0.0.1:9999"
    assert server_root("https://api.groq.com/openai/v1") is None
    assert ensure("https://api.groq.com/openai/v1") == "remote"


def test_started_when_installed_and_not_running(tmp_path):
    state = {"up": False, "started": []}

    def starter(exe, models_dir, log_dir):
        state["started"].append((exe, models_dir, log_dir))
        state["up"] = True

    status = ensure("http://localhost:11434/v1", "", "D:/Ollama/models", tmp_path, is_running=lambda root: state["up"],
                    finder=lambda path: "D:/Ollama/app/ollama.exe", starter=starter, sleep=lambda s: None)
    assert status == "started" and state["started"] == [("D:/Ollama/app/ollama.exe", "D:/Ollama/models", tmp_path)]


def test_left_alone_when_running_and_reported_when_missing_or_stuck():
    never = {"starter": lambda *a: None, "sleep": lambda s: None}
    assert ensure("http://localhost:11434/v1", is_running=lambda r: True, finder=lambda p: None, **never) == "running"
    assert ensure("http://localhost:11434/v1", is_running=lambda r: False, finder=lambda p: None,
                  **never) == "not_installed"
    assert ensure("http://localhost:11434/v1", is_running=lambda r: False, finder=lambda p: "ollama", wait_s=1,
                  **never) == "failed"


def test_a_configured_path_must_exist(tmp_path):
    exe = tmp_path / "ollama.exe"
    assert find(str(exe)) is None
    exe.write_bytes(b"")
    assert find(str(exe)) == str(exe)


@pytest.mark.parametrize("platform", ["win32", "linux"])
@pytest.mark.parametrize("existing_models", [None, "D:/existing-models"])
def test_server_starts_without_a_console_and_releases_its_parent_log_handle(monkeypatch, tmp_path, platform,
                                                                          existing_models):
    monkeypatch.setattr(local_model, "sys", NS(platform=platform))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    if existing_models is None:
        monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    else:
        monkeypatch.setenv("OLLAMA_MODELS", existing_models)
    seen = []
    process = object()

    def launch(args, **kwargs):
        seen.append((args, kwargs))
        assert not kwargs["stdout"].closed
        kwargs["stdout"].write(b"server output\n")
        return process

    monkeypatch.setattr(subprocess, "Popen", launch)
    log_dir = tmp_path / "logs"
    assert local_model.start("D:/Ollama/ollama.exe", "D:/configured-models", log_dir) is process
    args, kwargs = seen[0]
    assert args == ["D:/Ollama/ollama.exe", "serve"] and kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["stdout"] is kwargs["stderr"] and kwargs["stdout"].closed
    assert kwargs["env"] is not os.environ
    assert kwargs["env"]["OLLAMA_MODELS"] == (existing_models or "D:/configured-models")
    assert os.environ.get("OLLAMA_MODELS") == existing_models
    assert (log_dir / "ollama.log").read_bytes() == b"server output\n"
    if platform == "win32":
        assert kwargs["creationflags"] == 0x08000000 and "start_new_session" not in kwargs
    else:
        assert kwargs["start_new_session"] is True and "creationflags" not in kwargs


def test_server_without_a_log_redirects_output_to_devnull(monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kwargs: seen.append(kwargs))
    local_model.start("ollama")
    assert seen[0]["stdin"] == seen[0]["stdout"] == seen[0]["stderr"] == subprocess.DEVNULL


def test_failed_server_launch_closes_the_log_handle(monkeypatch, tmp_path):
    outputs = []

    def fail(args, **kwargs):
        outputs.append(kwargs["stdout"])
        raise OSError("cannot launch")

    monkeypatch.setattr(subprocess, "Popen", fail)
    with pytest.raises(OSError, match="cannot launch"):
        local_model.start("ollama", log_dir=tmp_path)
    assert outputs[0].closed


class OwnedProcess:
    def __init__(self, pid=43210, alive=True):
        self.pid, self.alive = pid, alive
        self.actions = []

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.actions.append("terminate")
        self.alive = False

    def kill(self):
        self.actions.append("kill")
        self.alive = False

    def wait(self, timeout=None):
        self.actions.append(("wait", timeout))
        self.alive = False
        return 0


def managed_deps(proc, *, ready=True):
    state = {"up": False, "starts": 0}

    def starter(*args):
        state["starts"] += 1
        state["up"] = ready
        return proc

    return state, {"is_running": lambda root: state["up"], "finder": lambda path: "ollama.exe",
                   "starter": starter, "sleep": lambda seconds: None}


def test_managed_server_stops_only_its_own_process_and_close_is_idempotent(monkeypatch):
    stopped = []
    monkeypatch.setattr(local_model, "_stop_process", stopped.append)
    owner = ManagedOllama()
    proc = OwnedProcess()
    state, deps = managed_deps(proc)
    assert owner.ensure("http://localhost:11434/v1", **deps) == "started"
    owner.close()
    owner.close()
    assert stopped == [proc] and state["starts"] == 1
    assert owner.ensure("http://localhost:11434/v1", **deps) == "stopped"
    assert state["starts"] == 1


def test_managed_server_preserves_an_independently_running_ollama(monkeypatch):
    stopped, starts = [], []
    monkeypatch.setattr(local_model, "_stop_process", stopped.append)
    owner = ManagedOllama()
    assert owner.ensure("http://localhost:11434/v1", is_running=lambda root: True,
                        starter=lambda *args: starts.append(args)) == "running"
    owner.close()
    assert stopped == starts == []


def test_managed_server_can_intentionally_keep_its_process_running(monkeypatch):
    stopped = []
    monkeypatch.setattr(local_model, "_stop_process", stopped.append)
    owner = ManagedOllama()
    _, deps = managed_deps(OwnedProcess())
    assert owner.ensure("http://localhost:11434/v1", **deps) == "started"
    owner.close(stop_on_exit=False)
    owner.close()  # repeated cleanup cannot change an already chosen policy
    assert stopped == []


def test_managed_server_never_launches_after_close_or_cancelled_discovery(monkeypatch):
    owner = ManagedOllama()
    starts = []
    owner.close()
    assert owner.ensure("http://localhost:11434/v1", starter=lambda *args: starts.append(args)) == "stopped"
    assert starts == []
    closing = [False]

    def finder(path):
        closing[0] = True
        return "ollama.exe"

    assert ensure("http://localhost:11434/v1", is_running=lambda root: False, finder=finder,
                  starter=lambda *args: starts.append(args), cancelled=lambda: closing[0]) == "stopped"
    assert starts == []


@pytest.mark.parametrize("keep_running", [False, True])
def test_managed_server_registers_a_process_created_during_shutdown(monkeypatch, keep_running):
    entered, release, closed = threading.Event(), threading.Event(), threading.Event()
    stopped, result = [], []
    proc, owner = OwnedProcess(), ManagedOllama()
    monkeypatch.setattr(local_model, "_stop_process", stopped.append)

    def starter(*args):
        entered.set()
        assert release.wait(2)
        return proc

    def start_worker():
        result.append(owner.ensure("http://localhost:11434/v1", is_running=lambda root: False,
                                   finder=lambda path: "ollama.exe", starter=starter))

    def close_worker():
        owner.close(stop_on_exit=not keep_running)
        closed.set()

    starting = threading.Thread(target=start_worker)
    stopping = threading.Thread(target=close_worker)
    starting.start()
    try:
        assert entered.wait(2)
        stopping.start()
        assert owner._stopping.wait(2)  # published before waiting for the startup lock
        release.set()
        starting.join(2)
        stopping.join(2)
        assert not starting.is_alive() and not stopping.is_alive() and closed.is_set()
        assert result == ["stopped"]
        assert stopped == ([] if keep_running else [proc])
    finally:
        release.set()
        starting.join(2)
        if stopping.ident is not None:
            stopping.join(2)


def test_managed_server_cleans_up_failed_startup_without_stopping_other_processes(monkeypatch):
    stopped = []
    monkeypatch.setattr(local_model, "_stop_process", stopped.append)
    owner, proc = ManagedOllama(), OwnedProcess()
    _, deps = managed_deps(proc, ready=False)
    assert owner.ensure("http://localhost:11434/v1", wait_s=0.5, **deps) == "failed"
    owner.close()
    assert stopped == [proc]


def test_managed_server_calls_the_module_ensure_for_existing_test_adapters(monkeypatch):
    calls = []
    monkeypatch.setattr(local_model, "ensure", lambda *args, **kwargs: calls.append((args, kwargs)) or "running")
    assert ManagedOllama().ensure("http://localhost:11434/v1") == "running"
    assert calls[0][0][0] == "http://localhost:11434/v1"


def test_stopping_windows_server_targets_only_owned_pid_and_hides_taskkill(monkeypatch):
    monkeypatch.setattr(local_model, "sys", NS(platform="win32"))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    calls, proc = [], OwnedProcess()

    def taskkill(args, **kwargs):
        calls.append((args, kwargs))
        proc.alive = False
        return NS(returncode=0)

    monkeypatch.setattr(subprocess, "run", taskkill)
    local_model._stop_process(proc)
    args, kwargs = calls[0]
    assert args == ["taskkill", "/PID", "43210", "/T", "/F"]
    assert kwargs["creationflags"] == 0x08000000 and kwargs["capture_output"] is True
    assert kwargs["stdin"] == subprocess.DEVNULL and kwargs["timeout"] == 5
    assert "terminate" not in proc.actions
    calls.clear()
    local_model._stop_process(proc)
    assert calls == []  # a dead owned process must not trigger a new PID/name lookup


def test_stopping_server_falls_back_to_its_owned_handle_if_taskkill_fails(monkeypatch):
    monkeypatch.setattr(local_model, "sys", NS(platform="win32"))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: NS(returncode=1))
    proc = OwnedProcess()
    local_model._stop_process(proc)
    assert proc.actions == ["terminate", ("wait", 3)]


def test_stopping_unix_server_signals_only_its_new_process_group(monkeypatch):
    monkeypatch.setattr(local_model, "sys", NS(platform="linux"))
    calls, proc = [], OwnedProcess()

    def signal_group(pid, sig):
        calls.append((pid, sig))
        proc.alive = False

    monkeypatch.setattr(os, "killpg", signal_group, raising=False)
    local_model._stop_process(proc)
    assert calls == [(43210, local_model.signal.SIGTERM)]
    assert proc.actions == [("wait", 3)]


async def test_jarvis_starts_it_and_stops_resting_it(settings, monkeypatch):
    from conftest import FakeClient

    from jarvis.agent import local_model
    from jarvis.agent.llm import FallbackLLM, Provider
    from jarvis.app import App
    from jarvis.telemetry import Telemetry
    calls = []
    monkeypatch.setattr(local_model, "ensure", lambda *a, **k: calls.append(a) or "started")
    ollama = Provider("ollama", "qwen3:4b", FakeClient(), base_url="http://localhost:11434/v1")
    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([ollama]), out=lambda *a, **k: None)
    app.llm.resting[ollama.quota_key] = app.llm.clock() + 60          # it was down a moment ago
    app._start_ollama()
    assert calls == []                                                # tests turn it off ([ollama] start)
    settings.raw["ollama"]["start"] = True
    app._start_ollama()
    assert calls and calls[0][0] == "http://localhost:11434/v1" and ollama.quota_key not in app.llm.resting


def test_one_model_cache_however_jarvis_starts(monkeypatch, tmp_path):
    """4 Nov: started by three claps from a console with HF_HOME=D:\\hf-cache, Jarvis downloaded the emotion
    model again. [general] model_cache wins over whatever the console had."""
    from jarvis.config import Settings, use_model_cache
    monkeypatch.setenv("HF_HOME", "D:/somewhere-else")
    use_model_cache(Settings(raw={"general": {"model_cache": str(tmp_path / "hf")}}, languages={}))
    import os
    assert os.environ["HF_HOME"] == str(tmp_path / "hf")
    monkeypatch.setenv("HF_HOME", "left-alone")
    use_model_cache(Settings(raw={"general": {"model_cache": ""}}, languages={}))
    assert os.environ["HF_HOME"] == "left-alone"


def test_the_intent_model_and_the_stand_in_share_one_encoder(monkeypatch):
    import sys
    import types
    made = []
    fake = types.ModuleType("sentence_transformers")
    fake.SentenceTransformer = lambda name, device=None: made.append((name, device)) or object()
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake)
    from jarvis import encoders
    monkeypatch.setattr(encoders, "_loaded", {})
    a = encoders.sentence_encoder("intfloat/multilingual-e5-small", "cpu")
    b = encoders.sentence_encoder("intfloat/multilingual-e5-small", "cpu")
    assert a is b and made == [("intfloat/multilingual-e5-small", "cpu")]
