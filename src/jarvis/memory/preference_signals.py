"""Conservative user-provided labels for the local preference learner.

Only presentation choices are labels. Quoted examples, reported preferences,
assistant replies, inferred personality and permission changes are not training
signals. The caller supplies *user* text and associates feedback with the prior
request; this module never tries to learn facts from an assistant's answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal


Scope = Literal["durable", "session", "turn", "feedback"]
Source = Literal["statement", "correction"]


@dataclass(frozen=True)
class PreferenceSignal:
    key: str
    value: float | str
    scope: Scope
    source: Source = "statement"
    explicit: bool = True
    evidence: str = ""


_DURABLE = re.compile(
    r"\b(?:i (?:really )?(?:prefer|like|love|dislike|hate|would prefer|do not like|don't like)|"
    r"i'd prefer|my preference is|always|never|from now on|by default|every time)\b|"
    r"(?:මම|මට).{0,80}කැමති|හැමවෙලේම|\b(?:mama|mata)\b.{0,80}\bkamathi\b|\bhamawelawema\b")
_TURN = re.compile(
    r"\b(?:for (?:this|the next) (?:answer|reply|question|example|request)|this time|"
    r"right now|just this once|only this time)\b|මේ සැරේ|මේ පාර|මේ උත්තර|මෙවර|"
    r"\b(?:me para|me answer ekata|me uththareta)\b")
_SESSION = re.compile(
    r"\b(?:for (?:this|the current) (?:session|conversation|chat)|today|tonight|for now|"
    r"during this (?:session|conversation|chat))\b|අදට|මේ කතාව|\bdanata\b")
_PREFIX = re.compile(r"^(?:(?:jarvis|friday)[,:]?\s+)?(?:please\s+)?")
_LEAD = re.compile(
    r"^(?:i (?:really )?(?:prefer|like|love|dislike|hate|would prefer|want|need|do not like|"
    r"don't like|do not want|don't want)|i'd (?:prefer|like)|my preference is|"
    r"always|never|from now on|by default|every time|(?:do not|don't|stop|avoid)\b|"
    r"(?:can|could|would|will) you\b|answer\b|reply\b|speak\b|talk\b|explain\b|"
    r"give\b|use\b|include\b|keep\b|make\b|show\b|teach\b|draw\b)|"
    r"^(?:මම|මට|හැමවෙලේම|සිංහලෙන්|ඉංග්‍රීසියෙන්|දෙමළෙන්)|"
    r"^(?:mama|mata|hamawelawema)\b")
_NEGATIVE_LEAD = re.compile(
    r"^(?:i (?:dislike|hate|don't like|do not like|don't want|do not want)|"
    r"(?:do not|don't|never|avoid|stop)\b)")
_ANSWER = re.compile(r"\b(?:answers?|replies|reply|responses?|explanations?|explain|answering)\b|"
                     r"උත්තර|පිළිතුරු|පැහැදිලි|\b(?:uththara|uththare|uththareta|uththarayak)\b")
_TARGETS = {
    "answer_detail": re.compile(r"\b(?:detailed|detail|in depth|thorough|comprehensive|long|longer|"
                                r"short|shorter|brief|concise)\b|විස්තර|කෙටි|දිග|\b(?:keti|visthara|diga)\b"),
    "step_by_step": re.compile(r"\bstep[ -]by[ -]step\b|\bone step at a time\b|"
                               r"\bshow (?:the |your )?working\b|පියවරෙන්\s*පියවර"),
    "visual": re.compile(r"\b(?:visuals?|visuali[sz]ations?|visually|diagrams?|animations?|pictures?|"
                         r"charts?|sketches?|3d)\b|රූප|රූපසටහන්|ඇනිමේෂන්|පින්තූර"),
    "examples": re.compile(r"\bexamples?\b|උදාහරණ"),
    "equations": re.compile(r"\b(?:equations?|formulas?|mathematical notation)\b|සමීකරණ|සූත්‍ර"),
}
_CONCISE = re.compile(r"\b(?:short|shorter|brief|concise)\b|කෙටි|\bketi\b")
_FEEDBACK = re.compile(
    r"^(?:(?:that|it|your (?:answer|reply|explanation)) (?:is|was)\s+)?"
    r"(?:too (?:long|short|detailed|brief|complicated)|(?:more|fewer|less|no) "
    r"(?:detail|examples?|equations?|formulas?|diagrams?|animations?|visuals?)\b)|"
    r"^(?:උත්තරේ|උත්තරය).{0,20}වැඩියි|^තව\s*උදාහරණ|"
    r"^(?:uththare|uththaraya)\b.{0,20}\bw(?:e|a)di\b|^thawa\s+examples?\b")
_LANGUAGES = {
    "en": r"english|ඉංග්‍රීසි(?:යෙන්)?",
    "si": r"sinhala|sinhalese|සිංහල(?:ෙන්)?",
    "ta": r"tamil|දෙමළ(?:ෙන්)?|தமிழ்|தமிழில்",
}


def _unquoted(text: str) -> str:
    text = re.sub(r"```[\s\S]*?```|`[^`]*`", " ", text)
    text = re.sub(r'"[^"\n]*"|“[^”\n]*”|‘[^’\n]*’|(?<!\w)\'[^\'\n]*\'(?!\w)', " ", text)
    return text.replace("’", "'")


def _scope(text: str, *, feedback: bool) -> Scope:
    if _TURN.search(text):
        return "turn"
    if _SESSION.search(text):
        return "session"
    if _DURABLE.search(text):
        return "durable"
    return "feedback" if feedback else "turn"


def _negated(text: str, start: int, end: int) -> bool:
    before, after = text[:start], text[end:]
    local = bool(re.search(
        r"\b(?:no|not|without|avoid|never|don't|do not|fewer|less)\s+"
        r"(?:(?:any|more|too|many|much|the|using|use|include|give|me|a|an|like|want|have|to)\s+){0,5}$|"
        r"නැතුව\s*$|\bepa\s*$", before))
    suffix = bool(re.match(r"\s*(?:එපා|නැතුව|කැමති\s*(?:නෑ|නැහැ)|epa\b|kamathi\s+na\b)", after))
    global_negative = bool(_NEGATIVE_LEAD.search(text) or re.search(
        r"කැමති\s*(?:නෑ|නැහැ)|\bkamathi\s+(?:na|ne|naha)\b", text))
    # A negative preference followed by an explicit local negative is ambiguous
    # ("I don't like no diagrams"); decline rather than invent a preference.
    return local or suffix or global_negative


def _language_matches(text: str) -> list[tuple[int, str]]:
    matches = []
    action = r"(?:answers?|replies|reply|speak|talk|explanations?|explain|respond|communicate)"
    for code, language in _LANGUAGES.items():
        lang = rf"(?:{language})"
        patterns = [rf"\b{action}\b(?:\s+\w+){{0,3}}?\s+(?:in|using)\s+{lang}",
                    rf"{lang}\s+(?:{action})\b",
                    rf"\bi (?:prefer|like|would prefer)\s+{lang}\s*[.!?]*$",
                    rf"{lang}\s*(?:වලින්|භාෂාවෙන්|walin)?\s*(?:උත්තර|පිළිතුරු|කතා|uththara|katha)",
                    rf"{lang}\s+பதில்"]
        for pattern in patterns:
            for found in re.finditer(pattern, text):
                # Find the language itself so a leading "don't speak in X" is
                # recognised as negative, without choosing a replacement.
                label = re.search(lang, found.group())
                start = found.start() + label.start()
                end = found.start() + label.end()
                if not _negated(text, start, end):
                    matches.append((start, code))
    return sorted(set(matches))


def extract_preference_signals(text: str) -> list[PreferenceSignal]:
    """Extract explicit presentation preferences from one user utterance.

    One-off and session-scoped labels are marked so callers do not turn them into
    permanent preferences. ``feedback`` labels describe the preceding reply,
    while durable labels describe the user's general preference. A plain subject
    request such as "explain diagrams" supplies no preference label.
    """
    if not isinstance(text, str):
        return []
    raw = " ".join(text[:6000].strip().split())
    if raw.endswith("?"):
        return []
    clean = _unquoted(raw).casefold()
    # Questions *about* preferences or reported speech are not declarations.
    if re.match(r"^(?:do|did|would|could|can|what|why|whether|does)\s+(?:i|he|she|they|we)\b", clean):
        return []
    if re.match(r"^(?:what|why|how|which|who|when|where)\b", clean):
        return []
    clauses = re.split(r"[;.!?]+|\b(?:but|however|instead)\b", clean)
    inherited_scope: Scope | None = None
    signals: dict[tuple[str, Scope], PreferenceSignal] = {}
    for clause in clauses:
        clause = clause.strip(" ,:")
        if not clause:
            continue
        scoped_clause = clause
        # A topic prefix is permitted only before an explicit first-person or
        # imperative declaration, e.g. "For maths, I prefer worked examples".
        clause = re.sub(r"^for [^,]{1,80},\s*", "", clause)
        clause = _PREFIX.sub("", clause).strip()
        feedback = bool(_FEEDBACK.search(clause))
        leading = bool(_LEAD.search(clause))
        if not leading and not feedback:
            if inherited_scope is None or not re.match(r"^(?:and\s+)?(?:no|not|without|more|fewer|less)\b", clause):
                continue
        scope = _scope(scoped_clause, feedback=feedback)
        if scope == "turn" and inherited_scope is not None and not leading and not feedback:
            scope = inherited_scope
        if scope == "durable":
            inherited_scope = scope
        source: Source = "correction" if feedback else "statement"
        for key, target in _TARGETS.items():
            for found in target.finditer(clause):
                before = clause[:found.start()]
                # Mentions of a topic are not preferences for that format.
                if re.search(r"\b(?:about|meaning of|definition of)\s+(?:\w+\s+){0,2}$", before):
                    continue
                if key == "answer_detail" and not (_ANSWER.search(clause) or feedback):
                    continue
                if key == "answer_detail" and found.group() in ("long", "short") and not feedback:
                    # "Long division" and "short circuit" are subjects, not
                    # evidence of a preferred answer length.
                    adjacent = re.match(r"\s+(?:answers?|replies|responses?|explanations?)\b", clause[found.end():])
                    after_answer = re.search(r"\b(?:answers?|replies|responses?|explanations?)\s+"
                                             r"(?:(?:that|are|is|to|be|should)\s+){0,4}$", before)
                    if not adjacent and not after_answer:
                        continue
                if key != "answer_detail" and not feedback:
                    # Ordinary requests to explain a topic aren't style labels.
                    if not _DURABLE.search(clause) and not re.search(
                        r"\b(?:use|include|give|with|without|more|fewer|less|no|draw|show)\b|"
                        r"දෙන්න|පෙන්නන්න|එපා|\b(?:denna|pennanna|epa)\b", clause):
                        continue
                value = 0.0 if key == "answer_detail" and _CONCISE.search(found.group()) else 1.0
                if _negated(clause, found.start(), found.end()):
                    value = 1.0 - value
                if feedback and (re.search(r"\btoo\s*$", before) or re.search(r"වැඩියි|\bw(?:e|a)di\b", clause)):
                    value = 1.0 - value
                signals[key, scope] = PreferenceSignal(key, value, scope, source, evidence=raw[:500])
        for _, language in _language_matches(clause):
            signals["language", scope] = PreferenceSignal("language", language, scope, source, evidence=raw[:500])
    return list(signals.values())
