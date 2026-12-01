"""Explicit startup controls for local, keyless hardware checks."""

import sys
from pathlib import Path

import jarvis.__main__ as jarvis_main

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts.smoke_test as smoke_test


class _App:
    def __init__(self, settings, telemetry):
        self.settings = settings
        self.telemetry = telemetry
        self.runs = []

    async def run(self, **kwargs):
        self.runs.append(kwargs)


def test_safe_startup_never_reads_env_opens_a_window_or_manages_ollama(settings, monkeypatch):
    loaded = []
    opened = []
    made = []

    def load_settings(**kwargs):
        loaded.append(kwargs)
        return settings

    def app_factory(config, telemetry):
        app = _App(config, telemetry)
        made.append(app)
        return app

    monkeypatch.setattr(jarvis_main, "load_settings", load_settings)
    monkeypatch.setattr(jarvis_main, "open_running_window", lambda _settings: opened.append(True) or False)
    monkeypatch.setattr(jarvis_main.Telemetry, "for_session", lambda _path: object())
    monkeypatch.setattr(jarvis_main, "App", app_factory)

    result = jarvis_main.main(["--no-env", "--no-open-window", "--no-ollama", "--no-hotkey"])

    assert result == 0 and loaded == [{"load_env": False}] and opened == []
    assert settings.get("window.open_on_start") is False
    assert settings.get("ollama.start") is False and settings.get("ollama.stop_on_exit") is False
    assert made[0].runs == [{"enable_hotkey": False, "voice": False}]


def test_normal_startup_keeps_env_and_existing_window_behaviour(settings, monkeypatch):
    loaded = []
    opened = []
    monkeypatch.setattr(jarvis_main, "load_settings",
                        lambda **kwargs: loaded.append(kwargs) or settings)
    monkeypatch.setattr(jarvis_main, "open_running_window",
                        lambda _settings: opened.append(True) or True)

    assert jarvis_main.main([]) == 0
    assert loaded == [{}] and opened == [True]


def test_smoke_test_no_env_flag_is_forwarded_without_hardware(settings, tmp_path, monkeypatch):
    loaded = []
    settings.raw.setdefault("telemetry", {})["dir"] = str(tmp_path)
    monkeypatch.setattr(smoke_test, "load_settings",
                        lambda **kwargs: loaded.append(kwargs) or settings)
    monkeypatch.setattr(smoke_test, "check_environment", lambda _report: None)
    monkeypatch.setattr(smoke_test, "check_gpu", lambda _report: 0)
    monkeypatch.setattr(smoke_test, "load_whisper", lambda *_args, **_kwargs: None)

    result = smoke_test.main([
        "--no-env", "--no-mic", "--no-camera", "--no-llm", "--no-voice",
    ])

    assert result == 0 and loaded == [{"load_env": False}]


def test_smoke_whisper_runtime_failure_retries_on_cpu(settings, monkeypatch):
    cuda_model, cpu_model, audio = object(), object(), object()
    loads = []

    def load(_settings, _name, cuda_devices, _report):
        loads.append(cuda_devices)
        return cuda_model if cuda_devices else cpu_model

    def check(model, heard, _settings, _report, _telemetry):
        if model is cuda_model:
            raise RuntimeError("cublas64_12.dll is missing")
        assert model is cpu_model and heard is audio
        return "cpu transcript audio"

    monkeypatch.setattr(smoke_test, "load_whisper", load)
    monkeypatch.setattr(smoke_test, "check_whisper", check)
    report = smoke_test.Report()

    model, checked = smoke_test.run_whisper_check(
        settings, "small", 1, audio, report, smoke_test.Telemetry.disabled())

    assert model is cpu_model and checked == "cpu transcript audio" and loads == [1, 0]
    assert any(row["check"] == "whisper runtime (cuda)" and row["status"] == "WARN"
               for row in report.rows)


def test_smoke_whisper_cpu_failure_is_reported_without_crashing(settings, monkeypatch):
    audio = object()
    monkeypatch.setattr(smoke_test, "load_whisper", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(smoke_test, "check_whisper",
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("CPU failed")))
    report = smoke_test.Report()

    model, checked = smoke_test.run_whisper_check(
        settings, "small", 1, audio, report, smoke_test.Telemetry.disabled())

    assert model is None and checked is audio
    assert [row["check"] for row in report.rows] == ["whisper runtime (cuda)", "whisper runtime (cpu)"]
    assert report.rows[-1]["status"] == "FAIL"
