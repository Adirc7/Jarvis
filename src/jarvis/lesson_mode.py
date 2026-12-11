"""Lesson mode: Jarvis teaches step by step while his window shows each step.

    "explain entropy"   Jarvis answers, and offers when a picture would help: "Want me to show it?"
    "yes"               one model call plans the lesson (JSON, knowledge/lessons.py); SymPy works out the
                        graphs and Wikipedia gives the pictures; then each step is spoken while the window
                        shows its visual (ui/lesson.js)
    "show me", "visualise it", or any request to see something: the same, on what you asked
    "next", "back", "again", "pause", "continue", "from the start", or the window's buttons

The lesson plays beside the one-request-at-a-time lock, with its own stop: a question
asked in the middle pauses it (Jarvis answers; "continue" carries on), a button press
stops the step being spoken at once, and push-to-talk or the kill switch stop it like
any speech.
"""

from __future__ import annotations

import asyncio
import html
import json
import re
import time
from typing import Any

from .agent.llm import LLMUnavailable
from .knowledge.grounding import (
    Source,
    SourceCache,
    for_window,
    gather_sources,
    needs_lookup,
    quick,
    sources_block,
    topic_query,
)
from .knowledge.lessons import (
    Lesson,
    PlanError,
    PlanUnsure,
    lesson_for_the_model,
    learning_lesson,
    parse_plan,
    plan_prompt,
    resolve,
    sketch_html,
    sketch_prompt,
)
from .language import normalize
from .said import unavailable
from .state import Mode

OFFER_NOTE = ("Jarvis's window can show a visual lesson: he explains step by step while it shows simulations, 3D "
              "graphs, diagrams and pictures. If seeing it would make this clearer, end your answer with one short "
              "question offering it, in the reply's language (\"Want me to show it?\"), and don't describe the "
              "visual. If the user asks to see, visualise, simulate, animate or draw something, call show_lesson.")
GROUP_NOTE = ("show_lesson to teach it visually in Jarvis's window (he explains step by step while it shows "
              "simulations, 3D graphs, diagrams or pictures) when the user wants to see something")
LESSON_SPEC = {"type": "function", "function": {
    "name": "show_lesson",
    "description": ("Teach something visually in Jarvis's window: Jarvis explains it step by step while the window "
                    "shows simulations, 3D graphs, diagrams or pictures. Use it when the user asks to see, "
                    "visualise, simulate, animate or draw something, or says yes to your offer to show it."),
    "parameters": {"type": "object", "properties": {
        "topic": {"type": "string", "maxLength": 160,
                  "description": "what to teach, as the user means it (e.g. 'entropy in a gas', 'how a lens works')"},
        "focus": {"type": "string", "maxLength": 200,
                  "description": "optional: the part to show, or what the user found hard"}},
        "required": ["topic"]}}}
VISUAL_WORDS = re.compile(
    r"\bshow\b|visuali[sz]|picture|diagram|simulat|animat|\b3d\b|three d|\bdraw|illustrat|demonstrat|"
    r"pennanna|penanna|පෙන්නන්න|පෙන්වන්න", re.IGNORECASE)
# Clear visual requests open a lesson directly. The model can still plan the lesson, but it no longer has
# to decide whether to open the window in the first place.
VISUALISE = re.compile(
    r"\b(?:visuali[sz]e|animate|simulate|visually|draw|illustrate|demonstrate)\b|"
    r"\b(?:show|create|make)\b.{0,60}\b(?:diagram|picture|animation|simulation|visuali[sz]ation)\b|"
    r"\b(?:show|teach|explain|open)\b.{0,100}\b(?:visually|in 3d|in three d|"
    r"(?:in|on) (?:(?:the|my|your) )?(?:jarvis(?: s)? )?(?:window|screen|visual environment))\b|"
    r"\b(?:in 3d|in three d|visual environment)\b|"
    r"\bwindow eke\b.{0,60}\b(?:pennanna|penanna|pennala)\b|"
    r"\bvisual(?:ly)?\s+(?:karala|krla)\s+penn(?:anna|ala)\b|"
    r"\b(?:animation|simulation)\s+ekak\b|"
    r"වින්ඩෝ එකේ පෙන්නන්න|විෂුවලයිස්|ඇනිමේෂන් එකක්|සිමියුලේෂන් එකක්|පින්තූරයකින් පෙන්නන්න",
    re.IGNORECASE)
NON_LESSON = re.compile(
    r"\b(?:matlab|octave|simulink|python|news|youtube|bing|video|song)\b|මැට්ලැබ්|"
    r"\b(?:run|execute|write|generate|debug)\b.{0,40}\b(?:code|script|program)\b|"
    r"\b(?:news|weather)\b.{0,60}\bmap\b|\bmap\b.{0,60}\b(?:news|weather)\b|"
    r"\b(?:show|open|display|pull up|bring up)\b.{0,60}\bmap\b|"
    r"\bmap\b.{0,60}\b(?:show|open|display|window|screen)\b|"
    r"\b(?:forecast|headlines|radar)\b|සිතියම|කාලගුණ|ප්‍රවෘත්ති|ප්රවෘත්ති",
    re.IGNORECASE)
NO_VISUAL = re.compile(
    r"\b(?:don t|dont|do not|never|no need to|avoid)\s+(?:please\s+)?"
    r"(?:visuali[sz]\w*|animat\w*|simulat\w*|draw\w*|illustrat\w*|demonstrat\w*|show\w*)\b|"
    r"\b(?:no|without)\s+(?:(?:a|an|any|the)\s+)?"
    r"(?:visuali[sz]\w*|animations?|simulations?|diagrams?|pictures?|visuals?)\b|\bepa\b|එපා",
    re.IGNORECASE)
# "show me", "visualise it", "can you show that in 3D": a short request to see what was just explained
SHOW_IT = re.compile(
    r"^(?:(?:ok|okay|yes|sure|now|so|please|jarvis|friday|can you|could you|will you|would you)\s+)*"
    r"(?:show|visuali[sz]e|animate|simulate|draw|demonstrate|picture)\s+(?:it|that|this|me|us)"
    r"(?:\s+(?:it|that|this|please|visually|in 3d|in three d|on (?:the )?(?:screen|window)|to me|for me|now|then))*$")
SHOW_IT_SI = {"pennanna", "penanna", "eka pennanna", "meka pennanna", "පෙන්නන්න", "ඒක පෙන්නන්න", "මේක පෙන්නන්න",
              "පෙන්වන්න", "ඒක පෙන්වන්න"}
# 6 Dec: "Would you like me to display that visual now?" wasn't seen as an offer, so "yes please" went to
# the model with no tools, and it said "The board is now displayed" with nothing shown.
OFFERED = re.compile(
    r"(?:want|shall|should|would you like|like|may|can i|could i)\b[^?.!]{0,40}?\b(?:show|display|"
    r"visuali[sz]e|draw|animate|simulate|demonstrate|illustrate|sketch|plot|see it|see this|see that|"
    r"put (?:it|this|that) on|open (?:a |the )?(?:lesson|board|visual)|"
    r"(?:a |the )?(?:diagram|visual|animation|simulation|picture|illustration|lesson))\b[^?]{0,80}\?\s*$|"
    r"(?:පෙන්නන්න|පෙන්වන්න)[^?]{0,30}\?\s*$",
    re.IGNORECASE)
YES_WORDS = {"yes", "yeah", "yep", "yup", "ya", "yah", "sure", "ok", "okay", "alright", "please", "definitely",
             "absolutely", "course", "ow", "ou", "ov", "hari", "ha", "හා", "ඔව්", "හරි", "ඔව", "pennanna",
             "පෙන්නන්න"}
YES_PHRASES = ("go ahead", "do it", "show me", "show it", "let s see", "let s do it", "why not", "of course",
               "i d like that", "that would help")
NO_WORDS = {"no", "nah", "nope", "don", "dont", "later", "skip", "epa", "එපා", "නෑ", "naa", "na", "not"}
FILLER = {"jarvis", "friday", "please", "ok", "okay", "so", "now", "um", "uh", "hey"}
CONTROLS = {
    "next": {"next", "next step", "next one", "next please", "and then", "what next", "what s next", "move on",
             "ilanga", "ilangata", "ilanga eka", "ඊළඟ", "ඊළඟට", "ඊළඟ එක", "ඉස්සරහට", "issarahata"},
    "prev": {"back", "go back", "previous", "previous step", "previous one", "step back", "the step before",
             "aapahu", "apahu", "kalin eka", "ආපහු", "කලින් එක"},
    "again": {"again", "repeat", "repeat that", "say that again", "say it again", "once more", "one more time",
              "aye", "aaye", "ayeth", "aye kiyanna", "ආයේ", "ආයෙත්", "ආයේ කියන්න"},
    "restart": {"start again", "from the start", "from the beginning", "start over", "restart", "mula indan",
                "මුල ඉඳන්"},
    "pause": {"pause", "stop", "wait", "hold on", "hang on", "one moment", "nawaththanna", "poddak inna", "inna",
              "නවත්තන්න", "පොඩ්ඩක් ඉන්න", "ඉන්න"},
    "play": {"continue", "resume", "play", "go on", "carry on", "keep going", "go ahead", "digatama", "දිගටම"},
}
WORDS = {
    "planning": {"en": "Let me draw that for you.", "si": "මම ඒක ඔයාට පෙන්නන්නම්.",
                 "ta": "நான் அதை வரைந்து காட்டுகிறேன்."},
    "failed": {"en": "Sorry, I couldn't put that lesson together. Ask me again, or ask about one part of it.",
               "si": "සමාවෙන්න, මට ඒ පාඩම හදන්න බැරි වුණා. ආයෙත් අහන්න, නැත්නම් එක කොටසක් ගැන අහන්න.",
               "ta": "மன்னிக்கவும், அந்தப் பாடத்தை உருவாக்க முடியவில்லை. மீண்டும் கேளுங்கள்."},
    "unsure": {"en": "I couldn't find reliable information on that, so I won't draw something that might be wrong. "
                     "Tell me a bit more about it, or ask me to search the web.",
               "si": "ඒ ගැන විශ්වාස කරන්න පුළුවන් තොරතුරු මට හම්බ වුණේ නෑ, ඒ නිසා වැරදි වෙන්න පුළුවන් දෙයක් මම අඳින්නේ "
                     "නෑ. ඒ ගැන තව ටිකක් කියන්න, නැත්නම් web එකේ හොයන්න කියන්න.",
               "ta": "அதைப் பற்றி நம்பகமான தகவல் கிடைக்கவில்லை, அதனால் தவறாக இருக்கக்கூடியதை வரைய மாட்டேன். "
                     "இன்னும் கொஞ்சம் சொல்லுங்கள், அல்லது இணையத்தில் தேடச் சொல்லுங்கள்."},
    "no_window": {"en": "My window isn't running, so I can't show it here.",
                  "si": "මගේ වින්ඩෝ එක වැඩ කරන්නේ නෑ, ඒ නිසා පෙන්නන්න බෑ.",
                  "ta": "என் சாளரம் இயங்கவில்லை, அதனால் காட்ட முடியாது."},
    "done": {"en": "That's the whole picture. Ask me about any part of it, or say again.",
             "si": "ඔන්න ඒ තමයි මුළු කතාව. ඕනම කොටසක් ගැන අහන්න.",
             "ta": "அவ்வளவுதான். எந்தப் பகுதியைப் பற்றியும் கேளுங்கள்."},
    "end": {"en": "That was the last step.", "si": "ඒ තමයි අන්තිම පියවර.", "ta": "அதுதான் கடைசி படி."},
}


class LessonToken:
    """Stops a lesson: by its own stop (a button, a new question) or the turn's (push-to-talk, the kill switch)."""

    def __init__(self, base):
        self.base, self.stopped = base, False

    @property
    def cancelled(self) -> bool:
        return self.stopped or self.base.cancelled


def lesson_action(text: str) -> str | None:
    """'next', 'again', 'pause'... if the words are only a lesson control."""
    words = normalize(text).split()
    while words and words[0] in FILLER:
        words = words[1:]
    while words and words[-1] in FILLER:
        words = words[:-1]
    said = " ".join(words)
    return next((action for action, phrases in CONTROLS.items() if said in phrases), None)


def said_yes(text: str) -> bool:
    said = " ".join(normalize(text).split())
    words = said.split()
    if not words or len(words) > 6 or any(w in NO_WORDS for w in words):
        return False
    return words[0] in YES_WORDS or any(said.startswith(p) for p in YES_PHRASES)


def asks_to_see_it(text: str) -> bool:
    said = " ".join(normalize(text).split())
    return bool(SHOW_IT.match(said)) or said in SHOW_IT_SI


def wants_visual(text: str) -> bool:
    """A clear request for a visual lesson, except requests handled by another window/tool."""
    said = " ".join(normalize(text).split())
    if (len(said.split()) < 2 or not VISUALISE.search(said)
            or NON_LESSON.search(said) or NO_VISUAL.search(said)):
        return False
    # A named 3D model with an explorer command belongs to the parts explorer, not a lesson.
    from .explore_mode import OPEN_WORDS
    from .knowledge.explore_models import model_for
    return not (model_for(said) is not None and OPEN_WORDS.search(said))


class LessonMode:
    """Part of App (app.py): the lesson's state, planning, playing and controls."""

    def _init_lessons(self) -> None:
        self.lesson: Lesson | None = None
        self.lesson_id = 0
        self.lesson_index = 0                 # the step shown now
        self._lesson_spoken = -1              # the last step said all the way through
        self.lesson_playing = False
        self._lesson_task: asyncio.Task | None = None
        self._lesson_token: LessonToken | None = None
        self._offer: tuple[str, str] | None = None      # (question, reply) when Jarvis offered to show it
        self._teachable: tuple[str, str] | None = None  # the last explanation, for "show me"
        self._last_route = ""
        self._sketch_fixes: set[int] = set()
        self._lesson_question = ""
        self._lesson_sources_cache = SourceCache()      # topic -> what was looked up, for an hour

    def _lesson_words(self, key: str) -> str:
        options = WORDS[key]
        return options.get(self.lang.current.code, options["en"])

    # ---- deciding -------------------------------------------------------------------------
    def _lesson_noted(self, question: str, reply: str) -> None:
        """After every reply: did Jarvis offer to show it? Was it an explanation worth showing?"""
        self._offer = (question, reply) if OFFERED.search(reply[-240:]) else None
        if self._last_route in ("teach", "maths") or self._offer:
            self._teachable = (question, reply)

    async def _lesson_turn(self, text: str, turn, token, *, source: str = "keyboard") -> str | None:
        """A lesson control, a yes to the offer, or a direct visual request; None for anything else
        (a question in the middle of a lesson pauses it, and Jarvis answers it)."""
        offer, self._offer = self._offer, None
        if self.lesson is not None and self.panel == "lesson" and (action := lesson_action(text)):
            return await self._lesson_control(action, turn)
        if self._wants_matlab_run(text):
            self._pause_lesson("question")
            return None
        if offer is not None and said_yes(text) and self.view is not None:
            return await self._lesson(offer[0], offer[1], text, turn, token, how="offer")
        if self._teachable is not None and self.view is not None and asks_to_see_it(text):
            question, reply = self._teachable
            return await self._lesson(question, reply, text, turn, token, how="asked")
        if (self.view is not None and self.panel != "problem"
                and source not in ("explorer", "problem") and wants_visual(text)):
            last = self.history[-1]["content"] if self.history and self.history[-1]["role"] == "assistant" else ""
            context = last if re.search(r"\b(?:it|this|that|these|those|same|above|earlier)\b", normalize(text)) else ""
            return await self._lesson(text, context, text, turn, token, how="direct")
        self._pause_lesson("question")
        return None

    def _visual_offered(self, text: str, route: str) -> bool:
        """Offer show_lesson to the model this turn? Only with a window to show it in."""
        return self.view is not None and (route in ("teach", "maths") or bool(VISUAL_WORDS.search(text))
                                          or self.panel == "lesson" or self._yes_to_last_explanation(text))

    def _asks_to_see(self, text: str) -> bool:
        """The user wants to see it: words for showing (even half heard: Whisper wrote "show
        individualizing" for "show visualizing", 6 Dec), or a yes right after an explanation."""
        return bool(VISUAL_WORDS.search(text)) or self._yes_to_last_explanation(text)

    def _yes_to_last_explanation(self, text: str) -> bool:
        """"Yes please" just after an explanation: its last line may offer a visual in words OFFERED
        doesn't know, so the model gets show_lesson and can keep its word."""
        last = self.history[-1] if self.history else None
        return (self._teachable is not None and said_yes(text) and last is not None
                and last.get("role") == "assistant" and last.get("content") == self._teachable[1])

    async def _lesson_from_tool(self, arguments: str, text: str, turn, token,
                                found: list[Source] | None = None) -> str:
        """The model called show_lesson; `found` is what it looked up in the same turn (look_up, a web page)."""
        try:
            args = json.loads(arguments or "{}")
        except ValueError:
            args = {}
        topic = str(args.get("topic") or text).strip()[:160]
        focus = str(args.get("focus") or "").strip()[:200]
        resolved_topic = topic + (f" (focus: {focus})" if focus else "")
        question = resolved_topic if asks_to_see_it(text) or said_yes(text) else text
        context = self.history[-1]["content"] if self.history and self.history[-1]["role"] == "assistant" else ""
        context = f"Original user request: {text[:700]}\nResolved visual topic: {resolved_topic}\n{context}"
        return await self._lesson(question, context, text, turn, token, how="tool", found=found,
                                  query=topic_query(topic))

    # ---- looking it up --------------------------------------------------------------------------
    async def _lesson_sources(self, question: str, context: str, query: str, lang, token,
                              found: list[Source] | None) -> list[Source]:
        """What the lesson rests on: what the model already looked up this turn, a recent lookup of the same
        topic, or a quick one now (Wikipedia; papers or the web when they fit), while the intro is spoken."""
        if found:
            self._flag_injection(sources_block(found), ["research"])
            return list(found)
        query = query or topic_query(question)
        if (not self.settings.get("lessons.look_up", True) or not needs_lookup(query)
                or learning_lesson(question, context, lang.name) is not None):
            return []
        cached = self._lesson_sources_cache.get(query)
        started = time.perf_counter()
        if cached is None:
            research = quick(getattr(self.info, "research", None))
            search = getattr(self.web, "search_pages", None) if self.web is not None else None
            sources = await gather_sources(query, research, search,
                                           budget_s=float(self.settings.get("lessons.look_up_seconds", 4.0)))
            self._lesson_sources_cache.put(query, sources)
        else:
            sources = cached
        self.telemetry.log("lesson_sources", kinds=[s.kind for s in sources], n=len(sources), cached=cached is not None,
                           ms=round((time.perf_counter() - started) * 1000))
        if sources and not token.cancelled:
            self._flag_injection(sources_block(sources), ["research"])
            self._show("action", tool="look_up", status="done",
                       text="Read " + "; ".join(s.cite() for s in sources[:3]))
        return sources

    @staticmethod
    def _sources_shown(lesson: Lesson, sources: list[Source]) -> list[dict]:
        """The sources under the lesson: the ones the planner says it used (all of them if it didn't say)."""
        if lesson.grounding != "sources" or not sources:
            return []
        picked = [sources[n - 1] for n in dict.fromkeys(lesson.used) if n <= len(sources)]
        return for_window(picked or sources)

    @staticmethod
    def _sources_for_answer(sources: list[Source]) -> str:
        return "\n\n".join(f"{s.cite()} ({s.url}):\n{s.text}" for s in sources)

    # ---- planning -----------------------------------------------------------------------------
    async def _lesson(self, question: str, context: str, text: str, turn, token, how: str,
                      found: list[Source] | None = None, query: str = "") -> str:
        from .app import ToolSaid
        lang = self.lang.current
        if self.view is None:
            return await self._tool_reply(text, ToolSaid("lesson_no_window", self._lesson_words("no_window")),
                                          turn, token)
        self._stop_lesson_task()
        if not self.view.viewers:                   # open the window now: it's ready by the time the plan is
            try:
                self._open_window(self.view.url)
            except Exception as exc:  # noqa: BLE001 - no browser: the plan still goes to /lesson
                self.out(f"[window] couldn't open it ({type(exc).__name__})")
        self.state.mode = Mode.THINKING
        started = time.perf_counter()
        intro = asyncio.create_task(self.sink.say(self._lesson_words("planning"), lang, token))
        sources: list[Source] = []
        try:
            sources = await self._lesson_sources(question, context, query, lang, token, found)
            if token.cancelled:
                await intro
                self._cancelled(turn, "lesson_plan")
                return ""
            lesson = await self._plan_lesson(question, context, lang, token, sources)
        except PlanUnsure as exc:
            await intro
            self.telemetry.log("lesson_unsure", how=how, sources=len(sources), reason=exc.reason[:200])
            if sources and not token.cancelled:        # say what was found, in words, rather than draw a guess
                self.state.mode = Mode.IDLE
                return await self._answer_from(text, [("research", self._sources_for_answer(sources))], turn,
                                               token, "teach")
            self._bypass_personalization("No reliable source for the lesson; the current message is a built-in line.")
            return await self._tool_reply(text, ToolSaid("lesson_unsure", self._lesson_words("unsure")), turn, token)
        except (PlanError, LLMUnavailable) as exc:
            self._bypass_personalization("Lesson planning failed; the current message is a built-in fallback.")
            await intro
            self.telemetry.log("lesson_error", how=how, error=f"{type(exc).__name__}: {exc}"[:300])
            if isinstance(exc, LLMUnavailable) and exc.why in ("limit", "busy"):
                # the online models are resting (lessons don't use the local one): say when to ask again
                return await self._tool_reply(text, ToolSaid("lesson_models_busy", unavailable(exc, lang.code)),
                                              turn, token)
            return await self._tool_reply(text, ToolSaid("lesson_failed", self._lesson_words("failed")), turn, token)
        finally:
            if self.state.mode == Mode.THINKING:
                self.state.mode = Mode.IDLE
        await intro
        if token.cancelled:
            self._cancelled(turn, "lesson_plan")
            return ""
        lesson.sources, lesson.checked = self._sources_shown(lesson, sources), len(sources)
        self.lesson, self.lesson_id = lesson, self.lesson_id + 1
        self._lesson_question = question
        self.lesson_index, self._lesson_spoken, self._sketch_fixes = 0, -1, set()
        self.panel = "lesson"
        self._show("lesson", id=self.lesson_id, **lesson.as_data())
        summary = lesson_for_the_model(lesson)
        self._teachable = (question, summary)
        self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": summary}]
        if self.memory.enabled and self.settings.get("memory.keep_conversation", True):
            self.memory.set_recent(self.history[-24:])           # HISTORY_TURNS * 2, as app.py keeps
            self.memory.save()
        kinds = [s.visual["kind"] + (f":{s.visual['name']}" if s.visual.get("name") else "")
                 for s in lesson.steps if s.visual]
        turn.finish(kind="lesson", how=how, steps=len(lesson.steps), visuals=kinds, notes=lesson.notes[:6],
                    grounding=lesson.grounding, sources=[s["kind"] for s in lesson.sources],
                    provider=self.llm.last_provider, ms=round((time.perf_counter() - started) * 1000),
                    language=lang.code)
        self._start_lesson_task(0)
        return f"{lesson.title}: a lesson in {len(lesson.steps)} steps, in the window."

    async def _plan_lesson(self, question: str, context: str, lang, token,
                           sources: list[Source] | None = None) -> Lesson:
        from .app import FETCHED_DATA_POLICY
        tested = learning_lesson(question, context, lang.name)
        if tested is not None:
            return tested
        block = sources_block(sources or [])
        system = plan_prompt(question, context, lang.name, sources=bool(block)) + self._personalization_note(
            question, stage="lesson")
        messages = [{"role": "system", "content": system + (f"\n\n{FETCHED_DATA_POLICY}" if block else "")}]
        if block:                       # the sources as data, apart from the instructions (sketches don't get them)
            messages.append(self._fetched_data_message(block, "lesson_sources", len(block) + 1))
        messages.append({"role": "user", "content": "Plan the lesson. JSON only."})
        # Another model than the one that just answered, when there is one (its minute's allowance is
        # spent); not for Sinhala, where the best Sinhala writer stays first.
        avoid = self.llm.last_provider if lang.code != "si" else None
        text = await self._collect(messages, "teach", lang.code, token, avoid, False)   # online models only
        try:
            lesson = parse_plan(text)
        except PlanUnsure:
            raise                          # an honest "I don't know", not a broken plan: no second try
        except PlanError as exc:
            self.telemetry.log("lesson_retry", error=str(exc)[:200])
            messages += [{"role": "assistant", "content": text[:3000]},
                         {"role": "user", "content": f"That isn't a usable plan ({exc}). Reply with the JSON only."}]
            lesson = parse_plan(await self._collect(messages, "teach", lang.code, token, None, False))
        requested = {i for i, step in enumerate(lesson.steps) if step.visual is not None}
        sketches = [s for s in lesson.steps if s.visual and s.visual["kind"] == "sketch"]
        loop = asyncio.get_running_loop()
        jobs = [loop.run_in_executor(None, resolve, lesson, getattr(self.info, "research", None))]
        slots = asyncio.Semaphore(2)

        async def draw_step(step):
            async with slots:
                ok = await self._write_sketch(step.visual, lesson.title, token, question=question,
                                              narration=step.say, formula=step.formula)
            if not ok and not token.cancelled:
                step.visual = self._visual_summary(lesson.title, step.say)
                lesson.notes.append("incomplete sketch replaced by a step-specific diagram")

        jobs.extend(draw_step(step) for step in sketches)
        await asyncio.gather(*jobs)
        for i, step in enumerate(lesson.steps):
            if step.visual is None and (i == 0 or i in requested):
                step.visual = ({"kind": "formula", "latex": step.formula} if step.formula else
                               self._visual_summary(lesson.title, step.say))
                lesson.notes.append(f"step {i + 1}: unavailable picture replaced by a visual summary")
        return lesson

    async def _collect(self, messages: list[dict], route: str, lang: str, token, avoid: str | None,
                       local: bool = True) -> str:
        """The model's whole reply. local=False: a lesson's plan or sketch, too long for the small model on this
        computer (agent/llm.py), so only online models are asked."""
        parts = []
        async for piece in self.llm.stream_text(messages, token=token, route=route, lang=lang, avoid=avoid,
                                                local=local):
            if isinstance(piece, str):
                parts.append(piece)
        return "".join(parts)

    @staticmethod
    def _visual_summary(title: str, narration: str) -> dict:
        topic = html.escape(" ".join(title.split())[:90], quote=True)
        detail = html.escape(" ".join(narration.split())[:180], quote=True)
        return {"kind": "diagram", "mermaid": f'flowchart TD\n topic["{topic}"] --> detail["{detail}"]',
                "fallback_title": " ".join(title.split())[:90], "fallback_text": " ".join(narration.split())[:180],
                "fallback_note": "Animation unavailable; showing the explanation as a diagram."}

    async def _write_sketch(self, visual: dict, title: str, token, error: str = "", *, question: str = "",
                            narration: str = "", formula: str = "") -> bool:
        """The model writes the drawing (route "code"); it runs in the window's sandbox."""
        messages = [{"role": "system", "content": sketch_prompt(visual["description"], title,
                            question=question, narration=narration, formula=formula)
                     + self._personalization_note(question, stage="sketch", record=not bool(error))},
                    {"role": "user", "content": "Write it."}]
        if error and visual.get("code"):
            messages += [{"role": "assistant", "content": visual["code"][:12000]},
                         {"role": "user", "content": f"It failed in the browser with: {error[:300]}. "
                                                     "Reply with the fixed HTML only."}]
        for attempt in range(2):
            try:
                raw = await self._collect(messages, "code", "en", token, None, False)       # online models only
            except Exception as exc:  # a drawing failure must not turn into an empty successful lesson
                self.telemetry.log("lesson_sketch_error", error=f"{type(exc).__name__}: {exc}"[:200])
                break
            if token.cancelled:
                return False
            code = sketch_html(raw)
            if code:
                visual["code"] = code
                return True
            self.telemetry.log("lesson_sketch_invalid", attempt=attempt + 1, chars=len(raw))
            messages += [{"role": "assistant", "content": raw[:12000]},
                         {"role": "user", "content": "That drawing is incomplete or has no usable inline script. "
                          "Return a shorter complete drawing with its canvas/div, all closing tags, and an "
                          "immediate first draw. Keep it about the same narrated step."}]
        visual["code"] = ""
        return False

    # ---- playing ------------------------------------------------------------------------------
    def _start_lesson_task(self, start: int) -> None:
        self._stop_lesson_task()
        token = LessonToken(self.state.token())
        self._lesson_token = token
        self._lesson_task = asyncio.create_task(self._play_lesson(start, token))

    def _stop_lesson_task(self) -> None:
        speaking = self.lesson_playing and self.sink.busy
        if self._lesson_token is not None:
            self._lesson_token.stopped = True
        if speaking:
            self.sink.stop()                         # cut the step off now, not at its end
        self.lesson_playing = False

    def _pause_lesson(self, why: str) -> None:
        if self.lesson is None or not self.lesson_playing:
            return
        self._stop_lesson_task()
        self.telemetry.log("lesson_pause", why=why, step=self.lesson_index)
        self._show("lesson_step", id=self.lesson_id, i=self.lesson_index, playing=False)

    async def _play_lesson(self, start: int, token: LessonToken) -> None:
        lesson, lang = self.lesson, self.lang.current
        if lesson is None:
            return
        self.lesson_playing = True
        finished = False
        try:
            for i in range(start, len(lesson.steps)):
                if token.cancelled or lesson is not self.lesson:
                    return
                self.lesson_index = i
                self._show("lesson_step", id=self.lesson_id, i=i, playing=True)
                self.telemetry.log("lesson_step", step=i, lesson=self.lesson_id)
                await self.sink.say(lesson.steps[i].say, lang, token)
                if not self.sink.spoken:              # text mode: time to read it
                    await self._reading_pause(lesson.steps[i].say, token)
                if token.cancelled:
                    return
                self._lesson_spoken = i
            finished = True
            self._show("lesson_step", id=self.lesson_id, i=len(lesson.steps) - 1, playing=False, done=True)
            await self.sink.say(self._lesson_words("done"), lang, token)
        except Exception as exc:  # noqa: BLE001 - a broken voice mustn't leave the lesson "playing"
            self.telemetry.log("lesson_error", error=f"{type(exc).__name__}: {exc}"[:300])
        finally:
            if self._lesson_token is token:
                self.lesson_playing = False
                if not finished and lesson is self.lesson:
                    self._show("lesson_step", id=self.lesson_id, i=self.lesson_index, playing=False)

    async def _reading_pause(self, words: str, token) -> None:
        end = time.monotonic() + min(20.0, max(3.0, len(words) / 16))
        while time.monotonic() < end and not token.cancelled:
            await asyncio.sleep(0.1)

    # ---- controls (voice, typed, or the window's buttons) -------------------------------------
    def _lesson_go(self, action: str, step: int | None = None) -> str | None:
        """Do a control; returns the words to say when there's nowhere to go ("end"), else None."""
        if self.lesson is None:
            return None
        n, i = len(self.lesson.steps), self.lesson_index
        if action == "pause":
            self._pause_lesson("asked")
            return None
        if action == "play":
            if self.lesson_playing:
                return None
            target = i + 1 if self._lesson_spoken >= i else i       # carry on where it stopped
        else:
            target = {"next": i + 1, "prev": i - 1, "again": i, "restart": 0,
                      "goto": step if step is not None else i}.get(action, i)
        if target >= n:
            self._pause_lesson("end")
            self._show("lesson_step", id=self.lesson_id, i=n - 1, playing=False, done=True)
            return "end"
        self._start_lesson_task(max(0, target))
        return None

    async def _lesson_control(self, action: str, turn) -> str:
        said = self._lesson_go(action)
        self.telemetry.log("lesson_control", action=action, step=self.lesson_index)
        turn.finish(kind="lesson_control", action=action)
        if not said:
            return ""                        # the window and the voice already show it
        words = self._lesson_words(said)
        await self.sink.say(words, self.lang.current, self.state.token())
        return words

    def _lesson_button(self, event: dict) -> None:
        """From the window (on the loop): a lesson button, or a sketch that failed to run."""
        if "lesson" in event:
            said = self._lesson_go(event["lesson"], event.get("step"))
            self.telemetry.log("lesson_control", action=event["lesson"], source="window", step=self.lesson_index)
            if said:
                asyncio.ensure_future(self.sink.say(self._lesson_words(said), self.lang.current, self.state.token()))
        elif "sketch_error" in event:
            asyncio.ensure_future(self._fix_sketch(int(event.get("step", 0)), str(event["sketch_error"])))

    async def _fix_sketch(self, step: int, error: str) -> None:
        """One repair a sketch: the model sees the error and writes it again."""
        lesson = self.lesson
        if self._quit.is_set() or lesson is None or not 0 <= step < len(lesson.steps):
            return
        visual = lesson.steps[step].visual
        if not visual or visual.get("kind") != "sketch":
            return
        if step in self._sketch_fixes:
            lesson.steps[step].visual = self._visual_summary(lesson.title, lesson.steps[step].say)
            self._show("lesson_patch", id=self.lesson_id, step=step, visual=lesson.steps[step].visual)
            return
        self._sketch_fixes.add(step)
        self.telemetry.log("lesson_sketch_fix", step=step, error=error[:200])
        token = self.state.token()
        ok = await self._write_sketch(visual, lesson.title, token, error=error,
                                     question=self._lesson_question or lesson.title,
                                     narration=lesson.steps[step].say, formula=lesson.steps[step].formula)
        if token.cancelled or self._quit.is_set():
            return
        if lesson is self.lesson and lesson.steps[step].visual is visual:
            if ok:
                self._show("lesson_patch", id=self.lesson_id, step=step, code=visual["code"])
            else:
                lesson.steps[step].visual = self._visual_summary(lesson.title, lesson.steps[step].say)
                self._show("lesson_patch", id=self.lesson_id, step=step, visual=lesson.steps[step].visual)

    # ---- for the window -----------------------------------------------------------------------
    def _lesson_snapshot(self) -> dict[str, Any] | None:
        if self.lesson is None:
            return None
        return {"id": self.lesson_id, "title": self.lesson.title, "step": self.lesson_index,
                "steps": len(self.lesson.steps), "playing": self.lesson_playing}

    def _lesson_data(self) -> dict[str, Any] | None:
        if self.lesson is None:
            return None
        return {"id": self.lesson_id, "step": self.lesson_index, "playing": self.lesson_playing,
                **self.lesson.as_data()}
