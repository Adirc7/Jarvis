"""Speech recognition when the computer is short of memory (8 Dec: Friday heard nothing, said nothing).

Loading the 3 GB Sinhala model failed with "mkl_malloc: failed to allocate memory"; Whisper was moved
to the CPU, which needs more of that memory, failed again and stayed there; only the console said why.
"""

import asyncio
import sys
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import FakeClient
from test_voice_pipeline import AUDIO, FakeWhisper

from jarvis.agent.llm import FallbackLLM, Provider
from jarvis.language import LanguageManager
from jarvis.said import said
from jarvis.voice import stt
from jarvis.voice.stt import SpeechMemoryError, Transcriber, short_of_memory

MKL = "mkl_malloc: failed to allocate memory"


@pytest.mark.parametrize("error, kind", [
    (RuntimeError(MKL), "host"),
    (MemoryError(), "host"),
    (RuntimeError("OpenBLAS error: Memory allocation still failed after 10 retries"), "host"),
    (OSError("The paging file is too small for this operation to complete"), "host"),
    (RuntimeError("bad allocation"), "host"),
    (RuntimeError("CUDA failed with error out of memory"), "gpu"),
    (RuntimeError("cuBLAS failed with status CUBLAS_STATUS_ALLOC_FAILED"), "gpu"),
    (RuntimeError("CUDA failed with error unknown error"), None),
    (RuntimeError("cublas64_12.dll is missing"), None),
    (RuntimeError("bad audio"), None),
])
def test_the_computer_s_memory_is_told_from_the_graphics_card_s(error, kind):
    assert short_of_memory(error) == kind


def test_whisper_stays_put_when_the_computer_is_short_of_memory_and_tries_again_next_time(settings):
    loads, cpu = [], []

    def loader(name):
        loads.append(name)
        if len(loads) == 1:
            raise RuntimeError(MKL)
        return FakeWhisper(texts={"en": "hello"})

    t = Transcriber(settings, LanguageManager(settings.languages, "en"), loader=loader,
                    cpu_loader=lambda n: cpu.append(n) or FakeWhisper(texts={"en": "on the cpu"}))
    with pytest.raises(SpeechMemoryError, match="short of memory"):
        t.transcribe(AUDIO)
    assert cpu == [] and not t.on_cpu                  # the CPU copy would need more of the same memory
    assert t.transcribe(AUDIO).text == "hello"         # memory freed: the same loader, nothing kept from before


def test_a_memory_error_while_transcribing_isnt_a_reason_to_move_to_the_cpu(settings):
    class Starved(FakeWhisper):
        def transcribe(self, audio, language=None, **kwargs):
            raise RuntimeError("bad allocation")

    cpu = []
    t = Transcriber(settings, LanguageManager(settings.languages, "en"), loader=lambda n: Starved(),
                    cpu_loader=lambda n: cpu.append(n) or FakeWhisper())
    with pytest.raises(SpeechMemoryError):
        t.transcribe(AUDIO)
    assert cpu == [] and not t.on_cpu


def test_the_graphics_card_s_own_memory_running_out_still_moves_whisper_to_the_cpu(settings, capsys):
    class FullCard(FakeWhisper):
        def transcribe(self, audio, language=None, **kwargs):
            raise RuntimeError("CUDA failed with error out of memory")

    t = Transcriber(settings, LanguageManager(settings.languages, "en"), loader=lambda n: FullCard(),
                    cpu_loader=lambda n: FakeWhisper(texts={"en": "still here"}))
    assert t.transcribe(AUDIO).text == "still here" and t.on_cpu
    assert "loading Whisper on the CPU instead" in capsys.readouterr().out


def test_a_cpu_copy_short_of_memory_too_is_reported_as_such(settings):
    class Broken(FakeWhisper):
        def transcribe(self, audio, language=None, **kwargs):
            raise RuntimeError("CUDA failed with error unknown error")

    def cpu_loader(name):
        raise RuntimeError(MKL)

    t = Transcriber(settings, LanguageManager(settings.languages, "en"), loader=lambda n: Broken(),
                    cpu_loader=cpu_loader)
    with pytest.raises(SpeechMemoryError):
        t.transcribe(AUDIO)


@pytest.mark.parametrize("cuda_error, devices, raises", [
    (RuntimeError(MKL), ["cuda"], True),                                   # no CPU try: it needs more
    (RuntimeError("CUDA failed with error out of memory"), ["cuda", "cpu"], False),
    (RuntimeError("cudnn_ops64_9.dll not found"), ["cuda", "cpu"], False),
])
def test_load_whisper_tries_the_cpu_only_when_the_computer_has_memory_to_spare(monkeypatch, cuda_error,
                                                                               devices, raises):
    tried = []

    class WhisperModel:
        def __init__(self, name, device, compute_type):
            tried.append(device)
            if device == "cuda":
                raise cuda_error

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=WhisperModel))
    monkeypatch.setattr(stt, "cuda_device_count", lambda: 1)
    if raises:
        with pytest.raises(SpeechMemoryError, match="whisper-si-large-v3"):
            stt.load_whisper("models/whisper-si-large-v3")
    else:
        assert isinstance(stt.load_whisper("small"), WhisperModel)
    assert tried == devices


def test_jarvis_still_starts_when_a_speech_model_wont_fit(settings, capsys):
    def loader(name):
        raise RuntimeError(MKL)

    Transcriber(settings, LanguageManager(settings.languages, "en"), loader=loader).warm_up()
    assert "Not enough free memory" in capsys.readouterr().out


def test_after_a_switch_a_model_that_wont_fit_is_handed_back(settings):
    lm = LanguageManager(settings.languages, "si")
    starved = Transcriber(settings, lm, loader=lambda n: (_ for _ in ()).throw(RuntimeError(MKL)))
    assert isinstance(starved.prepare(lm.current), SpeechMemoryError)
    assert Transcriber(settings, lm, loader=lambda n: FakeWhisper()).prepare(lm.current) is None


@pytest.fixture
def friday_folder(tmp_path, monkeypatch):
    """Friday's own model folder, there (in a temporary project) so Transcriber uses it."""
    from jarvis.language import LanguageManager as LM

    monkeypatch.setattr(stt, "PROJECT_ROOT", tmp_path)

    def make(settings):
        folder = LM(settings.languages, "si").current.stt_model
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        return str(tmp_path / folder)
    return make


def test_back_in_english_friday_s_model_is_let_go(settings, friday_folder, capsys):
    """11 Dec: Friday's model (2 GB, counted even on the graphics card) stayed loaded after a switch back to
    English, and then Whisper small couldn't load: every question was 'short of memory'."""
    friday = friday_folder(settings)
    lm = LanguageManager(settings.languages, "en")
    loads = []
    t = Transcriber(settings, lm, loader=lambda n: loads.append(n) or FakeWhisper(texts={"en": "hi"}))
    t.warm_up()                                            # Whisper small
    lm.set("si", "test")
    assert t.prepare(lm.current) is None and friday in t._models
    lm.set("en", "test")
    assert t.prepare(lm.current) is None
    assert friday not in t._models and settings.get("stt.model") in t._models
    assert "Let go of" in capsys.readouterr().out
    lm.set("si", "test")                                   # and back to Friday: loaded again
    t.prepare(lm.current)
    assert loads.count(friday) == 2


def test_a_model_that_wont_fit_gets_the_room_of_the_ones_not_in_use(settings, friday_folder):
    friday = friday_folder(settings)
    lm = LanguageManager(settings.languages, "si")
    small = settings.get("stt.model")
    loaded = {}

    def loader(name):
        if name == small and friday in loaded and not loaded[friday]["released"]:
            raise RuntimeError(MKL)                        # only fits once Friday's model is gone
        loaded[name] = {"released": False}
        return FakeWhisper(texts={"en": "hello"})

    t = Transcriber(settings, lm, loader=loader)
    t.model(lm.current)                                    # Friday's model loaded while in Sinhala
    lm.set("en", "test")                                   # (switched without prepare, e.g. mid-request)
    original = t.release_unused

    def release(keep):
        gone = original(keep)
        for name in gone:
            loaded[name]["released"] = True
        return gone

    t.release_unused = release
    assert t.transcribe(AUDIO).text == "hello"
    assert friday not in t._models


def test_with_no_room_for_language_detection_friday_still_hears_sinhala(settings, friday_folder, capsys):
    friday = friday_folder(settings)
    lm = LanguageManager(settings.languages, "si")
    small = settings.get("stt.model")
    loads = []

    def loader(name):
        loads.append(name)
        if name == small:
            raise RuntimeError(MKL)
        return FakeWhisper(texts={"si": "ආයුබෝවන්"})

    t = Transcriber(settings, lm, loader=loader)
    result = t.transcribe(AUDIO)
    assert result.text == "ආයුබෝවන්" and result.language == "si" and result.detected is None
    assert "listening in Sinhala only" in capsys.readouterr().out
    t.transcribe(AUDIO)                                    # within the minute: no second try
    assert loads.count(small) == 1 and loads.count(friday) == 1
    t._no_detection_until = 0.0                            # a minute later: tried again
    t.transcribe(AUDIO)
    assert loads.count(small) == 2


def test_in_english_whisper_small_is_still_required(settings):
    t = Transcriber(settings, LanguageManager(settings.languages, "en"),
                    loader=lambda n: (_ for _ in ()).throw(RuntimeError(MKL)))
    with pytest.raises(SpeechMemoryError):
        t.transcribe(AUDIO)


def make_app(settings, lines):
    from jarvis.app import App
    from jarvis.telemetry import Telemetry

    return App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("f", "m", FakeClient(["Hi."]))]),
               out=lambda *a, **k: lines.append(" ".join(str(x) for x in a)))


async def test_friday_says_why_she_didnt_hear_instead_of_going_quiet(settings):
    lines = []
    app = make_app(settings, lines)
    app.lang.set("si", "test")

    def loader(name):
        raise RuntimeError(MKL)

    app.transcriber = Transcriber(settings, app.lang, loader=loader)
    await app.voice_turn(np.zeros(16000, np.float32), 1.0)
    assert any("[speech recognition failed]" in line for line in lines)
    assert any(said("stt_no_memory", "si") in line for line in lines)


async def test_other_speech_failures_stay_as_they_were(settings):
    lines = []
    app = make_app(settings, lines)

    class Broken(FakeWhisper):
        def transcribe(self, audio, language=None, **kwargs):
            raise RuntimeError("bad audio")

    app.transcriber = Transcriber(settings, app.lang, loader=lambda n: Broken())
    await app.voice_turn(np.zeros(16000, np.float32), 1.0)
    assert not any(said("stt_no_memory", "en") in line for line in lines)


@pytest.mark.parametrize("ready, warned", [
    (SpeechMemoryError("models/whisper-si-large-v3", RuntimeError(MKL)), True),
    (None, False),
    (RuntimeError("CUDA failed with error unknown error"), False),   # the real request reports that
])
async def test_switching_to_friday_warns_at_once_when_her_model_wont_fit(settings, ready, warned):
    lines = []
    app = make_app(settings, lines)
    app.bus.bind()
    asked = []
    app.transcriber = SimpleNamespace(prepare=lambda lang: asked.append(lang.code) or ready)
    app.lang.set("si", "test")
    line = said("stt_no_memory_switch", "si")
    for _ in range(200):
        await asyncio.sleep(0.01)
        if asked and not app._memory_warnings and (not warned or any(line in x for x in lines)):
            break
    assert asked == ["si"]
    assert any(line in x for x in lines) is warned


async def test_the_warning_isnt_said_once_friday_has_gone(settings):
    lines = []
    app = make_app(settings, lines)
    app.bus.bind()
    app.transcriber = SimpleNamespace(prepare=lambda lang: SpeechMemoryError("si", RuntimeError(MKL)))
    async with app._turn_lock:                 # the switch's own turn is still talking...
        app.lang.set("si", "test")
        for _ in range(200):
            await asyncio.sleep(0.01)
            if app._memory_warnings:
                break
        app.lang.set("en", "test")             # ...and in it, back to Jarvis
    for _ in range(200):
        await asyncio.sleep(0.01)
        if not app._memory_warnings:
            break
    assert not any(said("stt_no_memory_switch", "si") in x for x in lines)
