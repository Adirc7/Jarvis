"""Telegram, text only: only allowed chats are answered, and from the phone only "just do it" tools run
(channels/telegram.py, tools/gate.py REMOTE_TURN, app.py _telegram_turn). No test reaches the network."""

import io
import json
import threading
import urllib.error
from datetime import datetime
from types import SimpleNamespace as NS

import pytest

from jarvis.agent.llm import FallbackLLM, Provider
from jarvis.app import App
from jarvis.channels.telegram import MAX_LEN, Telegram, TelegramError, split_message
from jarvis.proactive.reminders import Reminder, Reminders
from jarvis.telemetry import Telemetry
from jarvis.tools.desk_phrases import words_for
from jarvis.tools.desktop import DesktopTools
from jarvis.tools.gate import AT_THE_LAPTOP, ActionLog, Outcome
from jarvis.voice.sink import TextSink

TOKEN = "123456789:" + "AAH" + "x" * 32
NOW = 1_800_000_000.0


# ---- the Bot API, faked --------------------------------------------------------------------------
class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeTelegramServer:
    """Answers getUpdates from a script and records every sendMessage."""

    def __init__(self, batches=(), fail=None):
        self.batches = list(batches)
        self.fail = fail
        self.requests = []           # (method, body)
        self.sent = []               # (chat_id, text)

    def __call__(self, request, timeout=None):
        method = request.full_url.rsplit("/", 1)[1]
        body = json.loads(request.data.decode("utf-8"))
        self.requests.append((method, body))
        if self.fail is not None:
            raise self.fail
        if method == "getUpdates":
            result = self.batches.pop(0) if self.batches else []
        elif method == "sendMessage":
            self.sent.append((body["chat_id"], body["text"]))
            result = {"message_id": len(self.sent)}
        else:
            result = None
        return Response(json.dumps({"ok": True, "result": result}).encode("utf-8"))


def update(n, chat_id, text="hi", date=NOW, **chat):
    message = {"message_id": n, "date": date, "chat": {"id": chat_id, **chat}}
    if text is not None:
        message["text"] = text
    return {"update_id": n, "message": message}


def bot(server, allowed=(42,), **kwargs):
    got, strangers, problems = [], [], []
    tg = Telegram(TOKEN, allowed, on_message=lambda c, t: got.append((c, t)),
                  on_stranger=lambda c, name: strangers.append((c, name)), on_problem=problems.append,
                  opener=server, now=lambda: NOW, **kwargs)
    return tg, got, strangers, problems


# ---- the channel -------------------------------------------------------------------------------
def test_only_allowed_chats_are_heard_and_strangers_get_no_reply():
    server = FakeTelegramServer([[update(1, 42, "what's the time"), update(2, 999, "hello bot", username="eve"),
                                  update(3, 999, "hello??")]])
    tg, got, strangers, _ = bot(server)
    assert tg.poll_once() == 3
    assert got == [(42, "what's the time")]
    assert strangers == [(999, "eve")]                     # reported once, not per message
    assert server.sent == []                               # not even "go away"


def test_the_offset_moves_past_what_was_seen():
    server = FakeTelegramServer([[update(7, 42), update(8, 42)], []])
    tg, got, *_ = bot(server)
    tg.poll_once()
    tg.poll_once()
    offsets = [body["offset"] for method, body in server.requests if method == "getUpdates"]
    assert offsets == [0, 9] and len(got) == 2


def test_messages_sent_while_jarvis_was_off_are_not_acted_on():
    server = FakeTelegramServer([[update(1, 42, "shut down the laptop", date=NOW - 3600),
                                  update(2, 42, "and open chrome", date=NOW - 3500), update(3, 42, "hi")]])
    tg, got, *_ = bot(server)
    tg.poll_once()
    assert got == [(42, "hi")]
    assert server.sent == [(42, "I was off when you sent 2 messages, so I didn't act on them. "
                                "Send them again if you still need them.")]


def test_a_photo_or_sticker_gets_a_short_answer():
    server = FakeTelegramServer([[update(1, 42, text=None)]])
    tg, got, *_ = bot(server)
    tg.poll_once()
    assert got == [] and server.sent == [(42, "I only read text messages for now.")]


def test_a_long_reply_is_split_at_telegrams_limit():
    server = FakeTelegramServer()
    tg, *_ = bot(server)
    para = ("word " * 300).strip()
    text = "\n\n".join([para] * 8)                         # about 12,000 characters
    assert tg.send(42, text)
    pieces = [t for _, t in server.sent]
    assert len(pieces) == 4 and all(len(p) <= MAX_LEN for p in pieces)
    assert " ".join(p.replace("\n\n", " ") for p in pieces).split() == text.split()


def test_split_message_edges():
    assert split_message("short") == ["short"]
    assert split_message("   ") == []
    assert [len(p) for p in split_message("x" * 9000)] == [MAX_LEN, MAX_LEN, 9000 - 2 * MAX_LEN]


def test_a_wrong_token_is_reported_without_the_token():
    server = FakeTelegramServer(fail=urllib.error.HTTPError(
        "https://api.telegram.org/bot" + TOKEN + "/getUpdates", 401, "Unauthorized", {},
        io.BytesIO(json.dumps({"ok": False, "description": f"Unauthorized: {TOKEN}"}).encode())))
    tg, *_ = bot(server)
    with pytest.raises(TelegramError) as caught:
        tg.poll_once()
    assert TOKEN not in str(caught.value) and "Unauthorized" in str(caught.value)


def test_no_network_backs_off_and_says_so_once():
    server = FakeTelegramServer(fail=urllib.error.URLError("getaddrinfo failed"))
    problems = []
    tg = Telegram(TOKEN, [42], on_message=lambda c, t: None, opener=server, now=lambda: NOW,
                  on_problem=lambda text: (problems.append(text), tg._stop.set()))
    tg._run()                                              # the first failure stops it, for the test
    assert len(problems) == 1 and "getaddrinfo" in problems[0] and TOKEN not in problems[0]
    assert tg.backoff == 1.0


def test_a_failed_send_is_reported_not_raised():
    server = FakeTelegramServer(fail=urllib.error.URLError("offline"))
    tg, _, _, problems = bot(server)
    assert tg.send(42, "hello") is False and "couldn't send" in problems[0]


def test_the_thread_starts_and_stops():
    server = FakeTelegramServer()
    tg, *_ = bot(server, poll_s=0)
    tg.start()
    tg.stop()
    assert tg._thread is None


# ---- in the app ------------------------------------------------------------------------------------
class Stream:
    def __init__(self, chunks):
        self.chunks = chunks

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for c in self.chunks:
            yield c


class Model:
    """Answers with one tool call, or with text."""

    def __init__(self, tool=None, arguments="{}", text="It's sunny."):
        self.tool, self.arguments, self.text, self.messages = tool, arguments, text, None
        self.chat = NS(completions=NS(create=self.create))

    async def create(self, model, messages, stream=False, **kwargs):
        self.messages, self.kwargs = messages, kwargs
        if self.tool is None:
            return Stream([NS(choices=[NS(delta=NS(content=self.text, tool_calls=None))])])
        return Stream([NS(choices=[NS(delta=NS(content=None, tool_calls=[NS(index=0, function=NS(
            name=self.tool, arguments=self.arguments))]))])])


class ClickReady:
    """A confirm box that would approve: the phone must never get that far."""

    def __init__(self):
        self.seen, self.last_how = [], None

    def __call__(self, tool, args, words):
        self.seen.append(words)
        self.last_how = "click"
        return True


class LaptopSink(TextSink):
    """The laptop's voice: records anything it would say."""

    def __init__(self):
        super().__init__(lambda *a, **k: None)
        self.said = []

    async def say(self, text, lang, token=None):
        self.said.append(text)

    async def stream(self, pieces, lang, token, turn):
        parts = [p async for p in pieces]
        self.said.append("".join(parts))
        return "".join(parts)


class FakeBot:
    def __init__(self):
        self.allowed = {42}
        self.sent = []

    def send(self, chat_id, text):
        self.sent.append((chat_id, text))
        return True


@pytest.fixture
def phone(settings, tmp_path):
    def build(tool=None, arguments="{}", text="It's sunny."):
        box = ClickReady()
        desk = DesktopTools(tmp_path / "Jarvis", ActionLog(tmp_path / "logs"), confirm=box,
                            start=lambda target: None, running=set, press_volume=lambda d, n: None,
                            read_volume=lambda: None, screenshot=lambda p: p.write_bytes(b"0" * 200),
                            wait=lambda s: None, timer_factory=lambda s, done: NS(cancel=lambda: None),
                            now=lambda: datetime(2026, 12, 4, 9, 30),  # noqa: DTZ001
                            power=lambda action: box.seen.append(f"POWER {action}"))
        laptop = LaptopSink()
        out = []
        app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("f", "m", Model(tool, arguments, text))]),
                  out=lambda *a, **k: out.append(" ".join(map(str, a))), sink=laptop, desk=desk)
        app.telegram = FakeBot()
        return app, box, laptop, out
    return build


async def test_a_question_from_the_phone_is_answered_in_the_chat_and_not_spoken(phone):
    app, _, laptop, out = phone(text="It's sunny in Kandy.")
    reply = await app._telegram_turn(42, "how's the weather in Kandy")
    assert reply == "It's sunny in Kandy." and app.telegram.sent == [(42, "It's sunny in Kandy.")]
    assert laptop.said == []                                    # nobody's at the laptop
    assert any("[telegram] You: how's the weather in Kandy" in line for line in out)
    assert app.sink is laptop                                   # the quiet sink was only for that turn


@pytest.mark.parametrize(("tool", "arguments"), [
    ("delete_file", {"path": "notes/plan.txt"}),               # ask first
    ("create_note", {"text": "pwned"}),                        # do and log
    ("shutdown_pc", {}),                                       # ask first
])
async def test_from_the_phone_nothing_that_needs_a_click_runs_and_the_box_never_opens(phone, tmp_path, tool,
                                                                                      arguments):
    app, box, laptop, _ = phone(tool, json.dumps(arguments))
    (tmp_path / "Jarvis" / "notes").mkdir(parents=True)
    (tmp_path / "Jarvis" / "notes" / "plan.txt").write_text("keep me")
    reply = await app._telegram_turn(42, "do it")
    assert reply == AT_THE_LAPTOP and app.telegram.sent == [(42, AT_THE_LAPTOP)]
    assert box.seen == [] and laptop.said == []
    assert (tmp_path / "Jarvis" / "notes" / "plan.txt").read_text() == "keep me"
    assert sorted(p.name for p in (tmp_path / "Jarvis" / "notes").iterdir()) == ["plan.txt"]


async def test_just_do_it_tools_still_work_from_the_phone(phone):
    app, box, _, _ = phone("set_timer", json.dumps({"minutes": 5, "label": "tea"}))
    assert await app._telegram_turn(42, "five minute tea timer") == "Timer set for 5 minutes: tea."
    assert box.seen == [] and len(app.desk.timers) == 1


async def test_the_same_request_at_the_laptop_still_asks(phone, settings, tmp_path):
    app, box, *_ = phone("create_note", json.dumps({"text": "milk, bread", "title": "shopping"}))
    assert await app.handle_text("jot down milk and bread") == "Saved a note: 2026-12-04 0930 shopping."
    assert box.seen == []                                       # do and log: no box at the laptop either
    # A second Jarvis with its own state: the first one's token budget for this minute is kept in state/.
    settings.raw["general"]["state_dir"] = str(tmp_path / "state2")
    app2, box2, *_ = phone("delete_file", json.dumps({"path": "notes/2026-12-04 0930 shopping.txt"}))
    reply = await app2.handle_text("get rid of my shopping note")
    assert len(box2.seen) == 1, reply                           # at the laptop the box opens


async def test_phone_commands(phone):
    app, *_ = phone()
    assert (await app._telegram_turn(42, "/status")).startswith("Jarvis is on")
    assert "Reminders set:" in app.telegram.sent[-1][1]
    assert "/status, /stop" in await app._telegram_turn(42, "/start")
    assert await app._telegram_turn(42, "/quit") == "From Telegram only /status and /stop work."
    assert await app._telegram_turn(42, "/stop@jarvis_bot") == "Stopped."


def test_sinhala_reply_for_a_phone_refusal():
    out = Outcome("cancelled", AT_THE_LAPTOP, "delete_file", reasons=["remote"])
    assert words_for(out, "si").startswith("ඒකට ලැප්ටොප් එකේ ක්ලික් කරන්න ඕනේ")
    assert words_for(Outcome("cancelled", "Okay, I didn't do it.", "x"), "si") == "හරි, මම ඒක කළේ නෑ."


def test_telegram_stays_off_without_a_token_or_with_bad_chat_ids(settings, monkeypatch):
    out = []
    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("f", "m", Model())]),
              out=lambda *a, **k: out.append(" ".join(map(str, a))))
    app._start_telegram(None)
    assert app.telegram is None and out == []                   # off by default: not a word
    settings.raw["telegram"] = {"enabled": True, "allowed_chat_ids": [42]}
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    app._start_telegram(None)
    assert app.telegram is None and "no TELEGRAM_BOT_TOKEN" in out[-1]
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    settings.raw["telegram"]["allowed_chat_ids"] = ["me"]
    app._start_telegram(None)
    assert app.telegram is None and "should be numbers" in out[-1]


def test_a_stranger_is_reported_on_the_console(phone):
    app, _, _, out = phone()
    app._telegram_stranger(999, "eve")
    assert "chat 999 (eve) got no reply" in out[-1]


def test_reminders_can_go_to_the_phone_too(phone, settings):
    app, *_ = phone()
    settings.raw["telegram"] = {"reminders": True}
    app._reminder_due(Reminder(1, "call Amma", datetime(2026, 12, 4, 17, 0)))  # noqa: DTZ001
    assert app.telegram.sent == [(42, f"A reminder, {app.persona.address}: call Amma.")]
    settings.raw["telegram"] = {"reminders": False}
    app._reminder_due(Reminder(2, "lab report", datetime(2026, 12, 4, 18, 0)))  # noqa: DTZ001
    assert len(app.telegram.sent) == 1
