"""A small, locally trained preference network, independent of the answering LLM.

Hashed text features feed two trainable hidden layers and masked binary heads.
Only caller-supplied preference labels are training targets: the assistant's
answers must never be treated as evidence that the user liked them. Scores are
estimates, not calibrated probabilities; evidence/abstention and current-request
overrides belong to the controller. Callers also own threading and locking.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
import unicodedata
from pathlib import Path
from typing import Any, Iterable

import numpy as np

MAX_CONTEXT = 2048
MAX_FILE_BYTES = 8_000_000
_SHAPES = (32, 16)


class PreferenceModel:
    """A bounded replay buffer and a two-hidden-layer neural network.

    ``add_example`` accepts partial binary targets, for example
    ``{"visual": 1.0, "detailed": 0.0}``. Repeating a context updates its known
    targets instead of multiplying its influence. ``train`` performs actual
    backpropagation with Adam; no inference provider, GPU or download is used.
    """

    def __init__(self, labels: Iterable[str], *, seed: int = 42,
                 max_examples: int = 256, feature_dim: int = 256):
        self.labels = tuple(labels)
        if (not 1 <= len(self.labels) <= 64
                or any(not isinstance(label, str) or not label or len(label) > 64 for label in self.labels)
                or len(set(self.labels)) != len(self.labels)):
            raise ValueError("one to 64 distinct, nonempty preference labels are required")
        if (not isinstance(max_examples, int) or not 1 <= max_examples <= 1024
                or not isinstance(feature_dim, int) or not 32 <= feature_dim <= 1024):
            raise ValueError("preference model size is outside its bounded limits")
        if not isinstance(seed, int) or not 0 <= seed < 2 ** 32:
            raise ValueError("invalid preference model seed")
        self.seed, self.max_examples, self.feature_dim = seed, int(max_examples), int(feature_dim)
        self._rng = np.random.default_rng(seed)
        sizes = (self.feature_dim, *_SHAPES, len(self.labels))
        self._params: dict[str, np.ndarray] = {}
        for layer, (before, after) in enumerate(zip(sizes, sizes[1:]), 1):
            self._params[f"w{layer}"] = self._rng.normal(0, math.sqrt(2 / (before + after)),
                                                        (before, after)).astype(np.float64)
            self._params[f"b{layer}"] = np.zeros(after)
        self._first = {key: np.zeros_like(value) for key, value in self._params.items()}
        self._second = {key: np.zeros_like(value) for key, value in self._params.items()}
        self.examples: list[dict[str, Any]] = []
        self._feature_cache: dict[str, np.ndarray] = {}
        self.updates = 0
        self.observations = 0

    @property
    def example_count(self) -> int:
        return len(self.examples)

    @staticmethod
    def _context(text: str) -> str:
        if not isinstance(text, str):
            raise ValueError("preference context must be text")
        return " ".join(unicodedata.normalize("NFKC", text[:MAX_CONTEXT]).casefold().split())[:MAX_CONTEXT]

    def features(self, text: str) -> np.ndarray:
        """Deterministic word/character features, including non-Latin text."""
        context = self._context(text)
        vector = np.zeros(self.feature_dim)

        def add(token: str, scale: float) -> None:
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "little")
            vector[value % self.feature_dim] += scale if value >> 63 else -scale

        for word in re.findall(r"\w+", context)[:128]:
            add("w:" + word, 2.0)
        chars = context[:512]
        for size in (3, 4, 5):
            for start in range(max(0, len(chars) - size + 1)):
                add("c:" + chars[start:start + size], 0.35)
        norm = np.linalg.norm(vector)
        if norm:
            vector /= norm
        return vector

    def add_example(self, context: str, targets: dict[str, float], *, weight: float = 1.0) -> bool:
        """Add explicit labels; an exact-context correction supersedes old labels."""
        context = self._context(context)
        if not context or not isinstance(targets, dict) or not targets:
            return False
        weight = float(weight)
        if not math.isfinite(weight) or not 0 < weight <= 10:
            raise ValueError("invalid preference example weight")
        known: dict[str, float] = {}
        for key, value in targets.items():
            if key not in self.labels:
                raise ValueError(f"unknown preference label: {key}")
            number = float(value)
            if not math.isfinite(number) or not 0 <= number <= 1:
                raise ValueError("preference targets must be finite values between zero and one")
            known[key] = number
        previous = next((row for row in self.examples if row["context"] == context), None)
        if previous is not None:
            known = {**previous["targets"], **known}
            self.examples.remove(previous)
        self.examples.append({"context": context, "targets": known, "weight": weight})
        self.examples = self.examples[-self.max_examples:]
        self.observations += 1
        # Retain cached vectors only for the bounded replay buffer.
        contexts = {row["context"] for row in self.examples}
        self._feature_cache = {key: value for key, value in self._feature_cache.items() if key in contexts}
        self._feature_cache[context] = self.features(context)
        return True

    def _forward(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        p = self._params
        h1 = np.tanh(x @ p["w1"] + p["b1"])
        h2 = np.tanh(h1 @ p["w2"] + p["b2"])
        logits = np.clip(h2 @ p["w3"] + p["b3"], -30, 30)
        return h1, h2, 1 / (1 + np.exp(-logits))

    def predict(self, context: str) -> dict[str, float]:
        scores = self._forward(self.features(context)[None, :])[2][0]
        return dict(zip(self.labels, map(float, scores), strict=True))

    def support_counts(self, context: str, *, similarity: float = 0.25) -> dict[str, int]:
        """Distinct similar labelled contexts, using already cached features."""
        vector = self.features(context)
        counts = dict.fromkeys(self.labels, 0)
        for row in self.examples:
            if float(self._feature_cache[row["context"]] @ vector) >= similarity:
                for label in row["targets"]:
                    counts[label] += 1
        return counts

    def train(self, *, steps: int = 12, batch_size: int = 16,
              learning_rate: float = 0.01, time_budget_s: float = 0.2) -> float | None:
        """Train in a short bounded batch; return its mean binary cross-entropy.

        The time budget is checked between updates; matrix operations themselves
        have fixed maximum dimensions. Unlabelled heads contribute no loss.
        """
        if not self.examples:
            return None
        if (not isinstance(steps, int) or not 1 <= steps <= 128 or not isinstance(batch_size, int)
                or not 1 <= batch_size <= 64 or not math.isfinite(learning_rate)
                or not 0 < learning_rate <= 0.2 or not math.isfinite(time_budget_s)
                or not 0 < time_budget_s <= 2):
            raise ValueError("training settings are outside bounded limits")
        x = np.stack([self._feature_cache[row["context"]] for row in self.examples])
        y = np.zeros((len(self.examples), len(self.labels)))
        mask = np.zeros_like(y)
        indices = {label: i for i, label in enumerate(self.labels)}
        for row_i, row in enumerate(self.examples):
            for label, target in row["targets"].items():
                y[row_i, indices[label]] = target
                mask[row_i, indices[label]] = row["weight"]
        deadline = time.perf_counter() + time_budget_s
        loss = None
        for step in range(steps):
            if step and time.perf_counter() >= deadline:
                break
            chosen = self._rng.choice(len(x), min(batch_size, len(x)), replace=False)
            xb, yb, mb = x[chosen], y[chosen], mask[chosen]
            h1, h2, prediction = self._forward(xb)
            divisor = float(mb.sum())
            safe = np.clip(prediction, 1e-9, 1 - 1e-9)
            loss = float(-(mb * (yb * np.log(safe) + (1 - yb) * np.log(1 - safe))).sum() / divisor)
            dz = (prediction - yb) * mb / divisor
            grads = {"w3": h2.T @ dz, "b3": dz.sum(axis=0)}
            dh2 = (dz @ self._params["w3"].T) * (1 - h2 * h2)
            grads.update(w2=h1.T @ dh2, b2=dh2.sum(axis=0))
            dh1 = (dh2 @ self._params["w2"].T) * (1 - h1 * h1)
            grads.update(w1=xb.T @ dh1, b1=dh1.sum(axis=0))
            self.updates += 1
            for key, grad in grads.items():
                grad = np.clip(grad, -5, 5)
                self._first[key] = 0.9 * self._first[key] + 0.1 * grad
                self._second[key] = 0.999 * self._second[key] + 0.001 * grad * grad
                first = self._first[key] / (1 - 0.9 ** self.updates)
                second = self._second[key] / (1 - 0.999 ** self.updates)
                self._params[key] -= learning_rate * first / (np.sqrt(second) + 1e-8)
        return loss

    def state_dict(self) -> dict[str, Any]:
        return {"version": 1, "labels": list(self.labels), "seed": self.seed,
                "max_examples": self.max_examples, "feature_dim": self.feature_dim,
                "updates": self.updates, "observations": self.observations,
                "parameters": {key: value.tolist() for key, value in self._params.items()},
                "first_moments": {key: value.tolist() for key, value in self._first.items()},
                "second_moments": {key: value.tolist() for key, value in self._second.items()},
                "rng": self._rng.bit_generator.state,
                "examples": [{"context": row["context"], "targets": dict(row["targets"]),
                              "weight": row["weight"]} for row in self.examples]}

    @classmethod
    def from_state(cls, state: dict[str, Any]) -> "PreferenceModel":
        """Reject malformed/oversized/nonfinite states; no pickle is accepted."""
        try:
            if not isinstance(state, dict) or state["version"] != 1 or not isinstance(state["labels"], list):
                raise ValueError("unsupported preference model version")
            model = cls(state["labels"], seed=state["seed"], max_examples=state["max_examples"],
                        feature_dim=state["feature_dim"])
            for field, destination in (("parameters", model._params), ("first_moments", model._first),
                                       ("second_moments", model._second)):
                if set(state[field]) != set(destination):
                    raise ValueError("incomplete preference network")
                for key, expected in destination.items():
                    array = np.asarray(state[field][key], dtype=np.float64)
                    if array.shape != expected.shape or not np.isfinite(array).all():
                        raise ValueError("invalid preference network weights")
                    if field == "second_moments" and np.any(array < 0):
                        raise ValueError("invalid preference optimizer state")
                    destination[key] = array.copy()
            rows = state["examples"]
            if not isinstance(rows, list) or len(rows) > model.max_examples:
                raise ValueError("invalid preference replay buffer")
            for row in rows:
                if not isinstance(row["context"], str) or len(row["context"]) > MAX_CONTEXT:
                    raise ValueError("invalid preference replay context")
                if not model.add_example(row["context"], row["targets"], weight=row["weight"]):
                    raise ValueError("empty preference replay example")
            for counter in ("updates", "observations"):
                if not isinstance(state[counter], int) or state[counter] < 0:
                    raise ValueError("invalid preference training counter")
                setattr(model, counter, state[counter])
            model._rng.bit_generator.state = state["rng"]
            return model
        except (KeyError, TypeError, OverflowError, AttributeError) as exc:
            raise ValueError("invalid preference model state") from exc

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.state_dict(), ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temporary.replace(path)

    @classmethod
    def load(cls, path: Path) -> "PreferenceModel":
        path = Path(path)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("preference model file is too large")
        return cls.from_state(json.loads(path.read_text(encoding="utf-8")))
