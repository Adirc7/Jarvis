"""Jarvis's window: the local read-only server and what the app sends it (ui/server.py, app.py)."""

import http.client
import json
import time
from types import SimpleNamespace

import pytest

from jarvis.app import App
from jarvis.telemetry import Telemetry
from jarvis.ui.server import LiveView


@pytest.fixture
def view(tmp_path):
    state = {"mode": "idle", "speaker": "Jarvis"}
    maps = {"file": None}
    v = LiveView(lambda: dict(state), port=0, map_file=lambda: maps["file"], poll_s=0.05)
    v.start()
    yield v, state, maps, tmp_path
    v.stop()


def get(view, path, host=None, method="GET"):
    conn = http.client.HTTPConnection("127.0.0.1", view.port, timeout=5)
    conn.request(method, path, headers={"Host": host or f"127.0.0.1:{view.port}"})
    r = conn.getresponse()
    body = r.read()
    conn.close()
    return r.status, body


def test_the_page_and_the_state(view):
    v, _, _, _ = view
    status, body = get(v, "/")
    assert status == 200 and b"<canvas id=\"orb\"" in body
    v.publish("you", text="open notepad")
    status, body = get(v, "/state")
    data = json.loads(body)
    assert data["state"]["mode"] == "idle" and data["history"][-1]["text"] == "open notepad"


def test_request_trace_renderer_is_bounded_allowlisted_and_accessible(view):
    v, _, _, _ = view
    page = get(v, "/")[1].decode("utf-8")

    assert 'id="requestTrace"' in page and 'id="traceStages"' in page
    assert 'role="status" aria-live="polite" aria-atomic="true"' in page
    assert page.index('id="requestTrace"') < page.index("<h2>Actions</h2>")
    assert "const TRACE_STAGE_LIMIT = 12;" in page
    assert "trace.stages.slice(-TRACE_STAGE_LIMIT)" in page
    assert "const stageLabel = TRACE_STAGE_LABELS[item.stage];" in page
    assert "if (!stageLabel) continue;" in page
    assert "const statusLabel = TRACE_STATUS_LABELS[item.status];" in page
    assert "showTurnTrace(s.turn);" in page
    assert "stagesBox.textContent = \"\";" in page
    assert "innerHTML" not in page and "insertAdjacentHTML" not in page


def test_web_results_renderer_is_bounded_safe_and_uses_index_selection(view):
    v, _, _, _ = view
    page = get(v, "/")[1].decode("utf-8")

    assert 'id="webResultsSection"' in page and 'id="webResults"' in page
    assert "s.web_results) ? s.web_results.slice(0, 5)" in page
    assert 'title.rel = "noopener noreferrer"' in page
    assert "const phrase = `read result ${i + 1}`;" in page
    assert "sendText(phrase)" in page and "read result ${i + 1}`" in page
    assert 'webResults.textContent = "";' in page
    assert "innerHTML" not in page and "insertAdjacentHTML" not in page


def test_only_this_computer_and_only_reading(view):
    v, _, _, _ = view
    assert get(v, "/", host="evil.example.com")[0] == 403          # a DNS-rebinding page gets nothing
    assert get(v, "/state", host=f"localhost:{v.port}")[0] == 200
    assert get(v, "/", method="POST")[0] == 405
    assert v._server.server_address[0] == "127.0.0.1"


def test_the_news_map_is_served_once_there_is_one(view):
    v, _, maps, tmp = view
    assert get(v, "/map")[0] == 404
    (tmp / "map.html").write_text("<h1>map</h1>")
    maps["file"] = tmp / "map.html"
    assert get(v, "/map") == (200, b"<h1>map</h1>")


def test_live_events_reach_the_page(view):
    v, state, _, _ = view
    conn = http.client.HTTPConnection("127.0.0.1", v.port, timeout=5)
    conn.request("GET", "/events", headers={"Host": f"127.0.0.1:{v.port}"})
    r = conn.getresponse()
    assert r.getheader("Content-Type") == "text/event-stream"
    time.sleep(0.2)
    state["mode"] = "speaking"                                      # the orb follows the mode
    v.publish("jarvis", text="Opening notepad.", speaker="Jarvis")
    seen, deadline = [], time.time() + 5
    def done():
        return any(e["kind"] == "jarvis" for e in seen) and any(
            e.get("state", {}).get("mode") == "speaking" for e in seen)

    while time.time() < deadline and not done():
        line = r.fp.readline().decode().strip()
        if line.startswith("data: "):
            seen.append(json.loads(line[6:]))
    conn.close()
    kinds = {e["kind"] for e in seen}
    assert "jarvis" in kinds and any(e.get("state", {}).get("mode") == "speaking" for e in seen)


class FakeView:
    def __init__(self):
        self.events = []

    def publish(self, kind, **data):
        self.events.append((kind, data))


async def test_the_app_sends_what_was_said(settings, monkeypatch):
    from conftest import FakeClient

    from jarvis.agent.llm import FallbackLLM, Provider
    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("groq", "m", FakeClient(["Hello, sir."]))]),
              out=lambda *a, **k: None)
    app.view = FakeView()
    await app.handle_text("hi there")
    assert app.view.events == [("you", {"text": "hi there", "source": "keyboard"}),
                               ("jarvis", {"text": "Hello, sir.", "speaker": "Jarvis", "provider": "groq"})]
    snap = app._snapshot()
    assert snap["speaker"] == "Jarvis" and snap["mode"] == "idle" and snap["timers"] == [] and snap["news"] == []
    trace = snap["turn"]
    assert set(trace) == {"id", "state", "kind", "elapsed_ms", "stages"}
    assert trace["state"] == "completed" and trace["kind"] == "chat"
    assert all(set(stage) == {"stage", "status", "elapsed_ms"} for stage in trace["stages"])
    # the System panel: this run's numbers, no text
    session = snap["session"]
    assert session["requests"] == 1 and session["answered"] == 1 and session["first_ms_last"] is not None
    assert all(value is None or isinstance(value, (bool, int, float)) for value in session.values())


def test_a_reply_made_without_a_model_names_none(settings):
    # llm.last_provider is never reset: a timer set after a chat must not show the chat's model.
    from jarvis.runtime.context import TurnStage
    app = App(settings, Telemetry.disabled(), out=lambda *a, **k: None)
    app.view = FakeView()
    app.llm.last_provider = "groq"
    app._after_reply("set a timer for 5 minutes", "Timer set.", app.telemetry.turn(source="keyboard"))
    chat = app.telemetry.turn(source="keyboard")
    chat.step(TurnStage.MODEL, provider="groq_oss", route="talk")
    app._after_reply("hi", "Hello, sir.", chat)
    replies = [data["provider"] for kind, data in app.view.events if kind == "jarvis"]
    assert replies == ["", "groq_oss"]


def test_snapshot_exposes_at_most_five_bounded_web_results(settings):
    from jarvis.knowledge.web_reader import SearchResult
    from jarvis.tools.web import WebTools

    results = [SearchResult(f"Result {n}", f"https://site{n}.example/story", f"site{n}.example", "Snippet")
               for n in range(6)]
    app = App(settings, Telemetry.disabled(), out=lambda *a, **k: None,
              web=WebTools(opener=lambda _url: None, listed_web=results))

    snapshot = app._snapshot()

    assert len(snapshot["web_results"]) == 5
    assert snapshot["web_results"][0] == {
        "title": "Result 0", "url": "https://site0.example/story",
        "source": "site0.example", "snippet": "Snippet",
    }


def test_jarvis_opens_only_its_own_pages(monkeypatch):
    # The web tools' opener takes only YouTube and Bing, so it refused the window (ValueError on the laptop).
    import webbrowser

    from jarvis.ui.server import open_page
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    monkeypatch.setattr("sys.platform", "linux")
    open_page("http://127.0.0.1:8765/")
    open_page("file:///C:/Users/me/Documents/Jarvis/news/news-map.html")
    assert opened == ["http://127.0.0.1:8765/", "file:///C:/Users/me/Documents/Jarvis/news/news-map.html"]
    for other in ("https://example.com/", "https://www.youtube.com/", "http://192.168.1.5:8765/", "javascript:alert(1)"):
        with pytest.raises(ValueError):
            open_page(other)


def test_the_news_map_opens_from_the_window_when_it_runs(settings, monkeypatch):
    # On the laptop, Edge was found and opened for real (30 Oct): the app window is a stand-in here.
    opened = []
    monkeypatch.setattr("jarvis.ui.server.open_page", lambda url, browser="edge": opened.append(url))
    monkeypatch.setattr("jarvis.ui.app_window.open_app_window", lambda url, size=None: opened.append(("app", url)) or True)
    app = App(settings, Telemetry.disabled(), out=lambda *a, **k: None)
    app._open_map("file:///tmp/news-map.html")                    # no window: the file itself
    app.view = LiveView(port=0)
    app._open_map("file:///tmp/news-map.html")                    # the window isn't open: a window of its own
    app.view = SimpleNamespace(viewers=1, url="http://127.0.0.1:8765/")
    app.view.publish = lambda kind, **data: opened.append((kind, data["url"][:5]))
    app._open_map("file:///tmp/news-map.html")                    # the window is open: inside it
    assert opened == ["file:///tmp/news-map.html", ("app", "http://127.0.0.1:0/map"), ("map", "/map?")]


async def test_a_spoken_turn_reaches_the_window(settings):
    # 30 Oct: in voice mode the window's conversation stayed "Nothing yet".
    from test_voice_pipeline import AUDIO, FakeWhisper, make_voice_app
    app, *_ = make_voice_app(settings, ["Hello, sir."], FakeWhisper(texts={"en": "tell me something nice"}))
    app.view = FakeView()
    assert await app.voice_turn(AUDIO, 1.0) == "Hello, sir."
    assert app.view.events == [("you", {"text": "tell me something nice", "source": "voice"}),
                               ("jarvis", {"text": "Hello, sir.", "speaker": "Jarvis", "provider": "fake"})]


def test_the_orb_shows_speaking_while_the_voice_plays(settings):
    # 30 Oct: the orb said "thinking" while Jarvis spoke; nothing ever set "speaking".
    from types import SimpleNamespace

    from jarvis.state import Mode
    app = App(settings, Telemetry.disabled(), out=lambda *a, **k: None)
    app.sink = SimpleNamespace(busy=False)                          # the player: is audio playing?
    for mode, busy, shown in [(Mode.LISTENING, False, "listening"), (Mode.THINKING, False, "thinking"),
                              (Mode.THINKING, True, "speaking"), (Mode.IDLE, True, "speaking"),
                              (Mode.IDLE, False, "idle"), (Mode.LISTENING, True, "listening"),
                              (Mode.PAUSED, True, "paused")]:
        app.state.mode, app.sink.busy = mode, busy
        assert app._snapshot()["mode"] == shown, (mode, busy)


# ---- the window as an app: typing in it, its own window, one Jarvis at a time ----------------
def post(view, body, origin=None, token=None, kind="application/json", host=None):
    conn = http.client.HTTPConnection("127.0.0.1", view.port, timeout=5)
    headers = {"Host": host or f"127.0.0.1:{view.port}", "Content-Type": kind}
    if origin is not False:
        headers["Origin"] = origin or f"http://127.0.0.1:{view.port}"
    if token is not False:
        headers["X-Jarvis-Token"] = token or view.token
    conn.request("POST", "/say", body=body, headers=headers)
    status = conn.getresponse().status
    conn.close()
    return status


def test_a_line_typed_in_the_window_reaches_jarvis_and_only_from_it():
    typed = []
    v = LiveView(port=0, on_text=typed.append)
    v.start()
    try:
        page = get(v, "/")[1].decode()
        assert v.token in page and "__JARVIS_TOKEN__" not in page
        assert post(v, json.dumps({"text": "  what's the weather?  "})) == 202 and typed == ["what's the weather?"]
        # a web page elsewhere: wrong origin, no token, or a plain form
        assert post(v, json.dumps({"text": "delete"}), origin="https://evil.example") == 403
        assert post(v, json.dumps({"text": "delete"}), token=False) == 403
        assert post(v, json.dumps({"text": "delete"}), token="guess") == 403
        assert post(v, "text=delete", kind="application/x-www-form-urlencoded") == 403
        assert post(v, json.dumps({"text": "delete"}), host="evil.example") == 403
        assert post(v, "not json") == 400 and typed == ["what's the weather?"]
        assert get(v, "/favicon.ico")[0] == 200
    finally:
        v.stop()
    assert LiveView(port=0).on_text is None                         # without a handler: read-only


def test_jarvis_opens_as_an_app_window_on_his_own_address():
    from jarvis.ui.app_window import find_browser, open_app_window, window_command
    cmd = window_command("msedge.exe", "http://127.0.0.1:8765/", (1280, 820), profile=None)
    assert cmd[1] == "--app=http://127.0.0.1:8765/" and "--window-size=1280,820" in cmd
    assert any(c.startswith("--user-data-dir=") and c.endswith("window") for c in cmd)
    with pytest.raises(ValueError):
        window_command("msedge.exe", "https://example.com/")
    started = []
    assert open_app_window("http://127.0.0.1:8765/", browser="edge", popen=lambda c, **k: started.append(c))
    assert started[0][:2] == ["edge", "--app=http://127.0.0.1:8765/"]
    assert find_browser("linux", which=lambda n: "/usr/bin/chromium" if n == "chromium" else None) == "/usr/bin/chromium"
    assert find_browser("linux", which=lambda n: None) is None
    env = {"ProgramFiles(x86)": "C:/PF86", "ProgramFiles": "C:/PF"}
    found = find_browser("win32", env=env, exists=lambda p: "Edge" in str(p) and "PF86" in str(p))
    assert found is not None and found.replace("\\", "/").endswith("Microsoft/Edge/Application/msedge.exe")


def test_a_second_start_opens_the_running_jarvis_window(settings, monkeypatch):
    from jarvis.__main__ import open_running_window
    from jarvis.ui.server import running_jarvis
    v = LiveView(lambda: {"mode": "idle"}, port=0)
    v.start()
    opened = []
    monkeypatch.setattr("jarvis.ui.app_window.open_app_window", lambda url, size=None, **k: opened.append(url) or True)
    try:
        settings.raw["window"].update(enabled=True, port=v.port, style="app")
        assert running_jarvis(v.port) and open_running_window(settings) and opened == [v.url]
    finally:
        v.stop()
    assert not running_jarvis(v.port) and not open_running_window(settings)


async def test_typing_quit_in_the_window_or_closing_it_stops_jarvis(settings):
    import asyncio

    from conftest import FakeClient

    from jarvis.agent.llm import FallbackLLM, Provider
    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("groq", "m", FakeClient(["Fine, sir."]))]),
              out=lambda *a, **k: None)
    app._input = lambda prompt: time.sleep(30)                      # nobody types in the console
    app._loop = asyncio.get_running_loop()
    app.view = FakeView()
    await app._window_line("how are you")
    assert app.history[-1]["content"] == "Fine, sir." and app.view.events[0] == ("you", {"text": "how are you",
                                                                                         "source": "window"})
    loop_task = asyncio.create_task(app._keyboard_loop(asyncio.get_running_loop()))
    await asyncio.sleep(0.05)
    await app._window_line("/quit")                                 # the console read is still waiting
    await asyncio.wait_for(loop_task, 2)
    # closing the window: it was open, then nobody is watching for the grace period
    app._quit.clear()
    app.view = SimpleNamespace(viewers=1)
    watcher = asyncio.create_task(app._watch_window_closed(grace_s=0.1, poll_s=0.02))
    await asyncio.sleep(0.06)
    app.view.viewers = 0
    await asyncio.wait_for(watcher, 2)
    assert app._quit.is_set()


async def test_console_lines_still_work(settings):
    import asyncio

    from conftest import FakeClient

    from jarvis.agent.llm import FallbackLLM, Provider
    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("groq", "m", FakeClient(["Hi."]))]),
              out=lambda *a, **k: None)
    lines = iter(["hello there", "", "/quit"])
    app._input = lambda prompt: next(lines)
    await asyncio.wait_for(app._keyboard_loop(asyncio.get_running_loop()), 3)
    assert app.history[-1]["content"] == "Hi."


async def test_closing_jarvis_cancels_a_pending_window_answer(settings):
    import asyncio

    import pytest
    from conftest import FakeClient
    from jarvis.agent.llm import FallbackLLM, Provider

    entered, cancelled = asyncio.Event(), asyncio.Event()

    class WaitingClient(FakeClient):
        async def create(self, *args, **kwargs):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("f", "m", WaitingClient())]),
              out=lambda *a, **k: None)
    task = asyncio.create_task(app._window_line("Explain angular momentum"))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        app._request_quit()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        assert cancelled.is_set() and not app._active_turns and app.archive.stats()["count"] == 0
        await app._window_line("A late UI request after closing")
        assert not app._active_turns
    finally:
        task.cancel()


async def test_quitting_during_a_console_answer_finishes_run_and_cleans_owned_ollama(settings, monkeypatch):
    import asyncio

    from conftest import FakeClient
    from jarvis.agent.llm import FallbackLLM, Provider

    entered = asyncio.Event()

    class WaitingClient(FakeClient):
        async def create(self, *args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("f", "m", WaitingClient())]),
              out=lambda *a, **k: None)
    closed = []
    app._ollama = SimpleNamespace(close=lambda stop_on_exit: closed.append(stop_on_exit))
    app.standin = None
    monkeypatch.setattr(app, "_note_machine", lambda: None)
    monkeypatch.setattr(app, "_start_window", lambda: None)
    app._input = lambda prompt: "Explain inertia"
    settings.raw.setdefault("gestures", {})["enabled"] = False
    task = asyncio.create_task(app.run(enable_hotkey=False))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        app._request_quit()
        await asyncio.wait_for(task, 2)
        assert closed == [True] and not app._active_turns
        assert app._ollama_start.done()
    finally:
        task.cancel()


@pytest.mark.parametrize("external_cancel", [False, True])
async def test_quitting_during_greeting_still_cleans_ollama(settings, monkeypatch, external_cancel):
    import asyncio

    from conftest import FakeClient
    from jarvis.agent.llm import FallbackLLM, Provider

    entered = asyncio.Event()

    async def greeting():
        entered.set()
        await asyncio.Event().wait()

    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("f", "m", FakeClient())]),
              out=lambda *a, **k: None)
    closed = []
    app._ollama = SimpleNamespace(close=lambda stop_on_exit: closed.append(stop_on_exit))
    app.standin = None
    monkeypatch.setattr(app, "_note_machine", lambda: None)
    monkeypatch.setattr(app, "_start_window", lambda: None)
    monkeypatch.setattr(app, "greet", greeting)
    settings.raw.setdefault("gestures", {})["enabled"] = False
    task = asyncio.create_task(app.run(enable_hotkey=False))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        if external_cancel:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 2)
        else:
            app._request_quit()
            await asyncio.wait_for(task, 2)
        assert closed == [True] and app._ollama_start.done() and app._run_task is None
    finally:
        task.cancel()


def test_the_page_tells_which_panel_and_gets_the_board():
    panels = []
    v = LiveView(port=0, on_ui=panels.append, board=lambda: {"title": "Gaussian", "steps": []})
    v.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", v.port, timeout=5)
        conn.request("POST", "/ui", body=json.dumps({"panel": "map"}), headers={
            "Host": f"127.0.0.1:{v.port}", "Origin": f"http://127.0.0.1:{v.port}", "X-Jarvis-Token": v.token,
            "Content-Type": "application/json"})
        assert conn.getresponse().status == 202 and panels == [{"panel": "map"}]
        conn.close()
        assert json.loads(get(v, "/board")[1]) == {"title": "Gaussian", "steps": []}
        conn = http.client.HTTPConnection("127.0.0.1", v.port, timeout=5)
        conn.request("POST", "/ui", body=json.dumps({"panel": ""}), headers={
            "Host": f"127.0.0.1:{v.port}", "Origin": "https://evil.example", "X-Jarvis-Token": v.token,
            "Content-Type": "application/json"})
        assert conn.getresponse().status == 403 and panels == [{"panel": "map"}]
        conn.close()
    finally:
        v.stop()


# ---- the liquid orb (ui/orb.js, 4 Nov) ----------------------------------------------------------------
def test_the_orb_script_is_served_and_the_page_falls_back_without_webgl(view):
    v, _, _, _ = view
    status, body = get(v, "/orb.js")
    assert status == 200 and b"window.JarvisOrb" in body and b"gl_FragColor" in body
    page = get(v, "/")[1]
    assert b'src="/orb.js"' in page and b'ctx = canvas.getContext("2d")' in page    # the particle sphere, if no WebGL
    # "ෆ්‍රයිඩේ (Friday)" turns the window teal too (4 Nov: only an exact "Friday" did)
    assert b'/friday/i.test(s.speaker' in page and b"smoothstep(0.80, 0.99, length(uv))" in get(v, "/orb.js")[1]


def test_the_orb_hears_jarvis_and_you_as_loudness_only(settings):
    import numpy as np

    from jarvis.state import Mode
    from jarvis.voice.player import AudioPlayer
    shown = []
    app = App(settings, Telemetry.disabled(), out=lambda *a, **k: None)
    app.view = SimpleNamespace(publish=lambda kind, **d: shown.append((kind, d)))
    t = np.arange(24000) / 24000
    app._voice_envelope((0.2 * np.sin(2 * np.pi * 220 * t) * (t < 0.5)).astype(np.float32), 24000)
    kind, data = shown[-1]
    assert kind == "voice" and data["step"] == 0.05 and len(data["env"]) == 20
    assert min(data["env"][:10]) > 0.7 and max(data["env"][10:]) < 0.05              # loud, then silence
    app._mic_level(np.full(1600, 0.1, np.float32))
    assert shown[-1][0] == "voice"                                                    # not listening: nothing sent
    app.state.mode = Mode.LISTENING
    app._mic_level(np.full(1600, 0.1, np.float32))
    assert shown[-1][0] == "mic" and 0 < shown[-1][1]["level"] <= 1

    played = []
    backend = SimpleNamespace(play=lambda audio, sr, stop: played.append(len(audio)), stop=lambda: None)
    player = AudioPlayer(backend)
    player.on_play = lambda audio, sr: played.append(("orb", sr))
    player.play(np.zeros(100, np.float32), 24000)
    player.wait_idle(2)
    assert played == [("orb", 24000), 100]                                             # the orb first, then the sound


# ---- the new window (6 Dec): saved chats on the left, the chat under the orb, System on the right ----
def history(view, query="", token=None, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", view.port, timeout=5)
    headers = {"Host": host or f"127.0.0.1:{view.port}"}
    if token is not False:
        headers["X-Jarvis-Token"] = token or view.token
    conn.request("GET", "/history" + query, headers=headers)
    r = conn.getresponse()
    body = r.read()
    conn.close()
    return r.status, (json.loads(body) if r.status == 200 else body)


def test_saved_chats_are_read_only_with_the_pages_token():
    asked = []

    def chats(query, session):
        asked.append((query, session))
        return {"enabled": True, "sessions": [], "count": 0} if not session else {"exchanges": []}

    v = LiveView(port=0, chats=chats)
    v.start()
    try:
        assert history(v, "?q=lora%20range") == (200, {"enabled": True, "sessions": [], "count": 0})
        assert history(v, "?session=aaaa1111")[0] == 200 and history(v, "?session=day:2026-11-01")[0] == 200
        assert asked == [("lora range", ""), ("", "aaaa1111"), ("", "day:2026-11-01")]
        # the whole archive: another site (no token, a guess) or a DNS trick gets nothing
        assert history(v, token=False)[0] == 403 and history(v, token="guess")[0] == 403
        assert history(v, token="ünïcode")[0] == 403
        assert history(v, host="evil.example")[0] == 403
        assert history(v, "?session=../../etc")[0] == 400 and history(v, "?session=day:x")[0] == 400
        history(v, "?q=" + "a" * 500)
        assert len(asked[-1][0]) == 200
    finally:
        v.stop()
    off = LiveView(port=0)                                         # no archive: the sidebar says so
    off.start()
    try:
        assert history(off) == (200, {"enabled": False})
    finally:
        off.stop()


def test_a_broken_archive_does_not_break_the_window():
    def chats(query, session):
        raise OSError("disk")

    v = LiveView(port=0, chats=chats)
    v.start()
    try:
        status, body = history(v)
        assert status == 200 and body["error"] and "disk" not in json.dumps(body)
    finally:
        v.stop()


def test_the_app_lists_and_reads_its_saved_chats(settings, tmp_path):
    app = App(settings, Telemetry.disabled(), out=lambda *a, **k: None)
    if app.archive is None:
        assert app._window_chats("", "") == {"enabled": False}
        return
    app.archive.add("what is LoRa?", "Long range radio.", session=app.telemetry.session_id)
    listed = app._window_chats("lora", "")
    assert listed["enabled"] and listed["now"] == app.telemetry.session_id and listed["count"] >= 1
    assert listed["sessions"][0]["key"] == app.telemetry.session_id
    read = app._window_chats("", app.telemetry.session_id)
    assert [x["question"] for x in read["exchanges"]] == ["what is LoRa?"]
    app.archive = None
    assert app._window_chats("", "") == {"enabled": False}


def test_the_page_has_the_three_columns_and_both_themes(view):
    v, _, _, _ = view
    page = get(v, "/")[1].decode("utf-8")
    for part in ('id="history"', 'id="histSearch"', 'id="thread"', 'id="pastThread"', 'id="system"',
                 'id="themeBtn"', 'id="historyBtn"', 'id="sysRequests"', 'id="sysGpu"', 'id="panelCap"'):
        assert part in page, part
    assert 'data-theme="dark"' in page and ':root[data-theme="light"]' in page
    assert 'localStorage.getItem("jarvisTheme")' in page.split("</head>")[0]      # set before the page is drawn
    assert ':root[data-theme="light"] #panel' not in page                         # the panels follow it (6 Dec)
    assert '"X-Jarvis-Token": TOKEN' in page.split("function histGet")[1][:200]   # the sidebar sends the token
    assert "Iskoola Pota" in page and "Nirmala UI" in page                         # Sinhala and Tamil letters
    assert "innerHTML" not in page and "insertAdjacentHTML" not in page


def test_the_panels_draw_in_the_theme_s_colours(view):
    """6 Dec, Adhi chose it: the board, lessons, 3D models, worked problems and maps follow light/dark too."""
    import re
    import sys
    from pathlib import Path

    v, _, _, _ = view
    page = get(v, "/")[1].decode("utf-8")
    ui = Path(__file__).resolve().parents[1] / "src" / "jarvis" / "ui"
    dark = page.split(":root {", 1)[1].split("}", 1)[0]
    light = page.split(':root[data-theme="light"] {', 1)[1].split("}", 1)[0]
    problem = (ui / "problem.js").read_text(encoding="utf-8")
    roles = re.findall(r"(\w+): \"#", problem.split("const DARK = {", 1)[1].split("};", 1)[0])
    assert {"strong", "ghost", "grid", "ground", "off", "fill"} <= set(roles)
    for role in roles:                                             # every colour problem.js reads is in both themes
        assert re.search(rf"--{role}:#[0-9a-f]{{6}};", dark) and re.search(rf"--{role}:#[0-9a-f]{{6}};", light), role
    for name in ("problem.js", "explore.js"):                      # their styles are the theme's, not fixed
        js = (ui / name).read_text(encoding="utf-8")
        css = js.split("css.textContent = `", 1)[1].split("`;", 1)[0]
        assert not re.findall(r"#[0-9a-fA-F]{3,8}\b|\$\{C\.", css), name
    assert "paint();" in problem.split("function canvasIn", 1)[1].split("function text(", 1)[0]   # read again as it draws
    lesson = (ui / "lesson.js").read_text(encoding="utf-8")
    assert "retheme," in lesson and "JarvisLesson.retheme()" in page.split("function setTheme", 1)[1][:900]
    diagrams = lesson.split("function mermaidConfig", 1)[1].split("function comeIn", 1)[0]
    assert 'theme: "base", look: "neo"' in diagrams and 'securityLevel: "strict"' in diagrams   # Jarvis's look, still strict
    assert "const c = C()" in diagrams and "gradientStart: c.cyan" in diagrams           # from the window's colours
    assert 'pieOpacity: "1"' in diagrams and "[c.cyan, c.violet, c.muted, c.teal]" in diagrams  # bright slices; no muddy quadrant
    assert "mermaid@12." in lesson and "prefers-reduced-motion" in lesson                 # 12 has "neo"; motion can be off
    assert 'still = v.kind === "diagram"' in lesson                                       # a theme switch redraws it still
    assert 'const COLOURS = ["var(--cyan)", "var(--amber)", "var(--violet)"]' in page   # the board's graphs
    assert "hi = new T.Color(C().amber)" in lesson and "color: C().amber" in lesson      # 3D scenes: not pale on white
    assert "colours = [t.cyan, t.amber, t.violet]" in lesson                             # MATLAB plot3 curves

    sys.path.insert(0, str(Path(__file__).parent))
    from test_world_weather import NOW, Web, WorldWeather

    from jarvis.knowledge.news_map import page as news_page
    from jarvis.knowledge.weather_map import page as daily_page
    from jarvis.knowledge.world_weather_map import page as world_page
    world = world_page(WorldWeather(get=Web(), now=lambda: NOW).get_world(), [], "Weather", NOW)
    for html in (news_page([], "News", NOW), daily_page([], [], "Weather", NOW), world):
        assert 'localStorage.getItem("jarvisTheme")' in html.split("</head>", 1)[0]       # before it's drawn
        assert 'html[data-theme="light"]' in html and "layers[isLight() ? 'Streets' : 'Dark']" in html
        assert "addEventListener('storage'" in html                                      # follows a switch
    assert "isLight() ? 'rgba(15,27,38" in world                                         # wind streaks show on white


def test_a_lesson_s_view_fits_its_box_and_reads_well(view):
    """7 Dec, Adhi's screenshot of the black hole: cut off at the right, "r_s", "10^23", "evaporates in 0 years"."""
    from pathlib import Path

    v, _, _, _ = view
    page = get(v, "/")[1].decode("utf-8")
    ui = Path(__file__).resolve().parents[1] / "src" / "jarvis" / "ui"
    problem = (ui / "problem.js").read_text(encoding="utf-8")
    # sized by CSS: unsized, a 125% display showed it 1.25 times too big in a lesson, cut off
    assert 'c.style.cssText = "display:block;width:100%;height:100%"' in problem.split("function canvasIn", 1)[1][:600]
    assert "s = sup(s);" in problem.split("function text(", 1)[1][:200]                 # 10^23 drawn as 10²³
    hole = problem.split("function blackHoleView", 1)[1].split("function matrixView", 1)[0]
    assert "duration(v.lifetime_s)" in hole and "3.156e7)} years" not in hole          # 8.4 × 10⁻¹⁷ seconds, not 0 years
    assert 'ctx.fillStyle = "#000"' in hole and "r_s" not in hole                       # black in both themes; words
    assert 'show("hawking")' in hole and "calm" in hole                                 # the pairs; still if asked
    lesson = (ui / "lesson.js").read_text(encoding="utf-8")
    assert lesson.count("drawView(box, visual.data, visual.highlight || {})") == 2      # a step's highlight reaches it
    bar = page.split("#panel .bar {", 1)[1].split("}", 1)[0]
    assert "flex-wrap:wrap" in bar and "#lessonCtl button:first-child" in page         # rows, not squeezed buttons


def test_every_view_keeps_its_words_clear_of_its_drawing():
    """7 Dec, the audit of all 27 views at 560 x 320 and 1000 x 460: titles over graphs, labels on lines, the rolling
    race in a heap on one slope, the collision as two blocks and bare bars."""
    from pathlib import Path

    problem = (Path(__file__).resolve().parents[1] / "src" / "jarvis" / "ui" / "problem.js").read_text(encoding="utf-8")
    part = lambda a, b: problem.split(a, 1)[1].split(b, 1)[0]                          # noqa: E731
    assert 'function title(ctx, s, colour = C.text, size = 13) { text(ctx, s, 14, 16, colour, size, "left", "600", halo()); }' in problem
    assert problem.count("title(ctx, ") >= 20                                           # one way to put a title, haloed
    assert "Math.floor(room / 84)" in part("function motionView", "function ")           # as many graphs as fit
    assert "oy = cy - 35 * Math.cos(th)" in problem                                     # forces start at the body
    hyd = part("function hydrogen(", "function blochAt")
    assert "nameW" in hyd and "14, 38," in hyd                                          # names apart; the photon on its own line
    mink = part("function minkowskiView", "function blackHoleView")
    assert "roomy = lw >= 130" in mink and "wrap(ctx, s, maxW" in mink                  # the key beside the diagram
    pv = part("function pvView", "function inductionView")
    assert "const wide = w >= 720" in pv and "back where it began" in pv                # no table to cut off; no A twice
    assert "length: 120" in part("function fieldView", "function moleculeView")         # the arrows still read
    hit = part("function collisionView", "function roller")
    assert '"momentum (kg·m/s)"' in hit and '"kinetic energy (J)"' in hit and "J lost" in hit and '"?"' in hit
    race = part("function rotationView", "let th = 0;")
    assert "which shape gets to the bottom first?" in race and "roller(ctx, r.shape" in race and "ORD[rank[i]]" in race


def test_a_lesson_scene_draws_above_its_readout_and_names_its_parts():
    """7 Dec, the 11 lesson scenes at a lesson's size: the projectile's ground, the orbit's far side and the RC
    graph's time marks were under the readout, the 3D ripples were cut at the sides, and the lens, orbit and
    projectile had nothing named."""
    from pathlib import Path

    lesson = (Path(__file__).resolve().parents[1] / "src" / "jarvis" / "ui" / "lesson.js").read_text(encoding="utf-8")
    part = lambda a, b: lesson.split(a, 1)[1].split(b, 1)[0]                           # noqa: E731
    assert "const room = (out, h) => h - (out && out.offsetHeight ? out.offsetHeight + 14 : 0);" in lesson
    for scene, nxt in [("gas_box", "waves_3d"), ("string_wave", "pendulum"), ("pendulum", "projectile"),
                       ("projectile", "rc_circuit"), ("rc_circuit", "fourier"), ("orbit", "lens"), ("lens", "surface")]:
        assert "room(out, h)" in part(f"SCENES.{scene} = ", f"{nxt} = "), scene                 # drawn above the readout
    assert "camera.setViewOffset(w, h + rh, 0, rh, w, h)" in lesson and "1.8 / camera.aspect" in lesson   # 3D: centred, sides kept
    for scene in ("waves_3d", "field_3d"):
        assert "readout(box)" in part(f"SCENES.{scene} = ", "three(box"), scene                 # says what it shows
    assert "pow10(lg)" in part("SCENES.gas_box = ", "waves_3d")                                # 7.9 × 10²², not 10^22.9
    assert "highest ${" in part("SCENES.projectile = ", "rc_circuit") and "range ${" in part("SCENES.projectile = ", "rc_circuit")
    orbit, lens = part("SCENES.orbit = ", "SCENES.lens"), part("SCENES.lens = ", "const surface")
    assert '"Sun"' in orbit and '"closest"' in orbit and '"farthest"' in orbit
    assert '"object"' in lens and '"image (real)"' in lens and '"2F"' in lens and "quadraticCurveTo" in lens
    assert "compact = w < 440" in lesson                                                       # side by side in a lesson's box


def test_a_lesson_names_its_sources_or_says_it_has_none(view):
    """7 Dec: a lesson is planned from what Jarvis looked up (knowledge/grounding.py); the window says which
    sources, as links only to https pages, or that it comes from general knowledge."""
    v, _, _, _ = view
    page = get(v, "/")[1].decode("utf-8")
    assert '<div id="lessonFoot"><div id="lessonDots"></div><p id="lessonSources"></p></div>' in page
    shown = page.split("function lessonSources(d) {", 1)[1].split("\nfunction ", 1)[0]
    assert "lessonSources(d);" in page.split("function startLesson", 1)[1].split("JarvisLesson.start", 1)[0]
    assert r'/^https:\/\//.test(s.url || "")' in shown and 'a.rel = "noopener noreferrer"' in shown
    assert "From general knowledge; no source was checked." in shown and 'd.grounding === "general"' in shown
    assert "innerHTML" not in shown and "el(link ? \"a\" : \"span\", \"\", words)" in shown       # text, never markup
    assert "#lessonSources.general::before { background:var(--amber); }" in page
