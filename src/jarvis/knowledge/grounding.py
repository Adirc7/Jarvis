"""Looking a lesson's topic up before it's planned, so the lesson rests on real sources.

    query = topic_query("show me how attention works in transformers in 3D")   # "attention works in transformers"
    sources = await gather_sources(query, research, search, budget_s=4.0)
    block = sources_block(sources)       # numbered JSON for the planner, about 3,000 characters at most

Wikipedia is always asked; OpenAlex only when the question is about research; the web search
(Tavily, when it's set up) when the topic sounds new or Wikipedia has nothing. Every lookup runs
in a thread, all at once, under one time budget: whatever has come back by then is used and the
rest is ignored. Nothing here raises. No internet, a slow site or a search that isn't set up
just means fewer sources, and the lesson then says it comes from general knowledge.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from .fetch import get_text
from .research import Research

BUDGET_S = 4.0                   # all the lookups together, while Jarvis says "Let me draw that for you"
FETCH_TIMEOUT_S = 4.0            # one request; a late thread finishes on its own and is ignored
MAX_SOURCE_CHARS = 1100          # one source's text
MAX_BLOCK_CHARS = 3000           # all of them: the plan call stays quick and inside per-minute allowances
LABELS = {"wikipedia": "Wikipedia", "paper": "Paper", "web": "Web"}

SINHALA = re.compile(r"[඀-෿]")
TAMIL = re.compile(r"[஀-௿]")
RECENT = re.compile(r"\b(?:latest|newest|new|recent|recently|current|currently|today|this year|last year|"
                    r"announced|released|launched|upcoming|20[2-3]\d)\b", re.IGNORECASE)
RESEARCH = re.compile(r"\b(?:papers?|research|studies|study|state of the art|literature|arxiv|preprints?)\b",
                      re.IGNORECASE)
# An equation, a function or a plot: SymPy works those out; there is nothing to look up.
MATHS = re.compile(r"=|\^|\b(?:sin|cos|tan|log|ln|exp|sqrt)\s*\(|\bplot\b|\bgraph of\b|\bderivative of\b|"
                   r"\bintegral of\b|\bf\s*\(\s*x\s*\)", re.IGNORECASE)
# What a request to see something says around its topic: "can you show me ... in 3D".
_ASKING = re.compile(
    r"\b(?:can|could|would|will)\s+you\b|\b(?:please|pls|jarvis|friday|hey|ok|okay|now|so|then|just|again)\b|"
    r"\b(?:show|visuali[sz]e|visually|visual|animate|simulate|draw|illustrate|demonstrate|explain|teach|picture|"
    r"diagram|animation|simulation|lesson|sketch|step by step|in 3d|in three d|3d)\b|"
    r"\b(?:in|on)\s+(?:the|my|your)?\s*(?:jarvis\s*s?\s*)?(?:window|screen|board)\b|"
    r"\b(?:to|for)\s+(?:me|us)\b|\b(?:me|us|it|this|that|these|those|about|of|how|what|why|is|are|does|do|"
    r"the|a|an)\b|"
    r"\b(?:window|screen)\s+eke\b|\b(?:eka|eke|ekak|gana|karala|krla)\b|"   # Singlish: "... eka window eke pennanna"
    r"pennanna|penanna|පෙන්නන්න|පෙන්වන්න|වින්ඩෝ එකේ|ඇනිමේෂන් එකක්|සිමියුලේෂන් එකක්",
    re.IGNORECASE)


@dataclass(frozen=True)
class Source:
    kind: str           # wikipedia | paper | web
    title: str
    url: str
    text: str

    def cite(self) -> str:
        return f"{LABELS.get(self.kind, 'Source')} – {self.title}"


def topic_query(text: str) -> str:
    """The topic in a request to see something, for a search: the asking and showing words left out."""
    words = re.sub(r"(?<=\w)['’]s\b", "", text or "")              # "Google's Willow chip": Google Willow chip
    words = _ASKING.sub(" ", words)
    words = re.sub(r"[?!.,;:\"'’()\[\]{}]+", " ", words)
    return " ".join(words.split())[:120]


def needs_lookup(query: str) -> bool:
    """Look it up? Not for maths (SymPy works it out) and not when there's no topic left to search."""
    return len(query) >= 3 and not MATHS.search(query)


def quick(research: Research | None, timeout_s: float = FETCH_TIMEOUT_S) -> Research | None:
    """The same research, with a short timeout per request when it fetches from the real web."""
    if research is not None and getattr(research, "get", None) is get_text:
        return Research(get=partial(get_text, timeout=timeout_s))
    return research


async def gather_sources(query: str, research: Research | None, search: Callable[[str], list] | None, *,
                         budget_s: float = BUDGET_S) -> list[Source]:
    """Wikipedia, and papers or the web when they fit, at the same time and within `budget_s`."""
    if not query or (research is None and search is None):
        return []
    deadline = time.monotonic() + max(0.1, budget_s)
    wiki_lang = "si" if SINHALA.search(query) else "ta" if TAMIL.search(query) else "en"
    jobs: dict[asyncio.Future, str] = {}

    def start(kind: str, fn: Callable, *args: Any) -> None:
        jobs[asyncio.ensure_future(asyncio.to_thread(fn, *args))] = kind

    if research is not None:
        start("wikipedia", research.wikipedia, query, wiki_lang)
        head = " ".join(query.split()[:4])
        if head != query:            # "Google Willow quantum chip corrects errors" finds the company; its
            start("wikipedia_head", research.wikipedia, head, wiki_lang)   # first words find the chip (7 Dec)
        if RESEARCH.search(query):
            start("paper", research.papers, query, None, 3)
    web_started = search is not None and bool(RECENT.search(query))
    if web_started:
        start("web", search, query)
    found: dict[str, Any] = {}
    pending = set(jobs)
    while pending:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        done, pending = await asyncio.wait(pending, timeout=left, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            kind = jobs[task]
            try:
                found[kind] = task.result()
            except Exception:  # noqa: BLE001 - a failed lookup is just a missing source
                found[kind] = None
            if kind == "wikipedia" and found[kind] is None and search is not None and not web_started:
                web_started = True                    # nothing on Wikipedia: try the web in the time left
                start("web", search, query)
                pending.add(next(t for t, k in jobs.items() if k == "web"))
    for task in pending:                              # too late: the thread ends on its own timeout
        task.cancel()
    return _sources(found)


def _sources(found: dict[str, Any]) -> list[Source]:
    pages = [*from_page(found.get("wikipedia")), *from_page(found.get("wikipedia_head"))]
    pages = [p for i, p in enumerate(pages) if p.title not in {q.title for q in pages[:i]}]
    return [*pages, *from_papers(found.get("paper")), *from_results(found.get("web"))]


def from_page(page: Any) -> list[Source]:
    """A Wikipedia page (research.Page) as a source."""
    try:
        source = Source("wikipedia", _plain(page.title, 120), str(page.url), _plain(page.summary, MAX_SOURCE_CHARS))
    except AttributeError:
        return []
    return [source] if source.title and source.text else []


def from_papers(papers: Any, n: int = 2) -> list[Source]:
    """OpenAlex papers (research.Paper) as sources: who and when, the title, the abstract."""
    out = []
    for paper in list(papers or [])[:n]:
        try:
            out.append(Source("paper", _plain(f"{paper.cite()}: {paper.title}", 160), paper.doi or paper.open_url,
                              _plain(paper.abstract or "(no abstract)", 600)))
        except AttributeError:
            continue
    return [s for s in out if s.title]


def from_results(results: Any, n: int = 2) -> list[Source]:
    """Web search results (web_reader.SearchResult) as sources: the site, the title, the snippet."""
    out = []
    for result in list(results or [])[:n]:
        try:
            out.append(Source("web", _plain(f"{result.source}: {result.title}", 160), result.url,
                              _plain(result.snippet, 400)))
        except AttributeError:
            continue
    return [s for s in out if s.title and s.text]


def sources_block(sources: list[Source]) -> str:
    """The sources, numbered, as one JSON string for the untrusted-data message; at most MAX_BLOCK_CHARS."""
    if not sources:
        return ""
    each = max(200, (MAX_BLOCK_CHARS - 160 * len(sources)) // len(sources))
    items = [{"n": i, "kind": s.kind, "title": s.title, "text": s.text[:each]} for i, s in enumerate(sources, 1)]
    block = json.dumps({"sources": items}, ensure_ascii=False, separators=(",", ":"))
    while len(block) > MAX_BLOCK_CHARS and items:
        items.pop()
        block = json.dumps({"sources": items}, ensure_ascii=False, separators=(",", ":"))
    return block


def for_window(sources: list[Source]) -> list[dict]:
    """What the lesson window shows: kind, title and an https link (anything else is left out)."""
    return [{"kind": s.kind, "label": LABELS.get(s.kind, "Source"), "title": s.title,
             "url": s.url if s.url.startswith("https://") else ""} for s in sources]


class SourceCache:
    """Recent lookups by topic, so "again" or a re-plan doesn't fetch the same pages twice."""

    def __init__(self, size: int = 32, ttl_s: float = 3600.0, clock: Callable[[], float] = time.monotonic):
        self.size, self.ttl_s, self.clock = size, ttl_s, clock
        self._items: OrderedDict[str, tuple[float, list[Source]]] = OrderedDict()

    @staticmethod
    def _key(query: str) -> str:
        return " ".join(query.lower().split())

    def get(self, query: str) -> list[Source] | None:
        key = self._key(query)
        item = self._items.get(key)
        if item is None or self.clock() - item[0] > self.ttl_s:
            self._items.pop(key, None)
            return None
        self._items.move_to_end(key)
        return list(item[1])

    def put(self, query: str, sources: list[Source]) -> None:
        if not sources:                          # offline or nothing found: try again next time
            return
        self._items[self._key(query)] = (self.clock(), list(sources))
        self._items.move_to_end(self._key(query))
        while len(self._items) > self.size:
            self._items.popitem(last=False)


def _plain(text: Any, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]
