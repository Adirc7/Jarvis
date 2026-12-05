"""Reminders outlive a restart, ring once, and only go through the gate (proactive/reminders.py, tools/desktop.py)."""

import json
import threading
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from jarvis.agent.llm import FallbackLLM, Provider
from jarvis.app import App
from jarvis.proactive.reminders import BadTime, Reminders, resolve_due, when_words
from jarvis.telemetry import Telemetry
from jarvis.tools.desk_phrases import words_for
from jarvis.tools.desktop import DesktopTools
from jarvis.tools.gate import ActionLog
from conftest import FakeClient

THU = datetime(2026, 12, 3, 9, 30)          # a Thursday morning  # noqa: DTZ001


class Clock:
    def __init__(self, t=THU):
        self.t = t

    def __call__(self):
        return self.t


# ---- when a reminder is due ---------------------------------------------------------------
@pytest.mark.parametrize(("args", "due"), [
    ({"at": "17:00"}, datetime(2026, 12, 3, 17, 0)),                         # later today
    ({"at": "08:00"}, datetime(2026, 12, 4, 8, 0)),                          # already past today: tomorrow
    ({"at": "8:05", "day": "tomorrow"}, datetime(2026, 12, 4, 8, 5)),
    ({"at": "21:00", "day": "tonight"}, datetime(2026, 12, 3, 21, 0)),
    ({"at": "10:00", "day": "Friday"}, datetime(2026, 12, 4, 10, 0)),
    ({"at": "09:00", "day": "thursday"}, datetime(2026, 12, 10, 9, 0)),      # this Thursday has passed 09:00
    ({"at": "09:00", "day": "on Monday"}, datetime(2026, 12, 7, 9, 0)),
    ({"at": "18:00", "day": "20 December"}, datetime(2026, 12, 20, 18, 0)),
    ({"at": "18:00", "day": "Dec 20th"}, datetime(2026, 12, 20, 18, 0)),
    ({"at": "18:00", "day": "1 January"}, datetime(2027, 1, 1, 18, 0)),     # next year's
    ({"at": "18:00", "day": "2026-12-25"}, datetime(2026, 12, 25, 18, 0)),
    ({"in_minutes": 90}, datetime(2026, 12, 3, 11, 0)),
    # What gpt-oss-20b sent for "in 1 minute" (5 Dec): the time too, which agrees, or "" for it.
    ({"at": "09:35", "day": "today", "in_minutes": 5}, datetime(2026, 12, 3, 9, 35)),
    ({"at": "09:30", "day": "today", "in_minutes": 1}, datetime(2026, 12, 3, 9, 31)),   # "now" rounded down
    ({"at": "", "in_minutes": 5}, datetime(2026, 12, 3, 9, 35)),
])  # noqa: DTZ001
def test_the_day_is_worked_out_in_code_not_by_the_model(args, due):
    assert resolve_due(THU, **args) == due


@pytest.mark.parametrize(("args", "key"), [
    ({"at": "08:00", "day": "today"}, "reminder_past"),
    ({"at": "08:00", "day": "2026-12-01"}, "reminder_past"),
    ({"in_minutes": 60 * 24 * 400}, "reminder_too_far"),
    ({"at": "5pm"}, "reminder_bad_time"),
    ({"at": "17:00", "day": "someday"}, "reminder_bad_time"),
    ({"at": "17:00", "in_minutes": 5}, "reminder_bad_time"),     # they disagree
    ({}, "reminder_bad_time"),
    ({"at": "  "}, "reminder_bad_time"),
])
def test_times_that_cant_be_used_are_refused(args, key):
    with pytest.raises(BadTime) as caught:
        resolve_due(THU, **args)
    assert caught.value.key == key


def test_when_words():
    assert when_words(datetime(2026, 12, 3, 17, 0), THU) == "at 17:00 today"            # noqa: DTZ001
    assert when_words(datetime(2026, 12, 4, 8, 0), THU) == "tomorrow at 08:00"         # noqa: DTZ001
    assert when_words(datetime(2026, 12, 20, 18, 0), THU) == "on Sun 20 Dec at 18:00"  # noqa: DTZ001


# ---- the store ------------------------------------------------------------------------------
def test_a_reminder_survives_a_restart(tmp_path):
    path = tmp_path / "state" / "reminders.json"
    store = Reminders(path, now=Clock())
    first = store.add("call Amma", datetime(2026, 12, 3, 17, 0))  # noqa: DTZ001
    store.add("submit the lab report", datetime(2026, 12, 4, 8, 0))  # noqa: DTZ001
    assert not path.with_suffix(".tmp").exists()                     # written whole, then swapped in

    again = Reminders(path, now=Clock())                              # Jarvis restarted
    assert [(r.id, r.text) for r in again.pending()] == [(1, "call Amma"), (2, "submit the lab report")]
    assert again.missed == [] and again.problem == ""
    assert again.add("buy milk", datetime(2026, 12, 5, 9, 0)).id == 3  # noqa: DTZ001 - numbers carry on
    assert again.get(first.id).due == datetime(2026, 12, 3, 17, 0)    # noqa: DTZ001


def test_a_due_reminder_rings_once_and_is_gone(tmp_path):
    rang = []
    clock = Clock()
    store = Reminders(tmp_path / "r.json", now=clock, on_due=rang.append)
    store.add("call Amma", datetime(2026, 12, 3, 17, 0))  # noqa: DTZ001
    store.add("lab report", datetime(2026, 12, 4, 8, 0))  # noqa: DTZ001
    assert store.check(datetime(2026, 12, 3, 16, 59)) == [] and rang == []  # noqa: DTZ001
    assert store.seconds_to_next(datetime(2026, 12, 3, 16, 59, 30)) == 30   # noqa: DTZ001
    assert store.seconds_to_next(THU) == 60                                  # at most a minute's sleep
    assert [r.text for r in store.check(datetime(2026, 12, 3, 17, 0))] == ["call Amma"]  # noqa: DTZ001
    assert store.check(datetime(2026, 12, 3, 17, 1)) == []                   # noqa: DTZ001 - not twice
    assert [r.text for r in rang] == ["call Amma"]
    assert [r.text for r in Reminders(tmp_path / "r.json", now=clock).pending()] == ["lab report"]


def test_reminders_missed_while_jarvis_was_closed_are_said_once(tmp_path):
    path = tmp_path / "r.json"
    store = Reminders(path, now=Clock())
    store.add("call Amma", datetime(2026, 12, 3, 17, 0))   # noqa: DTZ001
    store.add("lab report", datetime(2026, 12, 4, 8, 0))   # noqa: DTZ001
    next_day = Reminders(path, now=Clock(datetime(2026, 12, 4, 7, 0)))  # noqa: DTZ001 - closed overnight
    assert [r.text for r in next_day.missed] == ["call Amma"]
    assert [r.text for r in next_day.pending()] == ["lab report"]
    assert Reminders(path, now=Clock(datetime(2026, 12, 4, 7, 5))).missed == []  # noqa: DTZ001 - said once


def test_one_due_just_before_the_start_rings_rather_than_being_missed(tmp_path):
    path = tmp_path / "r.json"
    Reminders(path, now=Clock()).add("call Amma", datetime(2026, 12, 3, 17, 0))  # noqa: DTZ001
    store = Reminders(path, now=Clock(datetime(2026, 12, 3, 17, 0, 30)))         # noqa: DTZ001
    assert store.missed == [] and [r.text for r in store.check()] == ["call Amma"]


def test_a_broken_file_is_kept_aside_and_jarvis_starts_empty(tmp_path):
    path = tmp_path / "r.json"
    path.write_text('{"reminders": [{"id": 1, "text": "x", "due": "not a time"}]}', encoding="utf-8")
    store = Reminders(path, now=Clock())
    assert store.pending() == [] and "couldn't be read" in store.problem
    assert (tmp_path / "r.bad.json").exists()
    store.add("call Amma", datetime(2026, 12, 3, 17, 0))  # noqa: DTZ001
    assert json.loads(path.read_text(encoding="utf-8"))["reminders"][0]["text"] == "call Amma"


def test_the_thread_rings_a_due_reminder_and_stops(tmp_path):
    rang = threading.Event()
    store = Reminders(tmp_path / "r.json", now=Clock(), on_due=lambda r: rang.set())
    store.add("call Amma", THU)                     # due now
    store.start()
    try:
        assert rang.wait(5)
    finally:
        store.stop()
    assert store._thread is None and store.pending() == []


def test_find_by_number_or_words(tmp_path):
    store = Reminders(tmp_path / "r.json", now=Clock())
    store.add("call Amma", datetime(2026, 12, 3, 17, 0))          # noqa: DTZ001
    store.add("call the bank", datetime(2026, 12, 4, 10, 0))      # noqa: DTZ001
    assert [r.id for r in store.find("#2")] == [2]
    assert [r.id for r in store.find("the reminder about Amma")] == [1]
    assert len(store.find("call")) == 2 and store.find("dentist") == [] and store.find("9") == []


# ---- the tools, through the gate -------------------------------------------------------------
def desk(tmp_path, clock=None, confirm=None):
    clock = clock or Clock()
    store = Reminders(tmp_path / "state" / "reminders.json", now=clock)
    tools = DesktopTools(tmp_path / "Jarvis", ActionLog(tmp_path / "logs"), confirm, start=lambda t: None,
                         running=set, press_volume=lambda d, n: None, read_volume=lambda: None,
                         screenshot=lambda p: None, wait=lambda s: None,
                         timer_factory=lambda s, done: NS(cancel=lambda: None), now=clock, reminders=store)
    return tools, store


def test_set_reminder_is_logged_verified_and_can_be_undone(tmp_path):
    tools, store = desk(tmp_path)
    out = tools.call("set_reminder", json.dumps({"text": "call Amma", "at": "17:00", "day": "tomorrow"}))
    assert out.status == "done" and out.tier == "do and log"
    assert out.text == "I'll remind you tomorrow at 17:00: call Amma."
    assert [r.due for r in store.pending()] == [datetime(2026, 12, 4, 17, 0)]  # noqa: DTZ001
    logged = (tmp_path / "logs").glob("actions-*.jsonl")
    assert any('"set_reminder"' in p.read_text(encoding="utf-8") for p in logged)

    undone = tools.call("undo_last_action")
    assert undone.text == "Reminder removed." and store.pending() == []


def test_set_reminder_from_a_page_or_the_phone_asks_first(tmp_path):
    asked = []
    tools, store = desk(tmp_path, confirm=lambda tool, args, words: asked.append(words) or False)
    out = tools.call("set_reminder", {"text": "visit evil.example", "in_minutes": 5}, untrusted=True)
    assert out.status == "cancelled" and asked == ['Set a reminder: "visit evil.example"'] and store.pending() == []


def test_a_past_time_or_a_bad_time_is_refused(tmp_path):
    tools, store = desk(tmp_path)
    past = tools.call("set_reminder", {"text": "x", "at": "08:00", "day": "today"})
    assert past.status == "failed" and "already passed" in past.text and store.pending() == []
    assert words_for(past, "si") == "ඒ වෙලාව දැනටමත් පහු වෙලා."
    assert tools.call("set_reminder", {"text": "x", "at": "5pm"}).status == "refused"    # the schema's pattern
    assert tools.call("set_reminder", {"text": "x", "at": "25:00"}).status == "refused"


def test_an_empty_time_from_the_model_passes_the_schema(tmp_path):
    tools, store = desk(tmp_path)
    out = tools.call("set_reminder", {"text": "drink water", "at": "", "day": "", "in_minutes": 2})
    assert out.status == "done" and [r.due for r in store.pending()] == [datetime(2026, 12, 3, 9, 32)]  # noqa: DTZ001


def test_list_and_cancel_by_words_and_undo_the_cancel(tmp_path):
    tools, store = desk(tmp_path)
    assert tools.call("list_reminders").text == "You have no reminders set."
    tools.call("set_reminder", {"text": "call Amma", "at": "17:00"})
    tools.call("set_reminder", {"text": "call the bank", "at": "10:00", "day": "friday"})
    listed = tools.call("list_reminders")
    assert listed.text == ("Your reminders: 1. call Amma, at 17:00 today; "
                           "2. call the bank, tomorrow at 10:00.")

    both = tools.call("cancel_reminder", {"which": "call"})
    assert both.status == "failed" and "say its number" in both.text and len(store.pending()) == 2
    done = tools.call("cancel_reminder", {"which": "Amma"})
    assert done.status == "done" and done.text == "Cancelled the reminder: call Amma."
    assert [r.text for r in store.pending()] == ["call the bank"]
    assert tools.call("undo_last_action").text == "Put the reminder back: call Amma."
    assert [r.id for r in store.pending()] == [1, 2]
    assert tools.call("cancel_reminder", {"which": "dentist"}).text == "I couldn't find that reminder."


def test_friday_says_it_in_sinhala(tmp_path):
    tools, _ = desk(tmp_path)
    out = tools.call("set_reminder", {"text": "අම්මට කෝල් කරන්න", "at": "17:00", "day": "tomorrow"})
    assert words_for(out, "si") == "හෙට 17:00ට මතක් කරන්නම්: අම්මට කෝල් කරන්න."


def test_no_reminder_tools_without_a_store(tmp_path):
    tools = DesktopTools(tmp_path / "Jarvis", ActionLog(None), None, timer_factory=lambda s, d: None)
    assert not {"set_reminder", "list_reminders", "cancel_reminder"} & tools.names()


# ---- in the app ------------------------------------------------------------------------------------
def make_app(settings, out, **kwargs):
    return App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("groq", "m", FakeClient(["ok"]))]),
               out=lambda *a, **k: out.append(" ".join(map(str, a))), **kwargs)


def test_the_app_rings_a_reminder_out_loud(settings, tmp_path):
    out = []
    tools, store = desk(tmp_path)
    app = make_app(settings, out, desk=tools)
    assert app.reminders is store
    store.add("call Amma", THU)
    store.check()                                        # no event loop running here: printed
    assert out[-1].strip() == f"Jarvis: A reminder, {app.persona.address}: call Amma."


async def test_missed_reminders_are_said_at_the_start_and_then_forgotten(settings):
    state = settings.path("general.state_dir", "state")
    state.mkdir(parents=True, exist_ok=True)
    yesterday = datetime.now() - timedelta(days=1)       # noqa: DTZ005 - the app uses local time
    (state / "reminders.json").write_text(json.dumps({"reminders": [
        {"id": 1, "text": "call Amma", "due": yesterday.isoformat(timespec="minutes")}]}), encoding="utf-8")
    out = []
    app = make_app(settings, out)
    assert app.reminders is not None and app.reminders.on_due == app._reminder_due
    try:
        await app._reminders_at_start()
    finally:
        app.reminders.stop()
    said = [line.strip() for line in out if "While you were away" in line]   # once (5 Dec: it was printed twice)
    assert len(said) == 1 and "call Amma (yesterday at" in said.pop()

    again = []
    app2 = make_app(settings, again)
    await app2._reminders_at_start()
    app2.reminders.stop()
    assert not any("While you were away" in line for line in again)


def test_reminders_can_be_turned_off(settings):
    settings.raw["reminders"] = {"enabled": False}
    assert make_app(settings, []).reminders is None
