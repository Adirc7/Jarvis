"""Telemetry: every stage writes one JSON line, so metrics exist from day one.

Usage:
    tel = Telemetry.for_session()
    with tel.span("stt", model="small"):
        ...                                  # logs {"event": "stt", "ms": ...}
    turn = tel.turn()                         # one user request, end to end
    turn.mark("speech_end"); ...; turn.mark("first_audio"); turn.finish()

Summarise a log file (median and p95 per stage, GPU joules per request, then one line per request):
    python -m jarvis.telemetry                 the newest session in logs/
    python -m jarvis.telemetry logs/session-20261021-041323.jsonl
"""

from __future__ import annotations

import json
import math
import statistics
import sys
import threading
import time
import uuid
from collections import deque
from contextvars import ContextVar
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from .runtime.context import TraceStep, TurnContext, TurnOutcome, TurnResult, TurnStage
from .tools.injection import redact

TRACE_SCHEMA = 1
_CURRENT_TURN: ContextVar[Any] = ContextVar("jarvis_current_turn", default=None)
_LIVE_STATES = frozenset({"active", *(outcome.value for outcome in TurnOutcome)})
_LIVE_STAGES = frozenset(stage.value for stage in TurnStage)
_LIVE_STATUSES = frozenset({
    "completed", "failed", "fallback", "done", "claimed", "unconfirmed",
    "refused", "cancelled", "disabled", "skipped",
})
_LIVE_STAGE_LIMIT = 16
_LIVE_KINDS = frozenset({
    "request", "unclassified", "built_in", "language_switch", "memory_recall",
    "chat", "standin", "knowledge", "tool", "lesson", "lesson_control",
    "explore", "problem", "upload", "confirm_answer", "emotion_take", "empty",
    "unclear", "stt_error", "llm_error", "llm_unavailable", "failed", "cancelled",
})


def _live_label(value: Any, allowed: frozenset[str], fallback: str) -> str:
    """Return only fixed UI vocabulary; arbitrary telemetry values never cross this boundary."""
    label = str(value or "")
    return label if label in allowed else fallback


def _live_ms(value: Any) -> float:
    """A finite, non-negative duration suitable for the local UI."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return round(number, 1) if math.isfinite(number) and number >= 0 else 0.0


class Telemetry:
    def __init__(self, path: Path | None):
        self.path = path
        self.write_error: str | None = None
        self.session_id = uuid.uuid4().hex[:8]
        self._lock = threading.Lock()
        self._live_lock = threading.RLock()
        self._live_sequence = 0
        self._active_turns: dict[str, tuple[int, Turn]] = {}
        self._latest_finalized: dict[str, Any] | None = None
        # the window's System panel: numbers only (how many requests, how fast, how many joules)
        self._outcomes = {outcome.value: 0 for outcome in TurnOutcome}
        self._first_ms: deque[float] = deque(maxlen=500)
        self._gpu_j: list[float] = []
        self.energy: Any = None        # gpu.GpuEnergy when the card has a counter: turns log gpu_j
        if path is not None:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                # Telemetry is observational: storage failure must never stop Jarvis.
                # Keep only a fixed diagnostic type, never the path or exception text.
                self.write_error = type(exc).__name__
                self.path = None

    @classmethod
    def for_session(cls, log_dir: Path | str = "logs", prefix: str = "session") -> "Telemetry":
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return cls(Path(log_dir) / f"{prefix}-{stamp}.jsonl")

    @classmethod
    def disabled(cls) -> "Telemetry":
        return cls(None)

    def log(self, event: str, **fields: Any) -> None:
        if self.path is None:
            return
        current = _CURRENT_TURN.get()
        if current is not None and "turn" not in fields:
            fields = {"turn": current.id, **fields}
        record = {"t": round(time.time(), 3), "session": self.session_id, "event": event, **fields}
        line = redact(json.dumps(record, ensure_ascii=False, default=str))    # an error that echoes a key
        with self._lock:
            path = self.path
            if path is None:
                return
            try:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError as exc:
                # Do not recursively log this failure.  One failed write disables
                # disk persistence for the session while live turn state continues.
                self.write_error = type(exc).__name__
                self.path = None

    @contextmanager
    def span(self, event: str, **fields: Any) -> Iterator[dict[str, Any]]:
        """Time a block. Add result fields to the yielded dict inside the block."""
        extra: dict[str, Any] = {}
        start = time.perf_counter()
        ok = True
        try:
            yield extra
        except BaseException as exc:
            ok = False
            extra["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            ms = (time.perf_counter() - start) * 1000
            self.log(event, ms=round(ms, 1), ok=ok, **fields, **extra)

    def turn(self, **fields: Any) -> "Turn":
        return Turn(self, fields)

    def _turn_started(self, turn: "Turn") -> None:
        with self._live_lock:
            self._live_sequence += 1
            self._active_turns[turn.id] = (self._live_sequence, turn)

    def _turn_updated(self, turn: "Turn") -> None:
        with self._live_lock:
            if turn.id not in self._active_turns:
                return
            self._live_sequence += 1
            self._active_turns[turn.id] = (self._live_sequence, turn)

    def _turn_finalized(self, turn: "Turn") -> None:
        snapshot = turn._live_snapshot()
        trace = turn.trace or {}
        outcome = str(trace.get("outcome") or "")
        marks = trace.get("marks") or {}
        # How long until the first word: heard (voice), else shown (text), else the whole turn.
        first = next((float(marks[k]) for k in ("first_audio", "first_token", "reply_ready")
                      if isinstance(marks.get(k), (int, float))), trace.get("duration_ms"))
        gpu_j = trace.get("gpu_j")
        with self._live_lock:
            self._active_turns.pop(turn.id, None)
            self._latest_finalized = snapshot
            if outcome in self._outcomes:
                self._outcomes[outcome] += 1
            if outcome == TurnOutcome.COMPLETED.value and isinstance(first, (int, float)) and math.isfinite(first):
                self._first_ms.append(max(0.0, float(first)))
            if isinstance(gpu_j, (int, float)) and math.isfinite(gpu_j):
                self._gpu_j.append(float(gpu_j))

    def session_summary(self) -> dict[str, Any]:
        """This run so far, for the window's System panel. Numbers only: no text, ids or names."""
        with self._live_lock:
            counts, firsts, joules = dict(self._outcomes), list(self._first_ms), list(self._gpu_j)
        return {
            "requests": sum(counts.values()),
            "answered": counts[TurnOutcome.COMPLETED.value],
            "cancelled": counts[TurnOutcome.CANCELLED.value],
            "failed": counts[TurnOutcome.FAILED.value],
            "first_ms_last": round(firsts[-1]) if firsts else None,
            "first_ms_median": round(statistics.median(firsts)) if firsts else None,
            "gpu": self.energy is not None,
            "gpu_j_last": round(joules[-1], 1) if joules else None,
            "gpu_j_total": round(sum(joules), 1) if joules else None,
        }

    def turn_snapshot(self) -> dict[str, Any] | None:
        """Latest active request, otherwise the latest result, with a strict privacy allowlist.

        This intentionally does not reuse ``Turn.trace``: its stage data and
        terminal fields are useful in the local log but must never reach the
        window state endpoint.
        """
        with self._live_lock:
            active = max(self._active_turns.values(), default=None, key=lambda item: item[0])
            if active is None:
                snapshot = self._latest_finalized
                return None if snapshot is None else {
                    "id": snapshot["id"],
                    "state": snapshot["state"],
                    "kind": snapshot["kind"],
                    "elapsed_ms": snapshot["elapsed_ms"],
                    "stages": [dict(stage) for stage in snapshot["stages"]],
                }
            turn = active[1]
        return turn._live_snapshot()

    @staticmethod
    def current_turn() -> "Turn | None":
        """The turn bound to this async context, if any."""
        return _CURRENT_TURN.get()


class Turn:
    """Timing plus a privacy-safe, structured lifecycle for one request."""

    _NO_ARCHIVE = frozenset({
        "cancelled", "empty", "unclear", "stt_error", "llm_error", "llm_unavailable",
        "emotion_take", "confirm_answer", "failed", "unclassified",
    })
    _FAILED_KINDS = frozenset({"stt_error", "llm_error", "llm_unavailable", "failed"})

    def __init__(self, tel: Telemetry, fields: dict[str, Any]):
        self._tel = tel
        self._fields = fields
        self.id = uuid.uuid4().hex
        self.context = TurnContext(
            id=self.id,
            source=str(fields.get("source", "unknown")),
            audio_seconds=float(fields["audio_s"]) if fields.get("audio_s") is not None else None,
        )
        self._started_at = time.time()
        self._t0 = time.perf_counter()
        self.marks: dict[str, float] = {}
        self.steps: list[TraceStep] = []
        self.result: TurnResult | None = None
        self.trace: dict[str, Any] | None = None
        self._lock = threading.RLock()
        self._input_bound = False
        self._defer_terminal = False
        self._terminal_written = False
        self._terminal_fields: dict[str, Any] = {}
        self._final_elapsed_ms: float | None = None
        self._energy_mj = self._read_energy()
        self._tel._turn_started(self)

    def _read_energy(self) -> int | None:
        energy = self._tel.energy
        if energy is None or self._tel.path is None:
            return None
        try:
            return energy.read_mj()
        except Exception:
            return None

    @property
    def finished(self) -> bool:
        return self.result is not None

    @property
    def archiveable(self) -> bool:
        return bool(self.result and self.result.archiveable)

    @property
    def learnable(self) -> bool:
        return bool(self.result and self.result.learnable)

    @contextmanager
    def bind(self) -> Iterator["Turn"]:
        """Attach ordinary telemetry events in this async context to this turn ID."""
        token = _CURRENT_TURN.set(self)
        try:
            yield self
        finally:
            _CURRENT_TURN.reset(token)

    def bind_input(self, *, source: str, chars: int, generation: int = 0,
                   language: str = "") -> None:
        """Record input metadata once, never the transcript itself."""
        with self._lock:
            self.context.source = source
            self.context.input_chars = max(0, int(chars))
            self.context.generation = int(generation)
            self.context.language_at_start = language
            if self._input_bound:
                return
            self._input_bound = True
        self.step(TurnStage.RECEIVED, source=source, chars=max(0, int(chars)),
                  generation=int(generation), language=language)

    def defer_terminal(self) -> None:
        """Let an outer request boundary persist the terminal trace.

        App turns use this so archiving and other final post-processing stages
        appear before the single terminal record.  Standalone Turn users keep
        the original immediate-finish behaviour.
        """
        with self._lock:
            if not self._terminal_written:
                self._defer_terminal = True

    def mark(self, name: str) -> float:
        ms = (time.perf_counter() - self._t0) * 1000
        with self._lock:
            self.marks.setdefault(name, round(ms, 1))
        return ms

    def step(self, stage: TurnStage | str, *, status: str = "completed", **safe_fields: Any) -> TraceStep:
        """Add an ordered metadata-only stage and publish it for the future live UI."""
        stage = stage if isinstance(stage, TurnStage) else TurnStage(stage)
        elapsed = round((time.perf_counter() - self._t0) * 1000, 1)
        with self._lock:
            step = TraceStep(len(self.steps) + 1, stage, elapsed, status, dict(safe_fields))
            self.steps.append(step)
        self._tel._turn_updated(self)
        self._tel.log("turn_stage", turn=self.id, schema=TRACE_SCHEMA, **step.as_dict())
        return step

    def _live_snapshot(self) -> dict[str, Any]:
        """Build the window projection from scratch; do not copy trace dictionaries."""
        with self._lock:
            result = self.result
            state = "active" if result is None or not self._terminal_written else result.outcome.value
            kind = result.kind if result is not None else self._fields.get("kind", "request")
            stages = [{
                "stage": _live_label(step.stage.value, _LIVE_STAGES, "received"),
                "status": _live_label(step.status, _LIVE_STATUSES, "completed"),
                "elapsed_ms": _live_ms(step.elapsed_ms),
            } for step in self.steps[-_LIVE_STAGE_LIMIT:]]
            elapsed = ((time.perf_counter() - self._t0) * 1000
                       if state == "active" or self._final_elapsed_ms is None else self._final_elapsed_ms)
            candidate = str(self.id).lower()
            safe_id = candidate if len(candidate) == 32 and all(c in "0123456789abcdef" for c in candidate) else "unknown"
            return {
                "id": safe_id,
                "state": _live_label(state, _LIVE_STATES, "failed"),
                "kind": _live_label(kind, _LIVE_KINDS, "request"),
                "elapsed_ms": _live_ms(elapsed),
                "stages": stages,
            }

    def finish(self, *, outcome: TurnOutcome | str | None = None,
               archiveable: bool | None = None, learnable: bool | None = None,
               replace_pending: bool = False, **fields: Any) -> TurnResult:
        """Set one terminal result and persist it now unless the App deferred it."""
        with self._lock:
            if self.result is not None and not (
                    replace_pending and self._defer_terminal and not self._terminal_written):
                return self.result
            merged = {**self._fields, **fields}   # finish() values override start values
            kind = str(merged.get("kind", "unclassified"))
            if outcome is None:
                if kind == "cancelled" or merged.get("cancelled") is True:
                    outcome = TurnOutcome.CANCELLED
                elif kind in self._FAILED_KINDS:
                    outcome = TurnOutcome.FAILED
                else:
                    outcome = TurnOutcome.COMPLETED
            elif not isinstance(outcome, TurnOutcome):
                outcome = TurnOutcome(outcome)
            if archiveable is None:
                archiveable = outcome is TurnOutcome.COMPLETED and kind not in self._NO_ARCHIVE
            if learnable is None:
                learnable = archiveable
            error_type = merged.get("error_type")
            self.result = TurnResult(outcome, kind, bool(archiveable), bool(learnable), error_type)
            self._terminal_fields = merged
            deferred = self._defer_terminal
            result = self.result
        if not deferred:
            self.finalize()
        return result

    def finalize(self) -> TurnResult:
        """Persist the current terminal result exactly once, with all stages so far."""
        with self._lock:
            if self.result is None:
                raise RuntimeError("cannot finalize an unfinished turn")
            if self._terminal_written:
                return self.result
            merged = dict(self._terminal_fields)
            outcome = self.result.outcome
            archiveable = self.result.archiveable
            learnable = self.result.learnable
            kind = self.result.kind
            duration_ms = round((time.perf_counter() - self._t0) * 1000, 1)
            meter = self._tel.energy
            energy: dict[str, float] = {}
            if self._energy_mj is not None and meter is not None:
                gpu_j = meter.joules(self._energy_mj, self._read_energy())
                if gpu_j is not None:
                    plausible = meter.plausible(gpu_j, duration_ms / 1000)
                    energy = {"gpu_j" if plausible else "gpu_j_dropped": gpu_j}
            safe_terminal = {key: merged[key] for key in (
                "route", "language", "provider", "chars", "at", "reason", "heard", "how", "why",
                "score", "answered", "label", "intent", "confidence", "failure_stage", "error_type",
            ) if key in merged}
            self.trace = {
                "event": "turn_trace",
                "schema": TRACE_SCHEMA,
                "session": self._tel.session_id,
                "turn": self.id,
                "started_at": round(self._started_at, 3),
                "duration_ms": duration_ms,
                "source": self.context.source,
                "generation": self.context.generation,
                "language_at_start": self.context.language_at_start,
                "audio_seconds": self.context.audio_seconds,
                "input_chars": self.context.input_chars,
                "outcome": outcome.value,
                "kind": kind,
                "archiveable": bool(archiveable),
                "learnable": bool(learnable),
                "marks": dict(self.marks),
                "steps": [step.as_dict() for step in self.steps],
                **energy,
                **safe_terminal,
            }
            trace = dict(self.trace)
            marks = dict(self.marks)
            self._final_elapsed_ms = duration_ms
            self._terminal_written = True
        self._tel._turn_finalized(self)
        self._tel.log("turn_trace", **{k: v for k, v in trace.items()
                                       if k not in {"event", "session"}})
        self._tel.log("turn", turn=self.id, marks=marks, trace_version=TRACE_SCHEMA,
                      outcome=outcome.value, archiveable=bool(archiveable), learnable=bool(learnable),
                      **{**merged, **energy})
        return self.result

    def cancel(self, stage: str, *, kind: str = "cancelled", **fields: Any) -> TurnResult:
        return self.finish(outcome=TurnOutcome.CANCELLED, kind=kind, archiveable=False, learnable=False,
                           replace_pending=True, at=stage, **fields)

    def fail(self, stage: str, error: BaseException | str | None = None,
             *, kind: str = "failed", **fields: Any) -> TurnResult:
        error_type = type(error).__name__ if isinstance(error, BaseException) else (str(error) if error else None)
        return self.finish(outcome=TurnOutcome.FAILED, kind=kind, archiveable=False, learnable=False,
                           replace_pending=True, failure_stage=stage, error_type=error_type, **fields)

    def ensure_finished(self, *, kind: str = "unclassified", **fields: Any) -> TurnResult:
        return self.result or self.finish(kind=kind, **fields)


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile: p95 = smallest value with >= 95% of data at or below it."""
    if not values:
        return math.nan
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def summarize(path: Path) -> dict[str, dict[str, float]]:
    """Median, p95 and count of `ms` for every event name in a log file."""
    by_event: dict[str, list[float]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if "ms" in rec:
            by_event.setdefault(rec["event"], []).append(float(rec["ms"]))
        if rec.get("event") == "turn":
            for mark, ms in rec.get("marks", {}).items():
                by_event.setdefault(f"turn.{mark}", []).append(float(ms))
    return {
        name: {"n": len(v), "p50": percentile(v, 50), "p95": percentile(v, 95), "mean": sum(v) / len(v)}
        for name, v in sorted(by_event.items())
    }


def turn_rows(path: Path) -> list[dict[str, Any]]:
    """One row per request, with the details that explain its timing.

    New logs group bound events by explicit turn ID. Unbound events and older
    logs retain the positional fallback, so existing evaluation files continue
    to work while executor-thread instrumentation is migrated incrementally.
    """
    rows: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    pending_by_turn: dict[str, list[dict[str, Any]]] = {}
    after_greeting = False
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        event = rec.get("event")
        if event == "tts" and after_greeting:
            continue
        after_greeting = event == "greeting"
        if event != "turn":
            turn_id = rec.get("turn")
            if turn_id:
                pending_by_turn.setdefault(str(turn_id), []).append(rec)
            else:
                pending.append(rec)
            continue
        turn_id = str(rec.get("turn", ""))
        events = [*pending, *pending_by_turn.pop(turn_id, [])]
        stt, llm, tts = (_first(events, name) for name in ("stt", "llm_first_token", "tts"))
        marks = rec.get("marks", {})
        rows.append({
            "source": rec.get("source", ""), "kind": rec.get("kind", ""), "audio_s": rec.get("audio_s"),
            "heard": stt.get("language"), "p": stt.get("probability"),
            "retranscribed": bool(stt.get("retranscribed")), "stt_ms": stt.get("ms"),
            "logprob": stt.get("logprob"), "compression": stt.get("compression"),
            "unclear": stt.get("unclear"), "stt_chars": stt.get("chars"),
            "llm_ms": llm.get("ms"), "provider": llm.get("provider"),
            "route": rec.get("route") or _first(events, "route").get("route"),
            "thinking_ms": _thinking_ms(llm), "thinking_chars": llm.get("thinking_chars"),
            "voice_ms": tts.get("ms"), "voice_chars": tts.get("chars"),
            "filler": marks.get("filler"), "first_audio": marks.get("first_audio"),
            "held_back": _held_back(marks), "gpu_j": rec.get("gpu_j"),
            "gpu_j_dropped": rec.get("gpu_j_dropped"),
        })
        pending = []
    return rows


def _first(events: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next((e for e in events if e.get("event") == name), {})


def _held_back(marks: dict[str, Any]) -> float | None:
    """How long the ready first sentence waited to be played (behind a filler)."""
    if marks.get("first_tts") is None or marks.get("first_audio") is None:
        return None
    return max(0.0, float(marks["first_audio"]) - float(marks["first_tts"]))


def _thinking_ms(llm: dict[str, Any]) -> float | None:
    """Time between the server's first chunk and the first word of the reply."""
    if not llm.get("thinking_chars") or llm.get("first_chunk_ms") is None or llm.get("ms") is None:
        return None
    return float(llm["ms"]) - float(llm["first_chunk_ms"])


def format_turns(rows: list[dict[str, Any]]) -> list[str]:
    def ms(v: Any) -> str:
        return "-" if v is None else f"{float(v):.0f}"

    lines = [
        "Turn by turn: 'filler' and 'first audio' count from letting go of the key (or pressing Enter);",
        "'speech', 'LLM' and '1st sentence' are how long that one step took; 'of it thinking' is",
        "the part of 'LLM' the model spent reasoning before its first word; 'held back' is how long",
        "the ready first sentence waited for a filler to finish. 'route' is the kind of request, which",
        "picks the models (agent/router.py, [llm.routes] in settings.toml). 'GPU J' is the energy the",
        "graphics card used during the request (the whole card, so other programs count too).",
        (f"{'#':>3} {'said':>6} {'heard':<11} {'speech':>7} {'route':<8} {'LLM':>6} {'of it thinking':>15} "
         f"{'provider':<15} "
         f"{'1st sentence':>13} {'filler':>7} {'held back':>10} {'first audio':>12} {'GPU J':>7}"),
    ]
    for i, r in enumerate(rows, 1):
        said = f"{r['audio_s']:.1f}s" if r["audio_s"] is not None else "typed"
        heard = "-"
        if r["heard"]:
            heard = r["heard"] + (f" {r['p']:.2f}" if r["p"] is not None else "") + ("*" if r["retranscribed"] else "")
        voice = "-" if r["voice_ms"] is None else f"{ms(r['voice_ms'])} ({r['voice_chars']} ch)"
        think = "-" if r["thinking_ms"] is None else f"{ms(r['thinking_ms'])} ({r['thinking_chars']} ch)"
        joules = "-" if r.get("gpu_j") is None else f"{float(r['gpu_j']):.1f}"
        lines.append(
            f"{i:>3} {said:>6} {heard:<11} {ms(r['stt_ms']):>7} {r.get('route') or '-':<8} {ms(r['llm_ms']):>6} "
            f"{think:>15} {r['provider'] or '-':<15} "
            f"{voice:>13} {ms(r['filler']):>7} {ms(r['held_back']):>10} {ms(r['first_audio']):>12} {joules:>7}"
        )
    if any(r["retranscribed"] for r in rows):
        lines.append("* heard in another language, so Whisper ran a second time")
    spoken = [(i, r) for i, r in enumerate(rows, 1) if r.get("logprob") is not None or r.get("unclear")]
    if spoken:
        lines += [
            "",
            "Speech recognition check (voice/clarity.py): 'confidence' is Whisper's average",
            "log-probability per token (0 = sure, below -1.0 = mostly guessing); 'repeats' is the",
            "compression ratio (ordinary text 1-1.8, above 2.4 = repeating itself).",
            f"{'#':>3} {'heard':<11} {'chars':>6} {'confidence':>11} {'repeats':>8}  result",
        ]
        for i, r in spoken:
            heard = (r["heard"] or "-") + ("*" if r["retranscribed"] else "")
            lp = "-" if r["logprob"] is None else f"{float(r['logprob']):.2f}"
            comp = "-" if r["compression"] is None else f"{float(r['compression']):.2f}"
            result = f"asked again ({r['unclear']})" if r["unclear"] else "sent to the LLM"
            lines.append(f"{i:>3} {heard:<11} {r['stt_chars'] or 0:>6} {lp:>11} {comp:>8}  {result}")
    return lines


def energy_summary(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Joules per request (p50, p95, mean, n): all requests, then each LLM provider.
    Empty when the log has no energy readings (no NVIDIA card, or an older log)."""
    groups: dict[str, list[float]] = {}
    for r in rows:
        if r.get("gpu_j") is None:
            continue
        joules = float(r["gpu_j"])
        groups.setdefault("all requests", []).append(joules)
        groups.setdefault(r.get("provider") or "no LLM", []).append(joules)
    return {
        name: {"n": len(v), "p50": percentile(v, 50), "p95": percentile(v, 95), "mean": sum(v) / len(v)}
        for name, v in groups.items()
    }


def format_energy(summary: dict[str, dict[str, float]], dropped: int = 0) -> list[str]:
    if not summary and not dropped:
        return []
    lines = [
        "GPU energy per request (gpu.py, NVML's counter; the whole card from the start to the end",
        "of the request, so a game or video at the same time counts too):",
        f"{'':32} {'n':>5} {'p50 J':>9} {'p95 J':>9} {'mean J':>9}",
    ]
    for name, s in summary.items():
        lines.append(f"{name:32} {s['n']:>5} {s['p50']:>9.1f} {s['p95']:>9.1f} {s['mean']:>9.1f}")
    if dropped:
        lines.append(f"{dropped} left out: the counter said more than the card can draw "
                     "(it does that when the card wakes from sleep; [telemetry] gpu_max_watts).")
    return lines


def newest_session(log_dir: Path) -> Path | None:
    sessions = sorted(log_dir.glob("session-*.jsonl"))   # names sort by date and time
    return sessions[-1] if sessions else None


def _main(argv: list[str], log_dir: Path = Path("logs")) -> int:
    if len(argv) > 1:
        print("usage: python -m jarvis.telemetry [logs/session-....jsonl]  (default: the newest session)")
        return 2
    if argv:
        path = Path(argv[0])
        if not path.is_file():
            print(f"No file {path}. Sessions in {log_dir}:")
            for f in sorted(log_dir.glob("session-*.jsonl")):
                print(f"  {f}")
            return 1
    else:
        path = newest_session(log_dir)
        if path is None:
            print(f"No session logs in {log_dir} yet: talk to Jarvis first.")
            return 1
    print(f"{path}\n")
    stats = summarize(path)
    print(f"{'event':32} {'n':>5} {'p50 ms':>9} {'p95 ms':>9} {'mean ms':>9}")
    for name, s in stats.items():
        print(f"{name:32} {s['n']:>5} {s['p50']:>9.1f} {s['p95']:>9.1f} {s['mean']:>9.1f}")
    rows = turn_rows(path)
    dropped = sum(1 for r in rows if r.get("gpu_j_dropped") is not None)
    energy = format_energy(energy_summary(rows), dropped)
    if energy:
        print()
        print("\n".join(energy))
    if rows:
        print()
        print("\n".join(format_turns(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
