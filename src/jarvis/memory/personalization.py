"""Background, local preference training shared by every answering provider.

The network learns presentation choices from the user's statements/corrections,
not truth from assistant answers. Its estimates are soft defaults, never task
instructions or permission to act. One worker owns training; readers use frozen
snapshots, so a training batch cannot hold up a reply.
"""

from __future__ import annotations

import copy
import json
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from .preference_model import MAX_FILE_BYTES, PreferenceModel
from .preference_signals import extract_preference_signals

LABELS = ("answer_detail", "step_by_step", "visual", "examples", "equations",
          "language_en", "language_si", "language_ta")
_DESCRIPTIONS = {
    "answer_detail": ("Keep explanations concise.", "Give detailed explanations."),
    "step_by_step": ("Prefer a direct answer without a step-by-step walkthrough.", "Explain step by step."),
    "visual": ("Prefer a text explanation.", "Include a relevant visual when it helps and the window supports it."),
    "examples": ("Keep extra examples to a minimum.", "Include a worked or concrete example."),
    "equations": ("Minimize mathematical notation.", "Include the relevant equations and explain their terms."),
    "language": {"en": "Preferred language: English.", "si": "Preferred language: Sinhala.",
                 "ta": "Preferred language: Tamil."},
}


class Personalization:
    def __init__(self, path: Path, *, min_examples: int = 6, threshold: float = 0.85,
                 log: Callable | None = None):
        self.path = Path(path)
        self.min_examples = max(3, min(100, int(min_examples)))
        self.threshold = max(0.75, min(0.99, float(threshold)))
        self._log = log or (lambda *a, **kw: None)
        self._condition = threading.Condition()
        self._commit = threading.Lock()
        self._queue = deque(maxlen=64)
        self._executor = None
        self._running = self._closed = False
        self._worker_serial = 0
        self._generation = 0
        self._snapshot = None
        self._profile: dict = {}
        self._status = {"completed": 0, "examples": 0, "updates": 0, "seeded": False, "error": ""}
        self._initial = None
        try:
            if self.path.is_file():
                if self.path.stat().st_size > MAX_FILE_BYTES:
                    raise ValueError("oversized preference state")
                state = json.loads(self.path.read_text(encoding="utf-8"))
                if state.get("version") != 1:
                    raise ValueError("unknown preference state")
                model = PreferenceModel.from_state(state["model"])
                if model.labels != LABELS:
                    raise ValueError("unknown preference labels")
                profile = self._check_profile(state.get("profile", {}))
                status = {k: max(0, int(state.get(k, 0))) for k in ("completed",)}
                self._profile, self._snapshot = profile, model
                self._status.update(status, examples=model.example_count, updates=model.updates,
                                    seeded=bool(state.get("seeded")))
                self._initial = state
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            self._status["error"] = "Saved preference model could not be loaded; starting fresh."
            self._log("preference_load_error")

    @staticmethod
    def _check_profile(profile):
        if not isinstance(profile, dict) or any(k not in _DESCRIPTIONS for k in profile):
            raise ValueError("invalid preference profile")
        clean = {}
        for key, row in profile.items():
            if not isinstance(row, dict) or not isinstance(row.get("evidence"), str):
                raise ValueError("invalid preference evidence")
            value = row.get("value")
            if (key == "language" and value not in ("en", "si", "ta")) or (
                    key != "language" and value not in (0.0, 1.0)):
                raise ValueError("invalid preference value")
            clean[key] = {"value": value, "evidence": row["evidence"][:500]}
        return clean

    def _enqueue(self, job) -> bool:
        with self._condition:
            if self._closed:
                return False
            if len(self._queue) == self._queue.maxlen:
                self._log("preference_queue_full")
                return False
            self._queue.append((self._generation, job))
            if not self._running:
                if self._executor is None:
                    self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preference-learning")
                self._running = True
                self._worker_serial += 1
                self._executor.submit(self._drain, self._worker_serial)
            return True

    def seed(self, user_questions: Callable[[], list[str]], facts: list[str] = ()) -> None:
        """Import saved user statements once, in chronological order, off the UI thread."""
        self._enqueue(("seed", user_questions, tuple(facts)))

    def completed(self, question: str) -> bool:
        # Deliberately no assistant reply argument: generated claims are not labels.
        return self._enqueue(("turn", str(question)[:6000]))

    @staticmethod
    def _targets(signal):
        if signal.key == "language":
            return {"language_" + code: float(code == signal.value) for code in ("en", "si", "ta")}
        return {signal.key: float(signal.value)}

    def _ingest(self, model, profile, question, previous):
        signals = extract_preference_signals(question)
        # An explicitly topic-scoped preference must not become a global default.
        topic = re.match(r"^for ([^,]{1,80}),\s*(?:i prefer|i like|always)\b", question.casefold())
        condition = re.search(r"\b(?:for|when|if|while|during|only|except|unless|until)\b\s+(.+)", question.casefold())
        other_condition = re.search(r"ගැන|වලදී|විට|විතරක්|නම්|කරද්දී|කියද්දි|උගන්වද්දී|"
                                    r"\b(?:waladi|ahaddi|kiyaddi|uganwaddi|witarak|witharak|gana)\b|"
                                    r"போது|மட்டும்|என்றால்|பற்றி", question.casefold())
        for signal in signals:
            if signal.scope not in ("durable", "feedback"):
                continue
            if signal.scope == "feedback" and not previous:
                continue
            context = (topic[1] if topic else condition[1] if condition else question if other_condition
                       else previous or "general conversation")
            if signal.scope == "durable" and not (topic or condition or other_condition):
                profile[signal.key] = {"value": signal.value, "evidence": signal.evidence[:500]}
            model.add_example(context, self._targets(signal), weight=2.0)
        # Corrections keep referring to the same preceding request. A one-off
        # format instruction is not turned into a lasting training label.
        return previous if signals else question[:2048]

    def _drain(self, serial):
        generation, model, profile, previous, completed, seeded = getattr(
            self, "_work", (-1, None, {}, "", 0, False))
        try:
            while True:
                with self._condition:
                    if not self._queue:
                        self._running = False
                        self._condition.notify_all()
                        return
                    current, job = self._queue.popleft()
                    if current != self._generation:
                        continue
                    reset = generation != current
                    state = self._initial if reset else None
                if reset:
                    # Rebuild outside the reader lock: status/prompts must never
                    # wait for replay features or training work.
                    model = PreferenceModel.from_state(state["model"]) if state else PreferenceModel(LABELS)
                    profile = self._check_profile(state.get("profile", {})) if state else {}
                    completed = int(state.get("completed", 0)) if state else 0
                    seeded = bool(state.get("seeded")) if state else False
                    previous = str(state.get("last_context", ""))[:2048] if state else ""
                    generation = current
                try:
                    if job[0] == "seed":
                        if seeded:
                            continue
                        for statement in job[2]:
                            self._ingest(model, profile, statement, previous)
                        # Dated user corrections outrank undated legacy facts.
                        for question in list(job[1]())[-256:]:
                            previous = self._ingest(model, profile, question, previous)
                        seeded = True
                    else:
                        previous = self._ingest(model, profile, job[1], previous)
                        completed += 1
                    started = time.perf_counter()
                    loss = model.train(steps=12, time_budget_s=0.1)  # real backpropagation, bounded CPU work
                    state = {"version": 1, "model": model.state_dict(), "profile": profile,
                             "completed": completed, "seeded": seeded, "last_context": previous}
                    snapshot = copy.deepcopy(model)
                    with self._commit:
                        with self._condition:
                            if generation != self._generation:
                                continue
                        self._save(state)
                        with self._condition:
                            self._initial = state
                            self._snapshot, self._profile = snapshot, dict(profile)
                            self._status.update(completed=completed, examples=model.example_count,
                                                updates=model.updates, seeded=seeded, error="")
                    self._log("preference_training", examples=model.example_count, updates=model.updates,
                              loss=round(loss, 5) if loss is not None else None,
                              ms=round((time.perf_counter() - started) * 1000))
                except Exception as exc:  # personalisation must never break answering
                    with self._condition:
                        self._status["error"] = f"Preference update failed ({type(exc).__name__})."
                    self._log("preference_training_error", error=type(exc).__name__)
        finally:
            self._work = (generation, model, profile, previous, completed, seeded)
            with self._condition:
                if serial == self._worker_serial:
                    self._running = False
                self._condition.notify_all()

    def _save(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(json.dumps(state, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temp.replace(self.path)

    def prompt_block(self, question: str) -> str:
        return self.guidance(question)[0]

    def guidance(self, question: str) -> tuple[str, dict]:
        """Return the exact prompt text and its source trace from one snapshot.

        Training counts do not imply that a neural prediction contributed. A
        caller can report this trace without repeating inference during UI polls.
        """
        with self._condition:
            model, profile = self._snapshot, dict(self._profile)
        current = {signal.key for signal in extract_preference_signals(question)}
        defaults = {key: row["value"] for key, row in profile.items() if key not in current}
        estimated = {}
        scores, support = {}, {}
        evaluated = False
        examples = model.example_count if model is not None else 0
        reason = f"Neural estimates need {self.min_examples} distinct labelled contexts; currently {examples}."
        if model is not None and question and model.example_count >= self.min_examples:
            # Abstain on unrelated requests and heads without enough distinct
            # labelled contexts. Scores alone are not evidence or probabilities.
            support = model.support_counts(question)
            eligible = [key for key in _DESCRIPTIONS if key != "language" and key not in defaults
                        and key not in current and support.get(key, 0) >= self.min_examples]
            if eligible:
                scores = model.predict(question)
                evaluated = True
                reason = "No neural estimate passed the score threshold for this request."
            else:
                reason = "Saved preferences or current instructions cover the choices, or similar evidence is insufficient."
            for key in _DESCRIPTIONS:
                if key in defaults or key in current or key == "language":
                    continue
                count = support.get(key, 0)
                score = scores.get(key, 0.5)
                if count >= self.min_examples and max(score, 1 - score) >= self.threshold:
                    estimated[key] = float(score >= 0.5)
        if estimated:
            reason = "Neural estimates passed the similar-context and score thresholds."
        lines, applied = [], []
        for prefix, source, values in (("User-stated default", "saved", defaults),
                                       ("Learned estimate for similar requests", "neural", estimated)):
            for key, value in values.items():
                description = _DESCRIPTIONS[key]
                description = description[value] if key == 'language' else description[int(value)]
                lines.append(f"- {prefix}: {description}")
                item = {"key": key, "source": source, "value": value, "description": description}
                if source == "neural":
                    item.update(score=round(scores[key], 4), support=support[key])
                applied.append(item)
        trace = {"source": "mixed" if defaults and estimated else "saved" if defaults else "neural" if estimated else "none",
                 "applied": applied, "neural_evaluated": evaluated, "reason": reason,
                 "model_updates": model.updates if model is not None else 0}
        if not lines:
            return "", trace
        return (("Personal presentation preferences shared by Jarvis and Friday. These are soft defaults. "
                "The current user request, active language, explicit corrections and tool permissions take priority. "
                "They do not establish factual correctness or authorize actions.\n" + "\n".join(lines)), trace)

    def status(self) -> dict:
        with self._condition:
            return {**self._status, "pending": len(self._queue), "training": self._running,
                    "preferences": {key: dict(row) for key, row in self._profile.items()}}

    def describe(self) -> str:
        stats = self.status()
        result = (f"[learning] Local neural preference model: {stats['examples']} labelled contexts; "
                  f"{stats['updates']} gradient updates; {stats['completed']} completed exchanges; "
                  f"{'training' if stats['training'] else 'idle'}. "
                  "Two hidden layers; answering LLM weights remain unchanged.")
        for key, row in stats["preferences"].items():
            result += f"\n  {key}: {row['value']} (you said: {row['evidence']})"
        return result + ("\n" + stats["error"] if stats["error"] else "")

    def forget(self):
        # The commit lock covers generation checks AND atomic file replacement.
        # Old training may finish computing, but can never publish/save again.
        with self._commit:
            with self._condition:
                self._generation += 1
                self._queue.clear()
                empty = {"version": 1, "model": PreferenceModel(LABELS).state_dict(), "profile": {},
                         "completed": 0, "seeded": True}
                self._initial = empty
                self._snapshot, self._profile = None, {}
                self._status.update(completed=0, examples=0, updates=0, seeded=True, error="")
            self._save(empty)

    def stop_accepting(self):
        with self._condition:
            self._closed = True

    def flush(self, timeout: float = 15) -> bool:
        with self._condition:
            return self._condition.wait_for(lambda: not self._running, timeout)

    def close(self):
        self.stop_accepting()
        if self._executor is not None:
            self._executor.shutdown(wait=True)
