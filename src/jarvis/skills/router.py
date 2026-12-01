"""Deterministic selection of one trusted skill from an existing route decision."""

from __future__ import annotations

import math
from numbers import Real
from dataclasses import dataclass, field

from ..agent.router import INTENT_ROUTE, ROUTES, RouteDecision
from .catalog import Skill, SkillCatalog


@dataclass(frozen=True, slots=True)
class SkillDecision:
    skill: Skill
    reason: str
    confidence: float | None


@dataclass(frozen=True, slots=True)
class SkillSelector:
    catalog: SkillCatalog
    min_confidence: float = 0.6
    distress_intents: frozenset[str] = field(default_factory=lambda: frozenset({"feeling_low"}))

    def __post_init__(self) -> None:
        if (isinstance(self.min_confidence, bool) or not isinstance(self.min_confidence, Real)
                or not math.isfinite(self.min_confidence) or not 0 <= self.min_confidence <= 1):
            raise ValueError("min_confidence must be between 0 and 1")

    def select(self, route: RouteDecision) -> SkillDecision | None:
        """Choose by exact intent, then one unambiguous route; otherwise do nothing."""
        if not isinstance(route, RouteDecision) or route.route not in ROUTES:
            return None
        if route.route == "talk" or route.intent in self.distress_intents:
            return None
        if route.confidence is not None:
            confidence = route.confidence
            if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
                    or not math.isfinite(confidence) or not 0 <= confidence <= 1
                    or confidence < self.min_confidence):
                return None
        if route.intent:
            if route.intent not in INTENT_ROUTE or INTENT_ROUTE[route.intent] != route.route:
                return None
            intent_matches = [skill for skill in self.catalog.skills if route.intent in skill.intents]
            if len(intent_matches) == 1:
                return SkillDecision(intent_matches[0], f"intent {route.intent}", route.confidence)
            if len(intent_matches) > 1:
                return None
        route_matches = [skill for skill in self.catalog.skills if route.route in skill.routes]
        if len(route_matches) == 1:
            return SkillDecision(route_matches[0], f"route {route.route}", route.confidence)
        return None
