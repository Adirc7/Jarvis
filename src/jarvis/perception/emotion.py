"""How you sound (M5): a speech emotion model beside Whisper, on the same push-to-talk audio.

    ears = EmotionEars.from_settings(settings)     # None when [emotion] enabled = false
    heard = ears.hear(audio_16k)                   # Heard("frustrated", 0.71, {...}, features, ms)

Two levels, like the intent model (docs/TRAINING_EMOTION.md):

  level 1, the baseline: a ready-made model, superb/wav2vec2-base-superb-er
     (Apache-2.0; trained on IEMOCAP, acted American English, four labels:
     neutral, happy, angry, sad). No training. Its labels are said as calm,
     happy, upset, sad.
  level 2, YOURS: a small classifier on that model's features (768 numbers
     per utterance, its last layer averaged over time), trained on your own
     /mood labels, with the labels an assistant needs (calm, rushed,
     frustrated, confused, ...). Saved by your training script as
     models/emotion/emotion.joblib: {"classifier": <scikit-learn>, ...}.

Jarvis never states your emotion as fact: the model's guess goes to the LLM
as a hedged hint only above [emotion] min_confidence, and never "calm".
No audio is kept: /mood stores the features and your label, nothing else.
"""

from __future__ import annotations

import base64
import json
import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

BASELINE = "superb/wav2vec2-base-superb-er"
SAID_AS = {"neu": "calm", "hap": "happy", "ang": "upset", "sad": "sad"}     # the baseline's labels, said plainly
MOODS = ("calm", "happy", "rushed", "frustrated", "confused", "tired", "sad", "upset", "excited")
MAX_SECONDS = 10.0                  # longer utterances: the first 10 s (it's about tone, not content)

# A recording round (/mood round): the same sentences said in every voice, so the classifier learns how
# you sound, not what you said (emotional speech sets like CREMA-D and RAVDESS do the same).
ROUND_MOODS = ("calm", "frustrated", "rushed", "confused")
PROMPTS = (
    "Can you explain that part again?",
    "Open my notes for the physics lab.",
    "How long is it until the deadline?",
    "Play some music on YouTube.",
    "What's the weather tomorrow in Kaduwela?",
    "I still don't understand this integral.",
    "Set a timer for twenty five minutes.",
    "Show me the graph of that function.",
    "Why did it give that answer?",
    "Read me the latest news.",
    "Let's try the next question.",
    "Okay, I think I've got it now.",
    "Where did I save the report?",
    "Run the code one more time.",
    "Meka aye explain karanna puluwanda?",
    "Mata meka therenne naha.",
    "YouTube eke sindu tikak danna.",
    "Deadline ekata thawa kochchara welawa thiyenawada?",
    "Ilanga prashne balamu.",
    "Hari, dan mata therenawa.",
)


@dataclass
class Heard:
    label: str
    confidence: float
    scores: dict[str, float] = field(default_factory=dict)
    features: list[float] | None = None          # what level 2 learns from (never audio): the last layer
    ms: float = 0.0
    level: int = 1
    baseline: dict[str, float] = field(default_factory=dict)    # the ready-made model's scores, always
    layers: np.ndarray | None = None             # every layer, averaged over time: (layers, 768); see LAYERS

    def note_for_model(self, min_confidence: float) -> str:
        """The hint for the LLM, or "" when it isn't sure enough (or you sound calm)."""
        if self.confidence < min_confidence or self.label in ("calm", "neutral"):
            return ""
        return (f"From the user's voice (a model's guess, often wrong; never state it as fact): they may sound "
                f"{self.label} ({self.confidence:.0%}). Let it shape your tone; if it matters, ask gently "
                f"(\"You sound a bit {self.label}; want the short version?\") rather than assume.")


class EmotionEars:
    """The baseline model, and your classifier on its features when you've trained one."""

    def __init__(self, model_id: str = BASELINE, device: str = "cuda", classifier: Any = None,
                 classifier_info: dict | None = None, loader: Callable[[str, str], tuple[Any, Any, str]] | None = None):
        self.model_id, self.device = model_id, device
        self.classifier, self.classifier_info = classifier, classifier_info or {}
        self._loader = loader or _load_pretrained
        self._model = self._extractor = None
        self.where = ""

    @classmethod
    def from_settings(cls, settings) -> EmotionEars | None:
        if not settings.get("emotion.enabled", False):
            return None
        classifier, info = None, {}
        path = settings.path("emotion.classifier", "models/emotion/emotion.joblib")
        if path.is_file():
            import joblib
            saved = joblib.load(path)
            if isinstance(saved, dict) and "classifier" in saved:
                classifier, info = saved["classifier"], {k: v for k, v in saved.items() if k != "classifier"}
        return cls(str(settings.get("emotion.model", BASELINE)), str(settings.get("emotion.device", "cuda")),
                   classifier, info)

    def load(self) -> None:
        if self._model is None:
            self._extractor, self._model, self.where = self._loader(self.model_id, self.device)

    def hear(self, audio: np.ndarray, rate: int = 16000) -> Heard:
        start = time.perf_counter()
        self.load()
        audio = np.asarray(audio, dtype=np.float32)[: int(MAX_SECONDS * rate)]
        labels, probs, layers = self._run(audio, rate)
        features = layers[-1]
        scores = {SAID_AS.get(lab, lab): round(float(p), 4) for lab, p in zip(labels, probs, strict=True)}
        best = max(scores, key=scores.get)
        heard = Heard(best, scores[best], scores, [round(float(x), 5) for x in features], 0.0, 1, dict(scores),
                      layers)
        if self.classifier is not None:
            spec = str(self.classifier_info.get("features", "last"))       # what your classifier learned from
            p = self.classifier.predict_proba(np.asarray([pick_features(layers, spec)]))[0]
            classes = [str(c) for c in self.classifier.classes_]
            i = int(np.argmax(p))
            heard.label, heard.confidence, heard.level = classes[i], float(p[i]), 2
            heard.scores = {c: round(float(x), 4) for c, x in zip(classes, p, strict=True)}
        heard.ms = round((time.perf_counter() - start) * 1000, 1)
        return heard

    def _run(self, audio: np.ndarray, rate: int) -> tuple[list[str], np.ndarray, np.ndarray]:
        """The labels, their probabilities, and every hidden layer averaged over time (layers x 768)."""
        if getattr(self._model, "runs_without_torch", False):          # numpy_models.Wav2Vec2Emotion
            return self._model.run(audio, rate)
        import torch
        inputs = self._extractor(audio, sampling_rate=rate, return_tensors="pt")
        inputs = {k: v.to(self.where) for k, v in inputs.items()}
        with torch.no_grad():
            out = self._model(**inputs, output_hidden_states=True)
        probs = torch.softmax(out.logits, dim=-1)[0].float().cpu().numpy()
        layers = torch.stack([h.mean(dim=1)[0] for h in out.hidden_states]).float().cpu().numpy()
        labels = [self._model.config.id2label[i] for i in range(len(probs))]
        return labels, probs, layers


def _load_pretrained(model_id: str, device: str) -> tuple[Any, Any, str]:
    """The baseline without torch when scripts/light_models.py has made models/emotion-baseline (15 Dec:
    about 1 GB less memory, the same features); otherwise through transformers and torch, as before."""
    from ..numpy_models import LOCAL_COPIES, Wav2Vec2Emotion, local_copy

    folder = local_copy(model_id)
    if folder is not None:
        try:
            model = Wav2Vec2Emotion(folder)
            return None, model, model.where
        except (OSError, ValueError, KeyError) as exc:
            print(f"[emotion] couldn't use {folder.name} ({type(exc).__name__}: {exc}); using torch.")
    elif model_id in LOCAL_COPIES:
        print(f"[emotion] {LOCAL_COPIES[model_id]} isn't made yet, so the emotion model runs through torch "
              f"(about 1 GB more memory). Make it once with: uv run python scripts/light_models.py emotion")
    import torch
    from transformers import AutoFeatureExtractor, AutoModelForAudioClassification
    where = "cuda" if device == "cuda" and torch.cuda.is_available() else "cpu"
    extractor = AutoFeatureExtractor.from_pretrained(model_id)
    model = AutoModelForAudioClassification.from_pretrained(model_id).to(where).eval()
    return extractor, model, where


@dataclass
class LabelRound:
    """A recording round: each sentence said in each voice, a few sentences at a time per voice, every
    take labelled as it's said (how="acted"). /mood round starts one, /mood undo drops a bad take."""
    items: list[tuple[str, str]]
    done: int = 0
    counts: dict[str, int] = field(default_factory=dict)

    @classmethod
    def plan(cls, moods: tuple[str, ...] | list[str] = ROUND_MOODS, sentences: int = 8, block: int = 4,
             rng: random.Random | None = None) -> LabelRound:
        chosen = (rng or random.Random()).sample(PROMPTS, min(sentences, len(PROMPTS)))
        items = []
        for i in range(0, len(chosen), block):      # 4 sentences calm, the same 4 frustrated, ... then the next 4
            items += [(mood, s) for mood in moods for s in chosen[i:i + block]]
        return cls(items)

    @property
    def current(self) -> tuple[str, str] | None:
        return self.items[self.done] if self.done < len(self.items) else None

    def took(self, mood: str) -> None:
        self.counts[mood] = self.counts.get(mood, 0) + 1
        self.done += 1

    def undo(self) -> None:
        if self.done:
            self.done -= 1
            mood = self.items[self.done][0]
            self.counts[mood] = max(0, self.counts.get(mood, 0) - 1)

    def board(self) -> dict:
        """What the window shows: the sentence to say, in which voice, and how far the round is."""
        so_far = " · ".join(f"{m} {n}" for m, n in self.counts.items() if n) or "none yet"
        if self.current is None:
            return {"title": "Emotion labels: round done", "plots": [], "from": "emotion", "steps": [
                {"text": f"{self.done} takes labelled ({so_far}), saved without audio to data/emotion/labels.jsonl."},
                {"text": "For the next round, restart Jarvis first so it counts as a new session, ideally at another "
                         "time of day: the test must hear your voice on a day it didn't learn from."}]}
        mood, sentence = self.current
        return {"title": "Emotion labels: recording round", "plots": [], "from": "emotion", "steps": [
            {"text": f"Say this in a {mood.upper()} voice: hold the key, speak, let go.", "code": sentence},
            {"text": f"Take {self.done + 1} of {len(self.items)}. This round so far: {so_far}."},
            {"text": "Say it the way that feeling really sounds for you, not a cartoon of it. A bad take: "
                     "/mood undo. Stop any time: /mood stop."}]}


def save_label(folder: Path, heard: Heard, mood: str, session: str, now: datetime | None = None,
               how: str = "felt") -> Path:
    """/mood <label>: your label for the last thing you said, with its features (no audio). how: "felt" when
    you label how you really sounded, "acted" for a recording round's takes."""
    if heard.features is None:
        raise ValueError("no features to label")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "labels.jsonl"
    row = {"time": (now or datetime.now()).isoformat(timespec="seconds"),  # noqa: DTZ005 - local, like the logs
           "session": session, "label": mood, "heard": heard.label, "heard_confidence": heard.confidence,
           "level": heard.level, "scores": heard.scores, "baseline": heard.baseline, "features": heard.features,
           "how": how}
    if heard.layers is not None:
        row["layers"] = encode_layers(heard.layers)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return path


# Which layer to learn from (docs/EMOTION_RESEARCH.md). The last layer is what the model's own classifier saw,
# but three studies found the MIDDLE layers carry the most emotion (Pepino et al. 2021; Li et al. 2023;
# Singh and Gupta 2023), and the last can be the worst. Every label keeps all of them, so you can compare.
LAYERS = ("last", "middle", "all", "layer<N>")


def pick_features(layers: np.ndarray, spec: str = "last") -> np.ndarray:
    """One vector from every layer's average: "last", "middle" (the middle third of the transformer layers,
    averaged), "all" (every transformer layer, averaged) or "layer6" (one layer; 0 is the input to the
    transformer, 1-12 its layers in wav2vec2-base)."""
    layers = np.asarray(layers, dtype=np.float32)
    n = layers.shape[0]
    if spec == "last":
        return layers[-1]
    if spec == "all":
        return layers[1:].mean(axis=0) if n > 1 else layers[0]
    if spec == "middle":
        lo, hi = max(1, n // 3), max(1, (2 * n) // 3)
        return layers[lo:hi + 1].mean(axis=0)
    m = re.fullmatch(r"layer(\d+)", spec)
    if m and int(m.group(1)) < n:
        return layers[int(m.group(1))]
    raise ValueError(f"features must be one of {', '.join(LAYERS)} (layer0 to layer{n - 1}), not {spec!r}")


def encode_layers(layers: np.ndarray) -> dict:
    """Every layer's average in half precision, base64: about 27 KB a label instead of 70 KB of numbers."""
    a = np.asarray(layers, dtype=np.float16)
    return {"shape": list(a.shape), "f16": base64.b64encode(a.tobytes()).decode("ascii")}


def decode_layers(saved: dict) -> np.ndarray:
    return np.frombuffer(base64.b64decode(saved["f16"]), dtype=np.float16).reshape(saved["shape"]).astype(np.float32)


def features_of(row: dict, spec: str = "last") -> np.ndarray | None:
    """A saved label's features for this choice; None when the label was saved before layers were kept
    (2 Nov) and something other than "last" is asked for."""
    if "layers" in row:
        return pick_features(decode_layers(row["layers"]), spec)
    return np.asarray(row["features"], dtype=np.float32) if spec == "last" and row.get("features") else None


def remove_last_label(folder: Path) -> dict | None:
    """/mood undo: drop the last label (a bad take). Returns it, or None when there's none."""
    path = folder / "labels.jsonl"
    if not path.is_file():
        return None
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        return None
    path.write_text("".join(ln + "\n" for ln in lines[:-1]), encoding="utf-8")
    return json.loads(lines[-1])


def read_labels(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


__all__ = ["BASELINE", "LAYERS", "MOODS", "PROMPTS", "ROUND_MOODS", "EmotionEars", "Heard", "LabelRound",
           "decode_layers", "encode_layers", "features_of", "pick_features", "read_labels", "remove_last_label",
           "save_label"]
