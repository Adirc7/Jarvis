"""Text-to-speech engines, one per language, behind a single interface.

    engine.synthesize(text) -> mono float32 numpy array at engine.sample_rate

Engines (all free, all local):
  kokoro  Kokoro-82M via kokoro-onnx. Best English quality; British voices
          bm_george, bm_lewis, bm_daniel, bm_fable. Apache-2.0. Runs on the
          NVIDIA GPU when there is one ([tts] device), else the CPU.
  piper   Piper ONNX voices. Fast on CPU, many languages, including the
          community Sinhala voice si_LK-dilu-medium.
  mms     Meta MMS-TTS through transformers (Tamil and 1,000+ other
          languages). Needs the "mms" extra (transformers + torch).

Engines load lazily: a language's model is only read from disk the first time
Jarvis speaks that language.
"""

from __future__ import annotations

import gc
import threading
from pathlib import Path
from typing import Protocol

import numpy as np

from ..config import Language, Settings
from .effects import VoiceStyle


class TTSEngine(Protocol):
    sample_rate: int

    def synthesize(self, text: str, speed_factor: float = 1.0) -> np.ndarray: ...


# Lighter on graphics memory (22 Oct: "Memory allocation failure", then CUDA
# error 999, after one turn): no exhaustive search for the fastest convolution
# (it allocates big trial buffers), no maximum workspace, and memory grown
# only as asked. The 6 GB card also holds Whisper.
CUDA_MEMORY_SAVER = {
    "cudnn_conv_algo_search": "HEURISTIC",
    "cudnn_conv_use_max_workspace": "0",
    "arena_extend_strategy": "kSameAsRequested",
}


def kokoro_session(model_path: Path, device: str = "auto", memory_saver: bool = True):
    """An onnxruntime session for Kokoro, on the NVIDIA GPU when there is one.

    device: "auto" (the GPU if there's an NVIDIA card and the GPU build of
    onnxruntime), "cuda" or "cpu". On the laptop the GPU is about 4x faster
    (179 vs 770 ms for a 42-character sentence). If the GPU fails while
    running, KokoroTTS rebuilds the voice on the CPU (see synthesize).
    """
    import onnxruntime as rt

    providers = ["CPUExecutionProvider"]
    if device != "cpu" and "CUDAExecutionProvider" in rt.get_available_providers():
        from ..gpu import cuda_device_count, prepare_cuda

        if device == "cuda" or cuda_device_count() > 0:
            prepare_cuda()                       # cuDNN finds its helper DLLs (gpu.py)
            preload = getattr(rt, "preload_dlls", None)
            if preload is not None:
                try:
                    preload()
                except Exception:
                    pass
            cuda = ("CUDAExecutionProvider", dict(CUDA_MEMORY_SAVER)) if memory_saver else "CUDAExecutionProvider"
            providers = [cuda, "CPUExecutionProvider"]
    opts = rt.SessionOptions()
    opts.log_severity_level = 3                  # errors only
    return rt.InferenceSession(str(model_path), opts, providers=providers)


class KokoroTTS:
    """One Kokoro voice for one language. Every language that uses Kokoro
    (English as Jarvis, Sinhala as Friday) shares one loaded model, and one
    lock: eSpeak, which makes the pronunciation, isn't thread-safe.

    The model is held only in `_shared`, never by a voice, so that when the
    GPU fails its copy can really be let go before the CPU copy is loaded
    (6 Dec: loading the CPU copy beside it ran out of memory, "bad
    allocation", and the voice was gone for the rest of the session)."""

    _shared: dict[tuple[str, str, str], object] = {}
    _gpu_error: dict[tuple[str, str, str], str] = {}     # why a model left the GPU
    _lock = threading.Lock()

    def __init__(self, model_path: Path, voices_path: Path, voice: str, lang: str = "en-gb", speed: float = 1.0,
                 device: str = "auto", memory_saver: bool = True):
        if not model_path.is_file() or not voices_path.is_file():
            raise FileNotFoundError(
                f"Kokoro files missing ({model_path.name}, {voices_path.name}). "
                "Run: uv run python scripts/download_models.py"
            )
        self._paths = (model_path, voices_path)
        self._key = (str(model_path), str(voices_path), device)
        self._device, self._memory_saver = device, memory_saver
        with KokoroTTS._lock:
            voices = self._load().get_voices()
        if voice not in voices:
            raise ValueError(f"Kokoro has no voice '{voice}'")
        self.voice, self.lang, self.speed = voice, lang or "en-us", speed
        self.sample_rate = 24000

    @property
    def _kokoro(self):
        return KokoroTTS._shared.get(self._key)

    @property
    def fell_back(self) -> str | None:
        """Why the voice moved from the GPU to the CPU, if it did."""
        return KokoroTTS._gpu_error.get(self._key)

    @property
    def device(self) -> str:
        """Where it really runs ("cuda" or "cpu"); after a CUDA failure, "cpu"."""
        kokoro = self._kokoro
        return "cuda" if kokoro is not None and "CUDAExecutionProvider" in kokoro.sess.get_providers() else "cpu"

    def synthesize(self, text: str, speed_factor: float = 1.0) -> np.ndarray:
        with KokoroTTS._lock:
            gpu_error = None
            try:
                audio, sr = self._create(text, speed_factor)
            except Exception as exc:
                if self.device != "cuda":
                    raise
                gpu_error = f"{type(exc).__name__}: {exc}"[:300]
            if gpu_error is not None:
                # Out here, not in the except: the error's traceback holds the
                # GPU model, and it has to be gone before the CPU copy loads.
                self._move_to_cpu(gpu_error)
                audio, sr = self._create(text, speed_factor)
        self.sample_rate = sr
        return np.asarray(audio, dtype=np.float32)

    def _create(self, text: str, speed_factor: float):
        return self._load().create(text, voice=self.voice, speed=self.speed * speed_factor, lang=self.lang)

    def _load(self):
        """The shared model, loaded if it isn't (lock held). Once the GPU has
        failed it loads on the CPU, so a CPU load that ran out of memory is
        simply tried again with the next sentence."""
        from kokoro_onnx import Kokoro

        kokoro = KokoroTTS._shared.get(self._key)
        if kokoro is None:
            device = "cpu" if self._key in KokoroTTS._gpu_error else self._device
            model_path, voices_path = self._paths
            kokoro = Kokoro.from_session(kokoro_session(model_path, device, self._memory_saver), str(voices_path))
            KokoroTTS._shared[self._key] = kokoro
        return kokoro

    def _move_to_cpu(self, reason: str) -> None:
        """The GPU failed: let its copy go, then load one on the CPU (lock held)."""
        KokoroTTS._gpu_error[self._key] = reason
        KokoroTTS._shared.pop(self._key, None)
        gc.collect()                                 # free the GPU session now, not whenever
        self._load()


class PiperTTS:
    def __init__(self, onnx_path: Path, speed: float = 1.0):
        from piper import PiperVoice
        from piper.config import SynthesisConfig

        if not onnx_path.is_file():
            raise FileNotFoundError(
                f"Piper voice missing: {onnx_path}. Run: uv run python scripts/download_models.py"
            )
        self._voice = PiperVoice.load(onnx_path)
        self._config_cls = SynthesisConfig
        self.speed = speed or 1.0
        self.sample_rate = self._voice.config.sample_rate

    def synthesize(self, text: str, speed_factor: float = 1.0) -> np.ndarray:
        config = self._config_cls(length_scale=1.0 / (self.speed * speed_factor))
        parts = []
        for chunk in self._voice.synthesize(text, syn_config=config):
            self.sample_rate = chunk.sample_rate
            parts.append(chunk.audio_float_array)
        return np.concatenate(parts).astype(np.float32) if parts else np.zeros(0, np.float32)


class MmsTTS:
    def __init__(self, model_id: str, speed: float = 1.0):
        try:
            import torch
            from transformers import AutoTokenizer, VitsModel
        except ImportError as exc:
            raise ImportError("MMS voices need the 'mms' extra: uv sync --extra mms") from exc
        self._torch = torch
        self._model = VitsModel.from_pretrained(model_id)
        self._tokenizer = AutoTokenizer.from_pretrained(model_id)
        self.speed = speed or 1.0
        self.sample_rate = self._model.config.sampling_rate

    def synthesize(self, text: str, speed_factor: float = 1.0) -> np.ndarray:
        self._model.speaking_rate = self.speed * speed_factor
        inputs = self._tokenizer(text, return_tensors="pt")
        with self._torch.no_grad():
            wave = self._model(**inputs).waveform
        return wave.squeeze().cpu().numpy().astype(np.float32)


def build_engine(lang: Language, settings: Settings) -> TTSEngine:
    speed = float(settings.get("tts.speed", 1.0))
    if lang.tts_engine == "kokoro":
        return KokoroTTS(
            settings.path("tts.kokoro_model", "models/kokoro-v1.0.onnx"),
            settings.path("tts.kokoro_voices", "models/voices-v1.0.bin"),
            voice=lang.tts_voice, lang=lang.tts_lang or "en-us", speed=speed,
            device=str(settings.get("tts.device", "auto")),
            memory_saver=bool(settings.get("tts.cuda_memory_saver", True)),
        )
    if lang.tts_engine == "piper":
        return PiperTTS(settings.path("tts.piper_dir", "models/piper") / f"{lang.tts_voice}.onnx", speed=speed)
    if lang.tts_engine == "mms":
        return MmsTTS(lang.tts_voice, speed=speed)
    raise ValueError(f"unknown tts_engine '{lang.tts_engine}' for {lang.name}")


class TTSRouter:
    """Picks the engine for the active language and applies the voice style.

    `render` is blocking (model inference); call it from a worker thread.
    """

    def __init__(self, settings: Settings, style: VoiceStyle | None = None, factory=build_engine):
        self._settings = settings
        self._factory = factory
        self._engines: dict[str, TTSEngine] = {}
        self._lock = threading.Lock()
        self.style = style or VoiceStyle.from_dict(settings.get("voice_style", {}))

    def engine(self, lang: Language) -> TTSEngine:
        with self._lock:
            if lang.code not in self._engines:
                self._engines[lang.code] = self._factory(lang, self._settings)
            return self._engines[lang.code]

    def render(self, text: str, lang: Language, speed_factor: float = 1.0) -> tuple[np.ndarray, int]:
        engine = self.engine(lang)
        audio = engine.synthesize(text, speed_factor=speed_factor)
        sr = engine.sample_rate
        return self.style.process(audio, sr), sr
