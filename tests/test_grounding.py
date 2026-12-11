"""Looking a lesson's topic up before it's planned (knowledge/grounding.py)."""

import asyncio
import json
import threading
import time
from types import SimpleNamespace as NS

from jarvis.knowledge.fetch import FetchError, get_text
from jarvis.knowledge.grounding import (
    MAX_BLOCK_CHARS,
    Source,
    SourceCache,
    for_window,
    gather_sources,
    needs_lookup,
    quick,
    sources_block,
    topic_query,
)
from jarvis.knowledge.research import Page, Paper, Research


class Lookups:
    """A stand-in for Research: answers, counts and, when told to, hangs or fails."""

    def __init__(self, page=None, papers=(), hang: threading.Event | None = None, fail=False):
        self.page, self.list, self.hang, self.fail = page, list(papers), hang, fail
        self.asked = []

    def wikipedia(self, query, lang="en"):
        self.asked.append(("wikipedia", query, lang))
        if self.hang is not None:
            self.hang.wait(5)
        if self.fail:
            raise FetchError("offline")
        return self.page

    def papers(self, query, since=None, limit=5):
        self.asked.append(("papers", query))
        return self.list


PAGE = Page("Entropy", "Entropy is a measure of the number of ways a system can be arranged.",
            "https://en.wikipedia.org/wiki/Entropy")
PAPER = Paper("Entropy in transformers", 2025, ["A. Perera", "B. Silva"], "NeurIPS", "https://doi.org/10.1/x", 3,
              "We measure attention entropy.", "")


def test_the_topic_is_what_is_left_of_the_request():
    assert topic_query("Can you show me how attention works in transformers in 3D please?") == \
        "attention works in transformers"
    assert topic_query("Visualise entropy in a gas") == "entropy in gas"
    assert topic_query("Explain that visually in the window") == ""
    assert topic_query("entropy eka window eke pennanna") == "entropy"


def test_maths_and_empty_topics_are_not_looked_up():
    assert needs_lookup("entropy") and needs_lookup("attention works in transformers")
    for query in ("", "it", "y = x^2", "plot sin(x) from 0 to 5", "graph of exp(-x)", "derivative of x cubed"):
        assert not needs_lookup(query), query


async def test_a_long_topic_is_also_searched_by_its_first_words():
    """7 Dec, live: "Google Willow quantum chip corrects errors" found Google Quantum AI; the first four words
    find the chip's own page. Both go to the planner, which says which it used."""
    class Pages(Lookups):
        def wikipedia(self, query, lang="en"):
            self.asked.append(query)
            title = "Willow processor" if query == "Google Willow quantum chip" else "Google Quantum AI"
            return Page(title, f"{title} summary.", f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}")

    pages = Pages()
    sources = await gather_sources("Google Willow quantum chip corrects errors", pages, None)
    assert sorted(pages.asked) == ["Google Willow quantum chip", "Google Willow quantum chip corrects errors"]
    assert [s.title for s in sources] == ["Google Quantum AI", "Willow processor"]
    same = Lookups(PAGE)
    assert [s.title for s in await gather_sources("entropy grows when gas spreads out", same, None)] == ["Entropy"]


async def test_wikipedia_is_always_asked_and_papers_only_about_research():
    lookups = Lookups(PAGE, [PAPER])
    sources = await gather_sources("entropy", lookups, None)
    assert [s.kind for s in sources] == ["wikipedia"] and lookups.asked == [("wikipedia", "entropy", "en")]
    sources = await gather_sources("latest research on attention entropy", lookups, None)
    assert [s.kind for s in sources] == ["wikipedia", "paper"]
    assert sources[1].title.startswith("Perera and Silva (2025): Entropy in transformers")
    assert (await gather_sources("එන්ට්‍රොපි", lookups, None)) and lookups.asked[-1][2] == "si"


async def test_the_web_is_searched_for_new_topics_or_when_wikipedia_has_nothing():
    results = [NS(source="example.org", title="Gemini 3 released", url="https://example.org/g3",
                  snippet="Google released Gemini 3 in 2026.")]
    searched = []

    def search(query):
        searched.append(query)
        return results

    assert [s.kind for s in await gather_sources("entropy", Lookups(PAGE), search)] == ["wikipedia"]
    assert searched == []                                           # known to Wikipedia, nothing new: no web
    sources = await gather_sources("latest gemini model", Lookups(PAGE), search)
    assert [s.kind for s in sources] == ["wikipedia", "web"] and searched == ["latest gemini model"]
    sources = await gather_sources("zorblax effect", Lookups(None), search)
    assert [s.kind for s in sources] == ["web"] and searched[-1] == "zorblax effect"


async def test_a_hung_lookup_is_cut_off_and_a_failed_one_is_just_missing():
    release = threading.Event()
    started = time.monotonic()
    try:
        assert await gather_sources("entropy", Lookups(PAGE, hang=release), None, budget_s=0.2) == []
    finally:
        release.set()
    assert time.monotonic() - started < 1.5
    assert await gather_sources("entropy", Lookups(fail=True), None) == []
    assert await gather_sources("entropy", None, None) == []


def test_the_sources_block_is_numbered_json_and_capped():
    sources = [Source("wikipedia", f"Page {i}", f"https://en.wikipedia.org/wiki/{i}", "word " * 400) for i in range(5)]
    block = sources_block(sources)
    assert len(block) <= MAX_BLOCK_CHARS
    items = json.loads(block)["sources"]
    assert [item["n"] for item in items] == list(range(1, len(items) + 1)) and items[0]["title"] == "Page 0"
    assert sources_block([]) == ""


def test_the_window_gets_only_https_links():
    shown = for_window([Source("web", "a", "https://example.org/a", "t"), Source("web", "b", "http://x.org", "t"),
                        Source("paper", "c", "javascript:alert(1)", "t")])
    assert [s["url"] for s in shown] == ["https://example.org/a", "", ""]
    assert [s["label"] for s in shown] == ["Web", "Web", "Paper"]


def test_recent_lookups_are_kept_for_an_hour_and_empty_ones_not_at_all():
    now = [0.0]
    cache = SourceCache(size=2, ttl_s=3600, clock=lambda: now[0])
    found = [Source("wikipedia", "Entropy", "https://en.wikipedia.org/wiki/Entropy", "text")]
    cache.put("Entropy  in gas", found)
    assert cache.get("entropy in gas") == found
    cache.put("nothing", [])
    assert cache.get("nothing") is None
    now[0] = 3601
    assert cache.get("entropy in gas") is None
    cache.put("a", found), cache.put("b", found), cache.put("c", found)
    assert cache.get("a") is None and cache.get("c") == found


def test_a_lesson_lookup_waits_less_than_an_ordinary_one():
    fast = quick(Research())
    assert fast.get is not get_text and fast.get.keywords == {"timeout": 4.0}
    given = Research(get=lambda url: "")
    assert quick(given) is given and quick(None) is None
