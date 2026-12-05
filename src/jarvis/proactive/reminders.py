"""Reminders that survive a restart (Phase 5, proactive; IMPLEMENTATION_PLAN section O2).

A timer (tools/desktop.py, set_timer) lives only while Jarvis runs. A reminder is kept in
state/reminders.json, so "remind me at 5 to call Amma" still rings after the laptop was
restarted; one that fell due while Jarvis was closed is said once at the next start
("While you were away: ...").

One daemon thread waits until the next reminder is due (at most a minute at a time, so a
laptop waking from sleep catches up) and hands it to on_due, which the app says out loud.
check() does the work and takes the time, so the tests need no thread and no waiting.

Adapted from OpenJarvis (Apache-2.0): src/openjarvis/scheduler/scheduler.py and store.py
(the shape: a persisted store with "which are due", and one background thread with a stop
event. OpenJarvis keeps tasks in SQLite and polls on a fixed interval; Jarvis keeps a small
JSON file and sleeps until the next reminder).
"""

from __future__ import annotations

import json
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MAX_AHEAD = timedelta(days=366)
LATE_GRACE = timedelta(minutes=1)          # due this little before the start: rung now, not "while you were away"


@dataclass
class Reminder:
    id: int
    text: str
    due: datetime                          # local time, like the timers

    def to_json(self) -> dict:
        return {"id": self.id, "text": self.text, "due": self.due.isoformat(timespec="minutes")}


def when_words(due: datetime, now: datetime) -> str:
    """'at 17:00 today', 'tomorrow at 09:30', 'yesterday at 17:00', 'on Fri 12 Dec at 17:00'."""
    clock = f"{due:%H:%M}"
    if due.date() == now.date():
        return f"at {clock} today"
    if due.date() == (now + timedelta(days=1)).date():
        return f"tomorrow at {clock}"
    if due.date() == (now - timedelta(days=1)).date():
        return f"yesterday at {clock}"
    return f"on {due:%a %d %b} at {clock}"


class BadTime(ValueError):
    """A reminder time that can't be used; `key` picks the phrase in tools/desk_phrases.py."""

    def __init__(self, key: str, text: str):
        super().__init__(text)
        self.key = key


def _date_from(word: str, now: datetime) -> datetime | None:
    """'2026-12-20', '20 December', 'Dec 20', '20/12': the next such date (this year or next)."""
    try:
        return datetime.strptime(word, "%Y-%m-%d")
    except ValueError:
        pass
    word = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", word)
    for fmt in ("%d %B", "%B %d", "%d %b", "%b %d", "%d/%m"):
        try:
            date = datetime.strptime(f"{word} {now.year}", f"{fmt} %Y")
        except ValueError:
            continue
        return date if date.date() >= now.date() else date.replace(year=now.year + 1)
    return None


def resolve_due(now: datetime, *, at: str | None = None, day: str | None = None,
                in_minutes: float | None = None) -> datetime:
    """The moment a reminder is due, worked out here so the model never has to know the date.

    at: "HH:MM" (24-hour); day: as Adhi said it, "today", "tomorrow", a weekday, "20 December"
    or "YYYY-MM-DD" (without a day, a time already past today means tomorrow); or in_minutes
    on its own. BadTime says what's wrong.
    """
    if at is not None and not str(at).strip():
        at = None                                   # a model's "" means "not given"
    if at is not None and in_minutes is not None:
        # 5 Dec: for "in 1 minute" gpt-oss-20b sent at "21:13", day "today" and in_minutes 1. Fine when
        # they agree (within 2 minutes; `at` may be the current minute), and in_minutes is what was said.
        try:
            by_clock = resolve_due(now - timedelta(minutes=2), at=at, day=day)
        except BadTime:
            by_clock = None
        if by_clock is None or abs(by_clock - (now + timedelta(minutes=float(in_minutes)))) > timedelta(minutes=2):
            raise BadTime("reminder_bad_time", "the time and the number of minutes don't agree; give one of them")
        at = None
    if (at is None) == (in_minutes is None):
        raise BadTime("reminder_bad_time", "give either a time (at) or a number of minutes (in_minutes)")
    if in_minutes is not None:
        due = now + timedelta(minutes=float(in_minutes))
    else:
        m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(at).strip())
        if m is None:
            raise BadTime("reminder_bad_time", "the time should look like 17:30")
        hour, minute = int(m.group(1)), int(m.group(2))
        word = re.sub(r"\s+", " ", (day or "").strip().lower().removeprefix("on ").removeprefix("next "))
        if not word:
            due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if due <= now:
                due += timedelta(days=1)
        elif word in ("today", "tonight", "tomorrow"):
            base = now + timedelta(days=1) if word == "tomorrow" else now
            due = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        elif word in DAYS:
            ahead = (DAYS.index(word) - now.weekday()) % 7
            due = (now + timedelta(days=ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)
            if due <= now:
                due += timedelta(days=7)
        else:
            date = _date_from(word, now)
            if date is None:
                raise BadTime("reminder_bad_time", "the day should be today, tomorrow, a weekday or a date "
                                                   "like 20 December")
            due = date.replace(hour=hour, minute=minute)
    if due <= now:
        raise BadTime("reminder_past", "that time has already passed")
    if due - now > MAX_AHEAD:
        raise BadTime("reminder_too_far", "that's more than a year away")
    return due


class Reminders:
    """The store, and the thread that rings them."""

    def __init__(self, path: Path | str, *, now: Callable[[], datetime] = datetime.now,
                 on_due: Callable[[Reminder], None] = lambda r: None):
        self.path = Path(path)
        self.now = now
        self.on_due = on_due
        self.problem = ""                       # said once if the file couldn't be read
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._items: dict[int, Reminder] = {}
        self._next_id = 1
        self._load()
        start = self.now()
        # Due before Jarvis started: said once ("while you were away"), then gone.
        self.missed = sorted((r for r in self._items.values() if r.due < start - LATE_GRACE), key=lambda r: r.due)
        if self.missed:
            for r in self.missed:
                del self._items[r.id]
            self._save()

    # ---- the file ------------------------------------------------------------------------
    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            items = [Reminder(int(d["id"]), str(d["text"]), datetime.fromisoformat(d["due"]))
                     for d in data.get("reminders", [])]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            bad = self.path.with_suffix(".bad.json")
            try:
                self.path.replace(bad)
            except OSError:
                pass
            self.problem = f"Your reminders file couldn't be read ({type(exc).__name__}); it was kept as {bad.name}."
            return
        self._items = {r.id: r for r in items}
        self._next_id = max(self._items, default=0) + 1

    def _save(self) -> None:
        """Written to a new file first, then swapped in: a crash never leaves half a file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        items = sorted(self._items.values(), key=lambda r: r.due)
        tmp.write_text(json.dumps({"reminders": [r.to_json() for r in items]}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, self.path)

    # ---- what the tools use --------------------------------------------------------------
    def add(self, text: str, due: datetime) -> Reminder:
        with self._lock:
            reminder = Reminder(self._next_id, text.strip(), due.replace(second=0, microsecond=0))
            self._next_id += 1
            self._items[reminder.id] = reminder
            self._save()
        self._wake.set()                         # the thread may need to wake sooner now
        return reminder

    def put_back(self, reminder: Reminder) -> None:
        """Undo of a cancel: the same reminder, same number."""
        with self._lock:
            self._items[reminder.id] = reminder
            self._next_id = max(self._next_id, reminder.id + 1)
            self._save()
        self._wake.set()

    def remove(self, number: int) -> Reminder | None:
        with self._lock:
            reminder = self._items.pop(number, None)
            if reminder is not None:
                self._save()
        return reminder

    def get(self, number: int) -> Reminder | None:
        return self._items.get(number)

    def pending(self) -> list[Reminder]:
        return sorted(self._items.values(), key=lambda r: r.due)

    def find(self, which: str) -> list[Reminder]:
        """By number ("2", "#2") or by words in the text ("Amma", "call")."""
        which = which.strip().lower().lstrip("#")
        if which.isdigit():
            found = self._items.get(int(which))
            return [found] if found else []
        words = [w for w in re.findall(r"\w+", which) if w not in ("the", "my", "reminder", "to", "about")]
        return [r for r in self.pending() if words and all(w in r.text.lower() for w in words)]

    # ---- ringing -------------------------------------------------------------------------
    def check(self, now: datetime | None = None) -> list[Reminder]:
        """Ring every reminder that is due (the thread calls this; so can the tests)."""
        now = now or self.now()
        with self._lock:
            due = sorted((r for r in self._items.values() if r.due <= now), key=lambda r: r.due)
            for r in due:
                del self._items[r.id]
            if due:
                self._save()
        for r in due:
            self.on_due(r)
        return due

    def seconds_to_next(self, now: datetime | None = None) -> float:
        """How long the thread may sleep: until the next one, at most a minute."""
        now = now or self.now()
        upcoming = self.pending()
        if not upcoming:
            return 60.0
        return max(0.0, min(60.0, (upcoming[0].due - now).total_seconds()))

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="reminders", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(self.seconds_to_next())
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.check()
            except Exception:  # noqa: BLE001 - a bad save must not end the reminders for the session
                pass


__all__ = ["BadTime", "Reminder", "Reminders", "resolve_due", "when_words"]
