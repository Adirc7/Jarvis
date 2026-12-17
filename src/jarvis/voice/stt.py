"""Speech-to-text with faster-whisper, aware of the active language.

For every utterance:
  1. (optional) detect the spoken language with the default multilingual model;
  2. if Whisper confidently heard a *different* Jarvis language, transcribe in
     that one (so "switch to English" works while in Sinhala mode);
  3. otherwise transcribe in the active language, with that language's model
     (a fine-tuned Sinhala model, for example).
"""

from __future__ import annotations

import gc
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

from ..config import PROJECT_ROOT, Language, Settings
from ..gpu import cuda_device_count
from ..language import LanguageManager
from ..telemetry import Telemetry
from .clarity import compression_ratio, unclear_reason


@dataclass(frozen=True)
class TranscriptResult:
    text: str
    language: str                 # Jarvis language code the text was transcribed in
    detected: str | None          # Whisper's guess (Whisper code)
    detected_probability: float | None
    retranscribed: bool           # True if step 2 above kicked in
    ms: float
    avg_logprob: float | None = None   # Whisper's confidence per token (0 = sure, -1 = guessing)
    unclear: str | None = None         # why the text looks like nonsense (voice/clarity.py)


def among_ours(detected: str | None, prob: float | None, all_probs, ours: set[str]) -> tuple[str | None, float | None]:
    """Whisper's guess when it isn't one of Jarvis's languages: the likeliest of ours, and its share of them.

    Whisper small hears Sinhala as Malayalam, Hindi, Bengali... (3 Nov: 21 of 31 turns in one session
    weren't "en"; 3 were "si", at 13-50%), so a Sinhala question was written out as English nonsense.
    Only Jarvis's own languages are possible here, so a guess outside them is mapped back to them.
    """
    if not all_probs or detected in ours:
        return detected, prob
    probs = {code: float(p) for code, p in all_probs if code in ours}
    total = sum(probs.values())
    if total <= 0:
        return detected, prob
    best = max(probs, key=probs.get)
    return best, probs[best] / total


def _mean_logprob(segments: list[Any]) -> float | None:
    """Average log-probability over all segments, weighted by their token counts."""
    pairs = [(s.avg_logprob, len(getattr(s, "tokens", None) or [0])) for s in segments
             if getattr(s, "avg_logprob", None) is not None]
    total = sum(n for _, n in pairs)
    return sum(lp * n for lp, n in pairs) / total if total else None


DETECTION_RETRY_S = 60.0     # after language detection's model didn't fit, try it again this much later


class SpeechMemoryError(RuntimeError):
    """The computer itself is short of memory for a speech model.

    8 Dec: Friday heard nothing. Loading the 3 GB Sinhala model gave "mkl_malloc: failed to allocate
    memory", Whisper was then moved to the CPU, which needs more of the same memory, failed again, and
    stayed on the CPU for the session. Now nothing moves: the model isn't kept, the next request tries
    again, and the app says why it didn't hear (said.py, "stt_no_memory").
    """

    def __init__(self, model: str, cause: BaseException):
        self.model = model
        self.cause = cause
        which = f"the speech model {Path(model).name}" if model else "speech recognition"
        super().__init__(f"the computer is short of memory for {which} ({type(cause).__name__}: {str(cause)[:160]})")


# The graphics card's own memory: the CPU can still take over. The computer's memory: it can't.
_GPU_MEMORY = re.compile(r"(cuda|cublas|cudnn).*(out of memory|alloc)|cudaErrorMemoryAllocation", re.I | re.S)
_HOST_MEMORY = re.compile(r"mkl_malloc|bad[ _]?alloc|failed to allocate|memory allocation|not enough memory"
                          r"|paging file is too small|out of memory|cannot allocate memory", re.I)


def short_of_memory(exc: BaseException) -> str | None:
    """'gpu' when the graphics card's memory ran out, 'host' when the computer's did, else None."""
    if isinstance(exc, (SpeechMemoryError, MemoryError)):
        return "host"
    text = f"{type(exc).__name__}: {exc}"
    if _GPU_MEMORY.search(text):
        return "gpu"
    return "host" if _HOST_MEMORY.search(text) else None


def load_whisper(name: str, device: str = "cuda", compute_type: str = "int8_float16"):
    """Load a model on the GPU if possible, else fall back to CPU int8.

    Not when the computer itself is short of memory: a load onto the graphics card reads the model
    through ordinary memory first, and the CPU copy needs as much again and keeps it (SpeechMemoryError).
    """
    from faster_whisper import WhisperModel

    if device == "cuda" and cuda_device_count() > 0:
        try:
            return WhisperModel(name, device="cuda", compute_type=compute_type)
        except Exception as exc:   # missing cuDNN, out of VRAM, ...
            if short_of_memory(exc) == "host":
                raise SpeechMemoryError(name, exc) from exc
            print(f"[stt] CUDA load failed ({exc}); using CPU")
    try:
        return WhisperModel(name, device="cpu", compute_type="int8")
    except Exception as exc:
        if short_of_memory(exc):
            raise SpeechMemoryError(name, exc) from exc
        raise


class Transcriber:
    def __init__(
        self,
        settings: Settings,
        languages: LanguageManager,
        telemetry: Telemetry | None = None,
        loader: Callable[[str], Any] | None = None,
        cpu_loader: Callable[[str], Any] | None = None,
    ):
        self._settings = settings
        self._lm = languages
        self._tel = telemetry or Telemetry.disabled()
        device = settings.get("stt.device", "cuda")
        compute = settings.get("stt.compute_type", "int8_float16")
        self._loader = loader or (lambda name: load_whisper(name, device, compute))
        # If the graphics card fails mid-session (CUDA error 999), Whisper
        # moves to the CPU: slower, but Jarvis keeps hearing you.
        self._cpu_loader = cpu_loader or (None if loader else (lambda name: load_whisper(name, "cpu")))
        self.on_cpu = False
        self._models: dict[str, Any] = {}
        self._missing: set[str] = set()          # languages whose own model folder isn't there
        self._no_detection_until = 0.0           # after language detection's model didn't fit (_detector)

    def _model_name(self, lang: Language | None) -> str:
        default = self._settings.get("stt.model", "small")
        if lang is None or lang.stt_model in ("", "default"):
            return default
        # A local folder (converted fine-tune) or a model name faster-whisper knows.
        path = Path(lang.stt_model)
        local = path.is_absolute() or lang.stt_model.startswith(("models/", "models\\", "./"))
        path = path if path.is_absolute() else PROJECT_ROOT / path
        if path.exists():
            return str(path)
        if local:          # not downloaded on this computer (docs/LANGUAGES.md): the default, not a failed download
            if lang.code not in self._missing:
                self._missing.add(lang.code)
                self._tel.log("stt_model_missing", language=lang.code, path=str(path))
                print(f"[stt] {lang.name}'s speech model isn't at {path}; using Whisper {default} "
                      "(docs/LANGUAGES.md says how to get it).")
            return default
        return lang.stt_model

    def model(self, lang: Language | None = None):
        name = self._model_name(lang)
        if name not in self._models:
            with self._tel.span("stt_load", model=name):
                try:
                    self._models[name] = self._load(name)
                except SpeechMemoryError:
                    if not self.release_unused(self._needed(name)):
                        raise
                    print(f"[stt] Let go of other speech models to make room for {Path(name).name}; trying again.")
                    self._models[name] = self._load(name)       # once more; a second failure is reported
        return self._models[name]

    def _load(self, name: str):
        try:
            return self._loader(name)
        except SpeechMemoryError:
            raise
        except Exception as exc:
            if short_of_memory(exc) == "host":
                raise SpeechMemoryError(name, exc) from exc
            raise

    def _needed(self, also: str | None = None) -> set[str]:
        """The models the current language uses: its own, and language detection's."""
        names = {self._model_name(self._lm.current)}
        if self._detects_language():
            names.add(self._model_name(None))
        if also:
            names.add(also)
        return names

    def release_unused(self, keep: set[str]) -> list[str]:
        """Let go of the speech models not in `keep`. Friday's model holds about 2 GB of the computer's
        memory even while it sits on the graphics card (Windows counts that too), so after a switch back
        to English it shouldn't stay loaded (11 Dec: then even Whisper small couldn't load)."""
        gone = [name for name in self._models if name not in keep]
        for name in gone:
            del self._models[name]
        if gone:
            gc.collect()
            self._tel.log("stt_released", models=[Path(name).name for name in gone])
            print(f"[stt] Let go of {', '.join(Path(name).name for name in gone)}: not needed in "
                  f"{self._lm.current.name}.")
        return gone

    def _no_memory(self, exc: BaseException, model: str = "", when: str = "request") -> SpeechMemoryError:
        """The error to report for `exc`, once whatever the failed load left behind is let go."""
        gc.collect()
        err = exc if isinstance(exc, SpeechMemoryError) else SpeechMemoryError(model, exc)
        self._tel.log("stt_no_memory", model=Path(err.model).name, when=when,
                      error=f"{type(err.cause).__name__}: {err.cause}"[:200])
        return err

    def prepare(self, lang: Language) -> Exception | None:
        """Load and run once the model for `lang`, after a switch to it (a 3 GB Sinhala model takes seconds).

        Returns what went wrong, or None. A SpeechMemoryError is worth saying at once, before the user
        talks to a Friday who can't hear (app.py, _speech_model_ready); the rest the real request reports.
        """
        silence = np.zeros(16000, np.float32)
        self.release_unused(self._needed(self._model_name(lang)))    # the last language's model, if it had one
        try:
            segments, _ = self.model(lang).transcribe(silence, language=lang.whisper_code, beam_size=1,
                                                      vad_filter=False, max_new_tokens=4, without_timestamps=True)
            for _ in segments:
                pass
        except Exception as exc:  # noqa: BLE001 - the real request reports its own error
            self._tel.log("stt_prepare_failed", model=self._model_name(lang), error=f"{type(exc).__name__}: {exc}"[:200])
            if short_of_memory(exc) == "host":
                return self._no_memory(exc, self._model_name(lang), "switch")
            return exc
        return None

    def _detects_language(self) -> bool:
        return bool(self._settings.get("stt.detect_language", True)) and len(self._lm.languages) > 1

    def warm_up(self) -> None:
        """Load the models and run each once, before the first request.

        Loading alone isn't enough: the first pass on the GPU sets up its
        kernels, and the voice-activity filter loads its own small model on
        first use, so a cold first request is much slower than the rest.
        A failure here is only logged; the real request will report it.
        """
        silence = np.zeros(16000, np.float32)                  # one second
        vad_options = (True, False) if self._settings.get("stt.vad_filter", True) else (False,)
        warmed: set[str] = set()
        for lang in (None, self._lm.current):
            name = self._model_name(lang)
            try:
                model = self.model(lang)
            except SpeechMemoryError as exc:     # Jarvis still starts; the first request tries again
                self._no_memory(exc, name, "start")
                print(f"[stt] Not enough free memory to load {Path(name).name} now; "
                      "it will be tried again when you speak. Closing other apps helps.")
                continue
            if name in warmed:
                continue
            warmed.add(name)
            with self._tel.span("stt_warm", model=name) as info:
                try:
                    if lang is None and self._detects_language():
                        model.detect_language(silence)
                    for vad in vad_options:     # with VAD: loads it; without: runs the encoder and decoder
                        segments, _ = model.transcribe(
                            silence, language=self._lm.current.whisper_code, beam_size=1,
                            vad_filter=vad, max_new_tokens=4, without_timestamps=True,
                        )
                        for _ in segments:                     # transcription is lazy until read
                            pass
                except Exception as exc:
                    info["error"] = f"{type(exc).__name__}: {exc}"[:200]

    def transcribe(self, audio: np.ndarray) -> TranscriptResult:
        try:
            return self._transcribe(audio)
        except Exception as exc:
            if short_of_memory(exc) == "host":      # the CPU would need more of it: stay, and say so
                self._raise_no_memory(exc)
            if self.on_cpu or self._cpu_loader is None:
                raise
            self._tel.log("stt_fallback_cpu", error=f"{type(exc).__name__}: {exc}"[:300])
            # Not "on the graphics card": a model that failed to load there may already be on the CPU.
            print(f"[stt] Speech recognition failed ({type(exc).__name__}); loading Whisper on the CPU instead.")
            self._models.clear()
            self._loader, self.on_cpu = self._cpu_loader, True
        try:
            return self._transcribe(audio)
        except Exception as exc:
            if short_of_memory(exc) == "host":
                self._raise_no_memory(exc)
            raise

    def _detector(self):
        """The model that guesses the language, or None to listen in the current language only.

        Detection is only there to catch another language (English said to Friday). If its model can't
        load for lack of memory while the current language has its own model, Friday still hears
        Sinhala without it; it's tried again after a minute."""
        if not self._detects_language() or time.monotonic() < self._no_detection_until:
            return None
        try:
            return self.model(None)
        except SpeechMemoryError as exc:
            name = self._model_name(None)
            if name == self._model_name(self._lm.current):
                raise                                    # it's also the one that writes the words
            self._no_memory(exc, name, "detect")
            self._no_detection_until = time.monotonic() + DETECTION_RETRY_S
            print(f"[stt] No room for language detection ({Path(name).name}); listening in "
                  f"{self._lm.current.name} only for a minute.")
            return None

    def _raise_no_memory(self, exc: Exception) -> None:
        err = self._no_memory(exc)
        if err is exc:
            raise exc
        raise err from exc

    def _transcribe(self, audio: np.ndarray) -> TranscriptResult:
        start = time.perf_counter()
        detected, prob, heard_as = None, None, None
        detector = self._detector()
        if detector is not None:
            detected, prob, all_probs = detector.detect_language(audio)
            heard_as = (detected, round(float(prob), 3)) if prob is not None else (detected, None)
            if self._settings.get("stt.only_my_languages", True):
                ours = {lang.whisper_code for lang in self._lm.languages.values()}
                detected, prob = among_ours(detected, prob, all_probs, ours)
        target_code = self._lm.needs_retranscribe(detected, prob) or self._lm.current.code
        target = self._lm.languages[target_code]
        segments, _info = self.model(target).transcribe(
            audio,
            language=target.whisper_code,
            beam_size=int(self._settings.get("stt.beam_size", 1)),
            vad_filter=bool(self._settings.get("stt.vad_filter", True)),
            initial_prompt=self._settings.get(f"stt.prompts.{target_code}") or self._settings.get("stt.initial_prompt")
            or None,
            temperature=tuple(float(t) for t in self._settings.get("stt.temperatures", [0.0, 0.4])),
        )
        segments = list(segments)                          # transcription runs here
        text = " ".join(s.text.strip() for s in segments).strip()
        logprob = _mean_logprob(segments)
        unclear = None
        if text and self._settings.get("stt.reject_unclear", True):
            unclear = unclear_reason(
                text, target.whisper_code, logprob,
                max_compression=float(self._settings.get("stt.unclear_max_compression", 2.4)),
                min_logprob=float(self._settings.get("stt.unclear_min_logprob", -1.0)),
                max_foreign_share=float(self._settings.get("stt.unclear_max_foreign_script", 0.2)),
            )
        ms = (time.perf_counter() - start) * 1000
        result = TranscriptResult(
            text=text, language=target_code, detected=detected,
            detected_probability=None if prob is None else round(float(prob), 3),
            retranscribed=target_code != self._lm.current.code, ms=round(ms, 1),
            avg_logprob=None if logprob is None else round(logprob, 3), unclear=unclear,
        )
        self._tel.log("stt", ms=result.ms, language=target_code, detected=detected,
                      probability=result.detected_probability, retranscribed=result.retranscribed,
                      audio_s=round(len(audio) / 16000, 2), chars=len(text),
                      logprob=result.avg_logprob, compression=round(compression_ratio(text), 2),
                      unclear=unclear, model=Path(self._model_name(target)).name,
                      heard_as=heard_as if heard_as and heard_as[0] != detected else None)
        return result
