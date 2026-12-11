import asyncio

import pytest
from conftest import FakeClient

from jarvis.agent.llm import FallbackLLM, LLMUnavailable, Provider
from jarvis.app import App
from jarvis.events import KillSwitchPressed
from jarvis.state import Mode, SharedState
from jarvis.telemetry import Telemetry


def llm_with(*clients):
    return FallbackLLM([Provider(f"p{i}", "m", c) for i, c in enumerate(clients)])


async def collect(agen):
    return "".join([x async for x in agen])


async def test_first_provider_answers():
    a, b = FakeClient(["Hi"]), FakeClient(["Other"])
    llm = llm_with(a, b)
    assert await collect(llm.stream_text([{"role": "user", "content": "x"}])) == "Hi"
    assert llm.last_provider == "p0" and b.calls == 0


async def test_falls_back_when_provider_errors():
    a, b = FakeClient(error=TimeoutError("rate limited")), FakeClient(["From backup"])
    llm = llm_with(a, b)
    assert await collect(llm.stream_text([])) == "From backup"
    assert llm.last_provider == "p1"


async def test_all_fail_raises_with_reasons():
    llm = llm_with(FakeClient(error=ConnectionError("offline")), FakeClient(error=TimeoutError("slow")))
    with pytest.raises(LLMUnavailable) as info:
        await collect(llm.stream_text([]))
    assert [name for name, _ in info.value.failures] == ["p0", "p1"]


async def test_no_silent_switch_after_reply_started():
    a = FakeClient(["one", "two", "three"], fail_at=1)
    b = FakeClient(["backup"])
    llm = llm_with(a, b)
    with pytest.raises(RuntimeError):
        await collect(llm.stream_text([]))
    assert b.calls == 0


async def test_cancel_token_stops_stream():
    state = SharedState()
    token = state.token()
    client = FakeClient(["Hello", " b", " c", " d"])
    llm = llm_with(client)
    got = []
    async for piece in llm.stream_text([], token=token):
        got.append(piece)
        state.cancel_all()                      # kill switch pressed mid-reply
    assert got == ["Hello"] and client.last_stream.closed


async def test_complete_falls_back():
    llm = llm_with(FakeClient(error=RuntimeError("down")), FakeClient(["tool result"]))
    provider, msg = await llm.complete([], tools=[{"type": "function"}])
    assert provider == "p1" and msg.content == "tool result"


# ---- App: language switching + LLM in one turn ----------------------------

def make_app(settings, client):
    out = []
    app = App(settings, Telemetry.disabled(), llm=llm_with(client), out=lambda *a, **k: out.append("".join(map(str, a))))
    return app, out


async def test_short_switch_command_does_not_call_llm(settings):
    client = FakeClient(["should not be used"])
    app, out = make_app(settings, client)
    reply = await app.handle_text("switch to Tamil")
    assert app.state.language == "ta"
    assert reply == settings.languages["ta"].confirm
    assert client.calls == 0


async def test_language_instruction_reaches_llm(settings):
    client = FakeClient(["ආයුබෝවන්"])
    app, _ = make_app(settings, client)
    await app.handle_text("සිංහලෙන් කතා කරන්න")
    reply = await app.handle_text("hello, who are you?")
    system = client.last_messages[0]["content"]
    assert "Sinhala" in system and "සිංහල" in system
    assert reply == "ආයුබෝවන්"


async def test_llm_unavailable_gives_spoken_error(settings):
    app, out = make_app(settings, FakeClient(error=ConnectionError("offline")))
    reply = await app.handle_text("hello")
    assert "can't reach" in reply
    assert app.state.mode == Mode.IDLE


async def test_kill_switch_pauses(settings):
    import asyncio
    app, out = make_app(settings, FakeClient())
    app.bus.bind()
    task = asyncio.create_task(app._control_task())
    await asyncio.sleep(0)
    app.bus.publish(KillSwitchPressed(source="test"))
    await asyncio.sleep(0.01)
    assert app.state.mode == Mode.PAUSED and app.state.cancel_generation == 1
    await app.handle_text("hello again")        # a new request resumes
    assert app.state.mode == Mode.IDLE
    task.cancel()


async def test_provider_options_go_in_extra_body():
    seen = {}

    class Recording(FakeClient):
        async def create(self, model, messages, stream=False, **kwargs):
            seen.update(kwargs)
            return await super().create(model, messages, stream=stream)

    llm = FallbackLLM([Provider("oss", "openai/gpt-oss-120b", Recording(["Hi"]), {"reasoning_effort": "low"})])
    assert await collect(llm.stream_text([{"role": "user", "content": "x"}], temperature=0.5)) == "Hi"
    assert seen == {"temperature": 0.5, "extra_body": {"reasoning_effort": "low"}}


def test_groq_oss_provider_configured(settings):
    by_name = {p.name: p for p in settings.providers()}
    oss = by_name["groq_oss"]
    assert oss.model == "openai/gpt-oss-120b"
    assert oss.api_key_env == "GROQ_API_KEY"
    assert oss.options == {"reasoning_effort": "low"}
    assert [p.name for p in settings.providers()][:2] == ["groq_oss", "groq"]   # fastest first


def test_no_retired_models_and_thinking_kept_short(settings):
    """Groq retired llama-3.3-70b-versatile (2026-08-16); OpenRouter's Llama 3.3
    stopped being free. Thinking models get reasoning_effort = low for speech."""
    by_name = {p.name: p for p in settings.providers()}
    assert by_name["groq"].model == "openai/gpt-oss-20b"
    assert "llama-3.3" not in by_name["openrouter"].model and "free" in by_name["openrouter"].model
    for name in ("gemini", "groq", "groq_oss"):
        assert by_name[name].options.get("reasoning_effort") == "low"


class ThinkingStream:
    """Like gpt-oss on Groq: reasoning chunks first, then the reply."""

    def __init__(self):
        self.closed = False

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        from types import SimpleNamespace as NS
        for r in ("The user wants", " a short answer."):
            yield NS(choices=[NS(delta=NS(content=None, reasoning=r))])
        for c in ("Sure", ", sir."):
            yield NS(choices=[NS(delta=NS(content=c))])

    async def close(self):
        self.closed = True


async def test_thinking_before_the_first_word_is_measured():
    from types import SimpleNamespace as NS

    class Capture(Telemetry):
        def __init__(self):
            super().__init__(None)
            self.events = []

        def log(self, event, **fields):
            self.events.append({"event": event, **fields})

    async def create(model, messages, stream=False, **kwargs):
        return ThinkingStream()

    tel = Capture()
    client = NS(chat=NS(completions=NS(create=create)))
    llm = FallbackLLM([Provider("groq_oss", "openai/gpt-oss-120b", client)], tel)
    text = "".join([p async for p in llm.stream_text([{"role": "user", "content": "hi"}])])
    assert text == "Sure, sir."                                   # reasoning is never spoken
    first = next(e for e in tel.events if e["event"] == "llm_first_token")
    assert first["thinking_chars"] == len("The user wants a short answer.")
    assert first["first_chunk_ms"] <= first["ms"]
    assert first["prompt_chars"] == 2 and first["messages"] == 1


def test_llm_speed_try_option():
    import importlib.util

    from jarvis.config import PROJECT_ROOT, ProviderConfig
    spec = importlib.util.spec_from_file_location("llm_speed", PROJECT_ROOT / "scripts" / "llm_speed.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    groq = ProviderConfig("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-20b",
                          {"reasoning_effort": "low"})
    cfg = mod.parse_try("groq=qwen/qwen3-32b,reasoning_effort=none", {"groq": groq})
    assert (cfg.name, cfg.model, cfg.options) == ("groq:qwen/qwen3-32b", "qwen/qwen3-32b", {"reasoning_effort": "none"})
    assert cfg.base_url == groq.base_url and cfg.api_key_env == "GROQ_API_KEY"
    with pytest.raises(SystemExit):
        mod.parse_try("nobody=some-model", {"groq": groq})


async def test_warm_opens_the_first_providers_connection():
    from types import SimpleNamespace as NS
    calls = []

    async def list_models():
        calls.append("models")
        return []

    first = Provider("groq_oss", "m", NS(models=NS(list=list_models)))
    second = Provider("gemini", "m", NS(models=NS(list=list_models)))
    await FallbackLLM([first, second]).warm()
    assert calls == ["models"]                                     # only the first provider


async def test_warm_ignores_failures_and_missing_support():
    from types import SimpleNamespace as NS

    async def broken():
        raise ConnectionError("offline")

    await FallbackLLM([Provider("p", "m", NS(models=NS(list=broken)))]).warm()   # no exception
    await FallbackLLM([Provider("p", "m", FakeClient())]).warm()                 # no models.list at all
    await FallbackLLM([]).warm()


def test_provider_keeps_connections_open_between_turns():
    from jarvis.config import ProviderConfig
    p = Provider.from_config(ProviderConfig("groq", "https://api.groq.com/openai/v1", "X", "m"), 20, 90)
    assert p.client._client._transport._pool._keepalive_expiry == 90   # library default is 5 s


async def test_pressing_push_to_talk_warms_the_llm(settings):
    import asyncio

    from jarvis.events import PushToTalkPressed
    warmed = []

    class CountingLLM(FallbackLLM):
        async def warm(self, timeout_s=3.0):
            warmed.append(True)

    app = App(settings, Telemetry.disabled(), llm=CountingLLM([Provider("f", "m", FakeClient())]),
              out=lambda *a, **k: None)
    task = asyncio.create_task(app._voice_task())
    await asyncio.sleep(0)
    app.bus.publish(PushToTalkPressed())
    await asyncio.sleep(0.05)
    task.cancel()
    assert warmed == [True]


# ---- the first-reply deadline (laptop logs, 24 Oct: gpt-oss-20b took 8.7 and 13.3 s) ----
class SlowClient(FakeClient):
    def __init__(self, delay, pieces=("late",)):
        super().__init__(pieces)
        self.delay = delay

    async def create(self, model, messages, stream=False, **kwargs):
        await asyncio.sleep(self.delay)
        return await super().create(model, messages, stream=stream)


async def test_a_slow_first_chunk_goes_to_the_next_model():
    slow, fast = SlowClient(0.5), FakeClient(["quick"])
    llm = FallbackLLM([Provider("p0", "m", slow), Provider("p1", "m2", fast)], first_chunk_s={"default": 0.05})
    assert await collect(llm.stream_text([{"role": "user", "content": "hi"}])) == "quick"
    assert llm.last_provider == "p1"
    assert 25 < llm.resting[llm.providers[0].quota_key] - llm.clock() <= 30    # left alone for 30 s


async def test_the_last_model_left_has_no_deadline():
    llm = FallbackLLM([Provider("p0", "m", SlowClient(0.2, ["late, but here"]))], first_chunk_s={"default": 0.05})
    assert await collect(llm.stream_text([{"role": "user", "content": "hi"}])) == "late, but here"


@pytest.mark.parametrize("address", ["http://localhost:11434/v1", "http://127.0.0.1:11434/v1", "http://[::1]:11434/v1"])
@pytest.mark.parametrize("avoid", [None, "cloud"])
async def test_a_local_cold_start_is_not_aborted_by_a_later_cloud_provider(address, avoid):
    local, cloud = SlowClient(0.15, ["Local model ready"]), FakeClient(["cloud backup"])
    llm = FallbackLLM([Provider("local", "m", local, base_url=address), Provider("cloud", "m2", cloud)],
                      routes={"general": ["cloud", "local"], "code": ["local"]},
                      first_chunk_s={"default": 0.02})
    # The general-route fallback (or avoid=) puts a cloud behind the local model.
    assert await collect(llm.stream_text([], route="code", avoid=avoid)) == "Local model ready"
    assert local.calls == 1 and cloud.calls == 0 and not llm.resting


@pytest.mark.parametrize("stage", ["connection", "first_chunk"])
async def test_stop_interrupts_a_cold_start_before_the_first_chunk(stage):
    from conftest import FakeStream

    entered, interrupted = asyncio.Event(), asyncio.Event()

    class WaitingStream(FakeStream):
        async def _gen(self):
            entered.set()
            try:
                await asyncio.Event().wait()
                yield None
            finally:
                interrupted.set()

    class ColdClient(FakeClient):
        async def create(self, *args, **kwargs):
            if stage == "connection":
                entered.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    interrupted.set()
            self.last_stream = WaitingStream([])
            return self.last_stream

    client, backup, state = ColdClient(), FakeClient(["unused"]), SharedState()
    llm = FallbackLLM([Provider("local", "m", client, base_url="http://localhost:11434/v1"),
                       Provider("backup", "m2", backup)], first_chunk_s={"default": 0.01})
    task = asyncio.create_task(collect(llm.stream_text([], state.token())))
    try:
        await asyncio.wait_for(entered.wait(), 1)
        state.cancel_all()
        assert await asyncio.wait_for(task, 1) == ""
        assert interrupted.is_set() and backup.calls == 0 and not llm.resting
        if stage == "first_chunk":
            assert client.last_stream.closed
    finally:
        task.cancel()


def test_local_clients_get_a_loading_timeout_while_cloud_timeouts_stay_short():
    from jarvis.agent.llm import configured_providers
    from jarvis.config import ProviderConfig

    providers = configured_providers([
        ProviderConfig("local", "http://localhost:11434/v1", "", "m"),
        ProviderConfig("local2", "http://localhost:11434/v1", "", "m2"),
        ProviderConfig("cloud", "https://cloud.example/v1", "", "m"),
    ], timeout_s=20, local_timeout_s=90)
    assert providers[0].client.timeout == 90 and providers[2].client.timeout == 20
    assert providers[0].client is providers[1].client


async def test_external_cancellation_closes_a_stream_that_just_finished_opening(monkeypatch):
    wait = asyncio.wait

    async def cancelled_at_resume(tasks, **kwargs):
        done, _ = await wait(tasks, **kwargs)
        assert done
        raise asyncio.CancelledError

    client = FakeClient(["ready"])
    llm = llm_with(client)
    monkeypatch.setattr(asyncio, "wait", cancelled_at_resume)
    with pytest.raises(asyncio.CancelledError):
        await collect(llm.stream_text([]))
    assert client.last_stream.closed


async def test_some_kinds_of_request_may_wait_longer():
    llm = FallbackLLM([Provider("p0", "m", SlowClient(0.2, ["worked it out"])), Provider("p1", "m2", FakeClient(["other"]))],
                      first_chunk_s={"default": 0.05, "maths": 2})
    out = await collect(llm.stream_text([{"role": "user", "content": "solve"}], route="maths"))
    assert out == "worked it out"


class DailyLimit(Exception):
    """Groq's 429 on 3 Nov: tokens per day used up."""
    status_code = 429

    def __init__(self, minutes):
        super().__init__(f"Rate limit reached for model on tokens per day (TPD): Limit 200000, Used 198903. "
                         f"Please try again in {minutes}m0.8s.")


async def test_with_the_free_limits_used_up_the_slow_last_model_still_answers():
    """3 Nov, 20:20: both Groq models and OpenRouter at their daily limits, Gemini slow (high demand) and Ollama
    not running. Gemini was cut off at 4.5 s because Ollama came after it, and every turn said "I can't reach
    any language model". Now Ollama, once it fails, doesn't count as a model left, and a model cut short by the
    deadline is asked once more, waiting for it."""
    from jarvis.agent.llm import LLMUnavailable
    groq, oss, router = (FakeClient(error=DailyLimit(m)) for m in (19, 27, 30))
    gemini, ollama = SlowClient(0.2, ["Entropy measures disorder."]), FakeClient(error=ConnectionError("refused"))
    llm = FallbackLLM([Provider("groq", "a", groq), Provider("groq_oss", "b", oss), Provider("openrouter", "c", router),
                       Provider("gemini", "d", gemini), Provider("ollama", "e", ollama, base_url="http://localhost:11434/v1")],
                      first_chunk_s={"default": 0.05})
    ask = [{"role": "user", "content": "what is entropy?"}]
    assert await collect(llm.stream_text(ask)) == "Entropy measures disorder."           # turn 1: the retry
    assert await collect(llm.stream_text(ask)) == "Entropy measures disorder."           # turn 2: no deadline now
    assert groq.calls == oss.calls == router.calls == 1                                  # the limits are respected
    gemini.error = RuntimeError("503 high demand")
    with pytest.raises(LLMUnavailable) as no:
        await collect(llm.stream_text(ask))
    assert no.value.why == "limit" and no.value.local_down
    assert 18 * 60 < no.value.back_in <= 19 * 60 + 1                                     # Groq's 20b, first back


def test_what_jarvis_says_when_no_model_answers():
    from jarvis.agent.llm import LLMUnavailable
    from jarvis.said import unavailable
    assert unavailable(LLMUnavailable([], why="down"), "en").startswith("I can't reach any language model")
    limits = LLMUnavailable([], why="limit", back_in=14 * 60 + 33, local_down=True)
    assert unavailable(limits, "en") == ("My free models have used up their limits for now. One is free again in "
                                         "about 15 minutes. If Ollama were running on this computer, it could answer "
                                         "meanwhile.")
    assert unavailable(LLMUnavailable([], why="busy", back_in=40), "si") == \
        "මොඩල් දැන් ගොඩක් කාර්යබහුලයි, නැත්නම් හෙමින්. විනාඩියකින් විතර ආයෙත් අහන්න."
    assert "විනාඩි 15කින් විතර" in unavailable(limits, "si")


def test_the_deadlines_come_from_settings(settings):
    table = settings.first_chunk_deadlines()
    assert table["default"] == 4.5 and table["long"] == 30


def test_the_history_sent_to_the_model_stays_within_a_budget(settings):
    # 30 Oct: Groq allows 8,000 tokens a minute; a news question with the full history used ~10,000.
    app = App(settings, Telemetry.disabled(), out=lambda *a, **k: None)
    for i in range(12):
        app.history += [{"role": "user", "content": f"question {i}"},
                        {"role": "assistant", "content": f"briefing {i} " + "word " * 400}]
    sent = app._history_for_model()
    assert sum(len(m["content"]) for m in sent) <= 6000 and sent[0]["role"] == "user"
    assert sent[-1]["content"] == app.history[-1]["content"]             # the last reply stays whole
    assert all(len(m["content"]) <= 610 for m in sent[:-2])              # older ones cut to their start
    assert sent[-2]["content"] == "question 11" and len(app.history) == 24   # the real history is untouched
    app.history = [{"role": "user", "content": "x " * 5000}, {"role": "assistant", "content": "ok"}]
    assert len(app._history_for_model()) == 2                            # a long paste is kept for follow-ups


async def test_each_model_is_told_which_model_it_is():
    """4 Nov: asked "are you running on Ollama or Groq?", gpt-oss-120b on Groq said neither."""
    from jarvis.agent.llm import service_of
    groq, local = FakeClient(error=DailyLimit(5)), FakeClient(["I'm qwen3:4b, on Ollama on this computer."])
    llm = FallbackLLM([Provider("groq_oss", "openai/gpt-oss-120b", groq, base_url="https://api.groq.com/openai/v1"),
                       Provider("ollama", "qwen3:4b", local, base_url="http://localhost:11434/v1")])
    ask = [{"role": "system", "content": "You are Jarvis."}, {"role": "user", "content": "are you on groq or ollama?"}]
    await collect(llm.stream_text(ask))
    assert "written by the qwen3:4b model, through Ollama, on this computer" in local.last_messages[0]["content"]
    assert ask[0]["content"] == "You are Jarvis."                       # the caller's messages aren't changed
    assert service_of(Provider("g", "gemini-flash-latest", None,
                               base_url="https://generativelanguage.googleapis.com/v1beta/openai/")) == "Google's Gemini API"


async def test_a_lesson_can_leave_the_local_model_out():
    """7 Dec, live: a lesson's plan went to Ollama's qwen3:4b after the online models, took 96 s and planned an
    unrelated lesson. With local=False only the online models are asked (unless there is no other model)."""
    online, ollama = FakeClient(error=DailyLimit(5)), FakeClient(["a plan"])
    llm = FallbackLLM([Provider("groq", "a", online), Provider("ollama", "e", ollama, base_url="http://localhost:11434/v1")])
    ask = [{"role": "user", "content": "plan it"}]
    with pytest.raises(LLMUnavailable) as no:
        await collect(llm.stream_text(ask, local=False))
    assert ollama.calls == 0 and no.value.why == "limit" and not no.value.local_down
    assert await collect(llm.stream_text(ask)) == "a plan"                    # anything else still falls back to it
    alone = FallbackLLM([Provider("ollama", "e", FakeClient(["offline plan"]), base_url="http://localhost:11434/v1")])
    assert await collect(alone.stream_text(ask, local=False)) == "offline plan"  # the only model: still asked
