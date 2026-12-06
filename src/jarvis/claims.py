"""Does a reply say Jarvis did something? (6 Dec 2026)

The model sometimes says an action is done when nothing ran: "The board is now displayed" with
nothing shown (6 Dec: the archive had withheld its tools), "Done, I've plotted it" with MATLAB never
started (1 Nov), a reminder "set" with no reminder (5 Dec). The app checks each plain reply (one where
no tool ran that turn) with claimed_action(). A claim nothing backs is followed by an honest line, and
the history keeps that line, so the next turn doesn't build on it (app.py, _unbacked_claim).

Narrow on purpose, because a false alarm ("I didn't do that") after a good answer is worse than a
miss. Only finished or happening-now actions by Jarvis count:

    "I've opened Chrome", "The board is now displayed", "Playing it now", "Reminder set for 5 pm",
    "I'll remind you at 5", "Done, I've plotted it"

and never offers, plans or explanations:

    "Shall I show it?", "I can open it", "If you like, I'll set a timer", "The board shows the field",
    "Hawking showed that...", "I've shown that the series converges", "A timer is set by calling start()"

English only for now: in Friday's Sinhala, "පෙන්නුවා" is "showed" for Hawking as much as for Jarvis.
"""

from __future__ import annotations

import re

# "I've", "I have", "I just", "I've just" (+ "now", "already"): a finished action, never "I opened"
# alone (that can be about last week) and never "I haven't".
_I_DID = r"\bi(?:'ve|\s+have|\s+just|'ve\s+just|\s+have\s+just)\s+(?:now\s+|already\s+|also\s+|gone\s+ahead\s+and\s+)?"
# Words a sentence may start with before the action: "Okay, playing it now."
_LEAD = r"^(?:(?:ok(?:ay)?|sure|done|great|right|alright|all right|certainly|of course|absolutely|perfect|got it|sir)[,.!]?\s+)*"
_SCREEN = r"(?:on|in|onto|up\s+on)\s+(?:the\s+|your\s+|my\s+)?(?:board|screen|window|display)\b"
_VISUAL = r"(?:lesson|board|diagram|visual|visuali[sz]ation|animation|simulation|map|3d\s+model|sketch|picture)"

CLAIMS: list[tuple[str, re.Pattern[str]]] = [(kind, re.compile(rx)) for kind, rx in [
    # Something put on the window: the board, a lesson, a diagram, the map.
    ("show", _I_DID + r"(?:displayed|shown|put|drawn|opened|pulled\s+up|brought\s+up|loaded|sketched|animated)\b"
             r"(?!\s+(?:that|how|why|you\s+(?:that|how|why))\b)[^.!?]{0,60}?" + _SCREEN),
    ("show", _I_DID + r"(?:opened|started|launched|loaded|pulled\s+up|brought\s+up|put\s+up|set\s+up|displayed|drawn|"
             r"sketched)\s+(?:a|an|the|your)\s+(?:[\w-]+\s+){0,2}?" + _VISUAL + r"\b"),
    ("show", r"\bthe\s+" + _VISUAL + r"(?:\s+is|'s|\s+has\s+been)\s+(?:now\s+)?(?:being\s+)?(?:displayed|shown|showing|open|"
             r"opened|up|drawn|ready|loaded|playing|" + _SCREEN + r")(?!\s+(?:by|as|with|when|if|that|to|in\s+(?:figure|the\s+text))\b)"),
    ("show", r"\b(?:it|this|that|everything)(?:\s+is|'s|\s+has\s+been)\s+(?:now\s+)?(?:being\s+)?"
             r"(?:(?:displayed|shown|showing|up|drawn|playing)\s+)?" + _SCREEN),
    ("show", r"\b(?:it|this|that)(?:\s+is|'s)\s+now\s+(?:displayed|showing|shown)\b"),
    ("show", r"\bhere(?:'s|\s+is|\s+are)\s+(?:it|the\s+[\w-]+(?:\s+[\w-]+)?|your\s+[\w-]+)\s+" + _SCREEN),
    ("show", _LEAD + r"(?:now\s+)?(?:displaying|showing|putting|pulling|bringing|drawing|opening|loading)\s+"
             r"(?:it|this|that|them|(?:the|a|an)\s+[\w-]+(?:\s+[\w-]+)?)\s+(?:up\s+)?(?:now\s+)?" + _SCREEN),
    ("show", _LEAD + r"(?:now\s+)?(?:opening|launching|loading|starting|pulling\s+up|bringing\s+up)\s+(?:the\s+|a\s+|an\s+|your\s+)?"
             + _VISUAL + r"\b"),
    # A reminder, timer or alarm.
    ("remind", _I_DID + r"(?:set|added|created|scheduled|made|saved)\s+(?:you\s+)?(?:a|an|the|your|that)\s+"
               r"(?:[\w-]+\s+){0,2}?(?:reminder|timer|alarm)s?\b"),
    ("remind", r"(?:" + _LEAD + r"|\byour\s+|\bthe\s+)(?:reminder|timer|alarm)(?:'s|\s+is|\s+has\s+been)?\s+(?:now\s+|all\s+)?set\b"
               r"(?!\s+(?:by|using|with|via|up)\b)"),
    ("remind", r"\bi(?:'ll|\s+will)\s+(?:make\s+sure\s+to\s+)?remind\s+you\s+(?:at|in|to|on|tomorrow|tonight|this|before|"
               r"after|about|every)\b(?!\s+(?:that|case)\b)"),
    ("remind", _LEAD + r"(?:setting|starting)\s+(?:a|an|the|your)\s+(?:[\w-]+\s+){0,2}?(?:reminder|timer|alarm)\b"),
    # Music and video.
    ("play", _I_DID + r"(?:started\s+playing|put\s+on|queued(?:\s+up)?|paused|resumed|skipped)\b"),
    ("play", _LEAD + r"now\s+playing\b"),
    ("play", _LEAD + r"playing\s+[^.!?]{1,60}?\s+(?:now|for\s+you|on\s+youtube|on\s+spotify)\b"),
    ("play", r"\b(?:it|the\s+(?:video|song|music|track|playlist))(?:\s+is|'s)\s+now\s+playing\b"),
    # Code run, a plot made.
    ("run", _I_DID + r"(?:run|ran|executed)\s+(?:it|this|that|your\s+code|the\s+(?:code|script|program|simulation|file))\b"),
    ("run", _I_DID + r"(?:plotted|graphed)\b"),
    ("run", r"\bthe\s+(?:code|script|program)\s+(?:ran|has\s+run|has\s+been\s+run|executed|has\s+finished)\b"),
    # Apps, sites, windows.
    ("open", _I_DID + r"(?:opened|launched|closed|minimi[sz]ed|maximi[sz]ed|switched\s+to)\b(?!\s+up\b)"),
    ("open", _LEAD + r"(?:now\s+)?(?:opening|launching|closing|starting)\s+[^.!?]{1,40}?\s+(?:now|for\s+you|right\s+away|right\s+now)\b"),
    # The PC itself: sound, screen, files.
    ("pc", _I_DID + r"(?:turned\s+(?:it\s+|the\s+\w+\s+)?(?:up|down|on|off)|muted|unmuted|locked|shut\s+down|restarted|"
           r"took\s+a\s+screenshot|taken\s+a\s+screenshot|(?:changed|set|increased|decreased|lowered|raised)\s+"
           r"(?:the\s+)?(?:volume|brightness|wallpaper|theme))\b"),
    ("pc", _I_DID + r"(?:saved|created|deleted|moved|renamed|copied|downloaded|installed|uninstalled)\s+(?:it|that|this|them|"
           r"(?:the|a|an|your|those|these)\s+(?:[\w.-]+\s+){0,2}?(?:file|folder|document|notes?|screenshot|pdf|image|photo|"
           r"app|program|copy))\b"),
    ("pc", _LEAD + r"(?:the\s+)?(?:volume|brightness)\s+(?:(?:is\s+)?now\s+(?:set|at|up|down|muted)|(?:set|turned)\s+(?:to|up|down))\b"),
    # Messages.
    ("send", _I_DID + r"(?:sent|emailed|texted|forwarded)\b"),
    ("send", _LEAD + r"(?:your\s+|the\s+)?(?:message|email|text)\s+(?:has\s+been\s+|is\s+|was\s+)?sent\b"),
    # Looking things up: what follows would be made up, not found.
    ("search", _I_DID + r"(?:searched|googled|looked\s+(?:it|this|that)\s+up|checked\s+(?:online|the\s+web|the\s+internet|"
               r"the\s+news|google|bing|youtube))\b"),
]]

# Sentences that aren't claims however they go on: questions, offers, conditions, instructions.
NOT_A_CLAIM = re.compile(
    r"^(?:if|when|whenever|once|after|before|unless|until|as\s+soon\s+as|should|would|could|can|shall|do\s+you|did\s+you|"
    r"want|wanna|let\s+me\s+know|tell\s+me|just\s+say|say|ask|next\s+time|in\s+(?:the\s+)?future|imagine|suppose)\b")
_CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`", re.DOTALL)
_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def sentences(reply: str) -> list[str]:
    """The reply in lower-case sentences, without code or markdown marks, straight quotes."""
    text = _CODE.sub(" ", reply or "")
    text = (text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
            .lower())
    text = re.sub(r"[*_#>|]+", " ", text)
    return [s for s in (re.sub(r"[ \t]+", " ", part).strip(" \"'-") for part in _SPLIT.split(text)) if s]


def claimed_action(reply: str) -> str | None:
    """The kind of action the reply says was done ("show", "remind", "play", "run", "open", "pc",
    "send", "search"), or None. Says nothing about whether it was really done: the app checks that."""
    for sentence in sentences(reply):
        if sentence.endswith("?") or NOT_A_CLAIM.match(sentence):
            continue
        for kind, pattern in CLAIMS:
            if pattern.search(sentence):
                return kind
    return None


__all__ = ["CLAIMS", "claimed_action", "sentences"]
