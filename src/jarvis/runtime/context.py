"""Privacy-safe contracts for one request moving through Jarvis.

These objects deliberately contain metadata only. User text, reply text,
prompts, raw audio, tool arguments and retrieved memory excerpts do not belong
in a turn trace.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TurnOutcome(str, Enum):
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class TurnStage(str, Enum):
    RECEIVED = "received"
    TRANSCRIBED = "transcribed"
    LANGUAGE = "language"
    MEMORY = "memory"
    ROUTED = "routed"
    MODEL = "model"
    TOOL = "tool"
    OUTPUT = "output"
    ARCHIVE = "archive"


@dataclass(frozen=True)
class TraceStep:
    sequence: int
    stage: TurnStage
    elapsed_ms: float
    status: str = "completed"
    data: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "stage": self.stage.value,
            "elapsed_ms": self.elapsed_ms,
            "status": self.status,
            **self.data,
        }


@dataclass
class TurnContext:
    id: str
    source: str
    generation: int = 0
    language_at_start: str = ""
    audio_seconds: float | None = None
    input_chars: int | None = None


@dataclass(frozen=True)
class TurnResult:
    outcome: TurnOutcome
    kind: str
    archiveable: bool
    learnable: bool
    error_type: str | None = None


__all__ = ["TraceStep", "TurnContext", "TurnOutcome", "TurnResult", "TurnStage"]
