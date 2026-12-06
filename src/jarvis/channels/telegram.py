"""Talk to Jarvis from the phone through a Telegram bot, text only (ROADMAP Phase 1.6 step 5).

Long polling with the standard library (urllib): one daemon thread asks Telegram for new
messages (getUpdates, waiting up to 25 s), hands each one from an allowed chat to the app,
and backs off when the network is down (1 s, 2 s, 4 s ... at most a minute). Replies longer
than Telegram's 4,096 characters are split at a paragraph, line or space.

Safety, in this file: only chats listed in [telegram] allowed_chat_ids are answered. Any
other chat gets no reply at all (a stranger can't even tell the bot is alive); its id is
reported once, so Adhi can copy his own. Messages sent while Jarvis was off are not acted
on hours later: they get one note asking to send them again. The token is only ever in
the URL, never in a log line (tools/injection.py redacts its shape too).
In app.py: a Telegram turn is "remote", so the gate refuses anything above "just do it"
without opening the laptop's confirm box (tools/gate.py), and the laptop doesn't speak.

Adapted from OpenJarvis (Apache-2.0): src/openjarvis/channels/telegram.py (the allow-list of
chat ids and splitting at 4,096 characters; Jarvis uses urllib and long polling of its own
instead of python-telegram-bot and httpx).
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from typing import Any

from ..tools.injection import redact

API = "https://api.telegram.org/bot{token}/{method}"
MAX_LEN = 4096
POLL_S = 25                     # how long Telegram holds getUpdates open when there's nothing new
STALE_S = 120                   # a message older than this when it arrives was sent while Jarvis was off

Opener = Callable[..., Any]     # urllib.request.urlopen, or a stand-in in the tests


class TelegramError(Exception):
    """Telegram answered ok: false (a wrong token, a chat that blocked the bot, ...)."""


def split_message(text: str, limit: int = MAX_LEN) -> list[str]:
    """Pieces of at most `limit` characters, cut at a blank line, a line end or a space if there is one."""
    text = text.strip()
    pieces: list[str] = []
    while len(text) > limit:
        window = text[:limit]
        cut = window.rfind("\n\n")
        if cut < limit // 2:
            cut = window.rfind("\n")
        if cut < limit // 2:
            cut = window.rfind(" ")
        if cut < limit // 2:
            cut = limit
        pieces.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        pieces.append(text)
    return pieces


class Telegram:
    """The bot: polling on its own thread, and send()."""

    def __init__(self, token: str, allowed_chat_ids: Iterable[int | str], *,
                 on_message: Callable[[int, str], None],
                 on_stranger: Callable[[int, str], None] = lambda chat_id, name: None,
                 on_problem: Callable[[str], None] = lambda text: None,
                 opener: Opener = urllib.request.urlopen,
                 now: Callable[[], float] = time.time,
                 poll_s: int = POLL_S):
        self._token = token
        self.allowed = {int(c) for c in allowed_chat_ids}
        self.on_message, self.on_stranger, self.on_problem = on_message, on_stranger, on_problem
        self.opener, self.now, self.poll_s = opener, now, poll_s
        self.offset = 0
        self.started_at = now()
        self.strangers: set[int] = set()        # reported once each
        self.backoff = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- the Bot API ---------------------------------------------------------------------
    def _api(self, method: str, params: dict[str, Any], timeout: float = 15) -> Any:
        request = urllib.request.Request(
            API.format(token=self._token, method=method), data=json.dumps(params).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with self.opener(request, timeout=timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:          # Telegram says why in the body
            try:
                body = json.loads(exc.read().decode("utf-8"))
            except (OSError, ValueError):
                raise TelegramError(f"HTTP {exc.code}") from None
        if not body.get("ok"):
            raise TelegramError(redact(str(body.get("description", "not ok")))[:200])
        return body.get("result")

    def send(self, chat_id: int, text: str) -> bool:
        """Send a reply (in pieces if it's long); False if it couldn't be sent."""
        pieces = split_message(text)
        try:
            for piece in pieces:
                self._api("sendMessage", {"chat_id": chat_id, "text": piece, "disable_web_page_preview": True})
        except (TelegramError, OSError, ValueError) as exc:
            self.on_problem(f"couldn't send a reply ({redact(str(exc))[:120]})")
            return False
        return bool(pieces)

    # ---- receiving -------------------------------------------------------------------------
    def poll_once(self) -> int:
        """Ask for new messages once and hand them on; the number of updates seen."""
        updates = self._api("getUpdates", {"offset": self.offset, "timeout": self.poll_s,
                                           "allowed_updates": ["message"]}, timeout=self.poll_s + 10)
        late: dict[int, int] = {}
        for update in updates or []:
            self.offset = max(self.offset, int(update.get("update_id", 0)) + 1)   # never seen again
            message = update.get("message") or {}
            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            if not isinstance(chat_id, int):
                continue
            if chat_id not in self.allowed:
                if chat_id not in self.strangers:
                    self.strangers.add(chat_id)
                    name = str(chat.get("username") or chat.get("first_name") or chat.get("title") or "")[:40]
                    self.on_stranger(chat_id, name)
                continue                                   # no reply at all
            text = message.get("text")
            if not isinstance(text, str) or not text.strip():
                self.send(chat_id, "I only read text messages for now.")
                continue
            if float(message.get("date", 0)) < self.started_at - STALE_S:
                late[chat_id] = late.get(chat_id, 0) + 1
                continue
            self.on_message(chat_id, text.strip()[:4000])
        for chat_id, n in late.items():
            what, it = ("that message", "it") if n == 1 else (f"{n} messages", "them")
            self.send(chat_id, f"I was off when you sent {what}, so I didn't act on {it}. "
                               f"Send {it} again if you still need {it}.")
        return len(updates or [])

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
                self.backoff = 0.0
            except (TelegramError, OSError, ValueError) as exc:
                if not self.backoff:                       # said once per outage, not every retry
                    self.on_problem(f"{redact(str(exc))[:120]}; trying again, for as long as it takes")
                self.backoff = min(60.0, self.backoff * 2 or 1.0)
                self._stop.wait(self.backoff)

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="telegram", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Ends the thread after the poll in progress (it's a daemon: quitting never waits long for it)."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
            self._thread = None


__all__ = ["MAX_LEN", "Telegram", "TelegramError", "split_message"]
