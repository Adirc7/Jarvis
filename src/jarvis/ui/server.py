"""The window's server: a small web server on 127.0.0.1, pushing live events to the page.

    view = LiveView(snapshot=app_snapshot, on_text=typed)   # snapshot() -> dict: mode, language, timers...
    view.start()                                # http://127.0.0.1:8765
    view.publish("you", text="open notepad")    # the page shows it at once (Server-Sent Events)

Only this computer can reach it (127.0.0.1), and it checks the Host header so
a web page elsewhere can't read it through a DNS trick. The page shows what
you said and what Jarvis answered, so it stays on the laptop. The latest map
(news or weather) is served at /map.

Two things can be sent to it: a line typed in the window (POST /say), which
Jarvis handles like a line typed in his console, and which panel the page
shows (POST /ui: the map, the board, a lesson, or none; or a lesson button:
next, prev, again, play, pause, restart, goto a step; or a sketch that failed to run, so the
model can fix it). A web page elsewhere can't
send one: the request must come from the window's own address (Origin), carry
the window's secret (a random token in the page, which other sites can't
read), and be JSON (so a plain form can't fake it).

The saved chats (GET /history, the sidebar) are the whole conversation
archive, not just the last few turns like /state, so reading them needs the
same token.
"""

from __future__ import annotations

import hmac
import json
import os
import queue
import re
import secrets
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

PAGE = Path(__file__).with_name("index.html")
ICON = Path(__file__).with_name("jarvis.ico")
LESSON_JS = Path(__file__).with_name("lesson.js")
EXPLORE_JS = Path(__file__).with_name("explore.js")
PROBLEM_JS = Path(__file__).with_name("problem.js")
ORB_JS = Path(__file__).with_name("orb.js")
LESSON_ACTIONS = ("next", "prev", "again", "play", "pause", "restart", "goto")
EXPLORE_ACTIONS = ("pick", "model", "next", "close")
PROBLEM_ACTIONS = ("part", "hint", "step", "back", "solution", "check", "practice", "summary", "close", "pick")
# a photo or a PDF of a problem (POST /upload): what the page may send, and how big
UPLOAD_TYPES = ("image/png", "image/jpeg", "image/webp", "application/pdf")
UPLOAD_MAX = 12 * 1024 * 1024
# a chat in the history sidebar (memory/archive.py): a Jarvis run's id, or a day for old imported rows
CHAT_KEY = re.compile(r"[0-9A-Za-z_-]{1,64}|day:\d{4}-\d{2}-\d{2}")


def open_page(url: str, browser: str = "edge") -> None:
    """Open one of Jarvis's own pages: the window (http://127.0.0.1:port/...) or a file Jarvis wrote (file://).

    Not the web tools' opener, which only takes YouTube and Bing (tools/web.py):
    anything else here is refused too, so a model can't open a site through it.
    """
    parts = urlsplit(url)
    local = parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")
    if not (local or parts.scheme == "file"):
        raise ValueError(f"not one of Jarvis's own pages: {url[:80]}")
    if local and browser == "edge" and sys.platform == "win32":
        os.startfile(f"microsoft-edge:{url}")       # a fixed scheme and this computer's own address
        return
    import webbrowser
    webbrowser.open(url)


def running_jarvis(port: int = 8765, timeout_s: float = 1.0) -> bool:
    """True if a Jarvis is already running on this computer (its window server answers)."""
    import http.client
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout_s)
        conn.request("GET", "/state", headers={"Host": f"127.0.0.1:{port}"})
        reply = conn.getresponse()
        ok = reply.status == 200 and "state" in json.loads(reply.read(200_000) or b"{}")
        conn.close()
        return ok
    except (OSError, ValueError):
        return False


def _ui_event(body: Any) -> dict:
    """What the page reported: the panel it shows, a lesson button, or a sketch that failed."""
    if not isinstance(body, dict):
        raise TypeError("not an object")
    if "panel" in body:
        return {"panel": str(body["panel"])[:10]}
    if "lesson" in body:
        action = str(body["lesson"])
        if action not in LESSON_ACTIONS:
            raise ValueError("unknown lesson button")
        if action == "goto":
            return {"lesson": action, "step": int(body.get("step", 0))}
        return {"lesson": action}
    if "explore" in body:
        action = str(body["explore"])
        if action not in EXPLORE_ACTIONS:
            raise ValueError("unknown explorer action")
        return {"explore": action, "part": str(body.get("part", ""))[:40], "model": str(body.get("model", ""))[:40]}
    if "problem" in body:
        action = str(body["problem"])
        if action not in PROBLEM_ACTIONS:
            raise ValueError("unknown problem action")
        return {"problem": action, "part": str(body.get("part", ""))[:6], "answer": str(body.get("answer", ""))[:200],
                "index": int(body.get("index", -1))}
    if "sketch_error" in body:
        return {"sketch_error": str(body["sketch_error"])[:300], "step": int(body.get("step", 0))}
    raise KeyError("panel")


class LiveView:
    def __init__(self, snapshot: Callable[[], dict[str, Any]] = dict, port: int = 8765,
                 map_file: Callable[[], Path | None] = lambda: None, poll_s: float = 0.25,
                 on_text: Callable[[str], None] | None = None, on_ui: Callable[[dict], None] | None = None,
                 board: Callable[[], dict | None] = lambda: None,
                 lesson: Callable[[], dict | None] = lambda: None,
                 figure: Callable[[str, str], Path | None] = lambda run, name: None,
                 problem: Callable[[], dict | None] = lambda: None,
                 on_upload: Callable[[str, bytes], None] | None = None,
                 chats: Callable[[str, str], dict] = lambda query, session: {"enabled": False}):
        self.snapshot, self.port, self.map_file, self.poll_s = snapshot, port, map_file, poll_s
        self.on_text, self.on_ui, self.board, self.lesson = on_text, on_ui, board, lesson
        self.figure = figure                             # a MATLAB figure: (run folder, file) -> its PNG
        self.problem, self.on_upload = problem, on_upload  # the worked problem; a photo or PDF of one
        self.chats = chats                               # the history sidebar: (search, chat key) -> JSON
        self.token = secrets.token_urlsafe(24)           # in the page; proves a POST came from it
        self.history: deque[dict] = deque(maxlen=60)     # a page opened later still sees recent turns
        self._clients: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._stop = threading.Event()

    # ---- events --------------------------------------------------------------------------
    def publish(self, kind: str, **data: Any) -> None:
        event = {"kind": kind, "t": time.time(), **data}
        with self._lock:
            if kind in ("you", "jarvis", "action"):
                self.history.append(event)
            for q in self._clients:
                q.put(event)

    def _watch(self) -> None:
        """Send the snapshot whenever it changes (the orb follows the mode this way)."""
        last = None
        while not self._stop.wait(self.poll_s):
            try:
                snap = self.snapshot()
            except Exception:  # noqa: BLE001, S112 - a snapshot error must not stop the window
                continue
            text = json.dumps(snap, sort_keys=True, default=str)
            if text != last:
                last = text
                self.publish("state", state=json.loads(text))

    # ---- server -----------------------------------------------------------------------------
    @property
    def viewers(self) -> int:
        """How many pages are open on the window right now."""
        with self._lock:
            return len(self._clients)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def start(self) -> str:
        view = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:       # quiet: Jarvis has its own logs
                pass

            def _host_ok(self) -> bool:
                host = (self.headers.get("Host") or "").lower()
                return host in (f"127.0.0.1:{view.port}", f"localhost:{view.port}")

            def _origin_ok(self) -> bool:
                return (self.headers.get("Origin") or "") in (f"http://127.0.0.1:{view.port}",
                                                              f"http://localhost:{view.port}")

            def _token_ok(self) -> bool:
                """The page's secret: other sites can't read it, so they can't send it."""
                token = (self.headers.get("X-Jarvis-Token") or "").encode("latin-1", "replace")
                return hmac.compare_digest(token, view.token.encode())

            def _send(self, code: int, body: bytes, kind: str, policy: str = "") -> None:
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                # frame-src: a frame in the window (the map, a lesson's sketch) can't be sent to another site
                self.send_header("Content-Security-Policy",
                                 "frame-ancestors 'self'; frame-src 'self'" + (f"; {policy}" if policy else ""))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if not self._host_ok():
                    self._send(403, b"forbidden", "text/plain")
                    return
                path = self.path.split("?", 1)[0]
                if path == "/":
                    page = PAGE.read_text(encoding="utf-8").replace("__JARVIS_TOKEN__", view.token)
                    self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
                elif path == "/favicon.ico" and ICON.exists():
                    self._send(200, ICON.read_bytes(), "image/x-icon")
                elif path == "/state":
                    body = {"state": view.snapshot(), "history": list(view.history)}
                    self._send(200, json.dumps(body, default=str).encode(), "application/json")
                elif path == "/map":
                    found = view.map_file()
                    if found and found.exists():
                        self._send(200, found.read_bytes(), "text/html; charset=utf-8")
                    else:
                        self._send(404, b"No map yet: ask Jarvis for the news map or the weather map.",
                                   "text/plain")
                elif path == "/board":
                    self._send(200, json.dumps(view.board() or {}, default=str).encode(), "application/json")
                elif path == "/lesson":
                    self._send(200, json.dumps(view.lesson() or {}, default=str).encode(), "application/json")
                elif path.startswith("/figure/") and path.count("/") == 3:
                    _, _, run, name = path.split("/")
                    found = view.figure(run, name)           # tools/matlab.py checks both names
                    if found is not None and found.is_file() and found.suffix == ".svg":
                        # an SVG is drawn, never run: no scripts or outside loads, even opened on its own
                        self._send(200, found.read_bytes(), "image/svg+xml",
                                   "default-src 'none'; style-src 'unsafe-inline'; img-src data:")
                    elif found is not None and found.is_file():
                        self._send(200, found.read_bytes(), "image/png")
                    else:
                        self._send(404, b"no such figure", "text/plain")
                elif path == "/lesson.js":
                    self._send(200, LESSON_JS.read_bytes(), "text/javascript; charset=utf-8")
                elif path == "/problem.js":
                    self._send(200, PROBLEM_JS.read_bytes(), "text/javascript; charset=utf-8")
                elif path == "/problem":
                    self._send(200, json.dumps(view.problem() or {}, default=str).encode(), "application/json")
                elif path == "/orb.js":
                    self._send(200, ORB_JS.read_bytes(), "text/javascript; charset=utf-8")
                elif path == "/explore.js":
                    self._send(200, EXPLORE_JS.read_bytes(), "text/javascript; charset=utf-8")
                elif path == "/events":
                    self._events()
                elif path == "/history":
                    self._history()
                else:
                    self._send(404, b"not found", "text/plain")

            def _history(self) -> None:
                """Saved chats for the sidebar: the whole archive, so only the page (its token) may read it."""
                if not self._token_ok():
                    self._send(403, b"forbidden", "text/plain")
                    return
                try:
                    params = parse_qs(urlsplit(self.path).query, max_num_fields=4)
                except ValueError:
                    params = {"session": ["?"]}
                session = (params.get("session") or [""])[0]
                query = (params.get("q") or [""])[0][:200]
                if session and not CHAT_KEY.fullmatch(session):
                    self._send(400, b"no such chat", "text/plain")
                    return
                try:
                    body = view.chats(query, session)
                except Exception:  # noqa: BLE001 - a broken archive must not break the window
                    body = {"enabled": True, "error": "The saved chats couldn't be read."}
                self._send(200, json.dumps(body, default=str).encode(), "application/json")

            def _events(self) -> None:
                q: queue.Queue = queue.Queue()
                with view._lock:
                    view._clients.append(q)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(b": hello\n\n")
                    self.wfile.flush()
                    while not view._stop.is_set():
                        try:
                            event = q.get(timeout=10)
                            self.wfile.write(f"data: {json.dumps(event, default=str)}\n\n".encode())
                        except queue.Empty:
                            self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    with view._lock:
                        if q in view._clients:
                            view._clients.remove(q)

            def do_POST(self) -> None:
                path = self.path.split("?", 1)[0]
                # Read the body before any answer, even a refusal: on Windows, closing a connection with
                # unread data resets it, and the page (or test) gets "connection aborted" instead of the
                # 403 (1 Nov, test_window on the laptop, now and then).
                try:
                    size = max(0, int(self.headers.get("Content-Length") or 0))
                except ValueError:
                    size = 0
                limit = UPLOAD_MAX + 1 if path == "/upload" else 65536
                raw = self.rfile.read(min(size, limit)) if size else b""
                if path == "/upload":
                    self._upload(raw, size)
                    return
                handler = {"/say": view.on_text, "/ui": view.on_ui}.get(path)
                if handler is None:
                    self._send(405, b"read only", "text/plain")
                    return
                kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if not (self._host_ok() and self._origin_ok() and self._token_ok() and kind == "application/json"):
                    self._send(403, b"forbidden", "text/plain")
                    return
                try:
                    body = json.loads(raw if 0 < size <= 8000 else b"")
                    if path == "/ui":
                        event = _ui_event(body)
                    else:
                        text = str(body["text"]).strip()[:2000]
                except (ValueError, KeyError, TypeError):
                    self._send(400, b"send JSON", "text/plain")
                    return
                if path == "/ui":
                    handler(event)
                elif text:
                    handler(text)
                self._send(202, b"ok", "text/plain")

            def _upload(self, raw: bytes, size: int) -> None:
                """A photo or PDF of a problem: only from the page (its address and token), only those
                types, at most 12 MB."""
                kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if not (self._host_ok() and self._origin_ok() and self._token_ok()):
                    self._send(403, b"forbidden", "text/plain")
                    return
                if view.on_upload is None or kind not in UPLOAD_TYPES:
                    self._send(415, b"a PNG, JPEG or WebP photo, or a PDF", "text/plain")
                    return
                if not 0 < size <= UPLOAD_MAX or len(raw) != size:
                    self._send(413, b"at most 12 MB", "text/plain")
                    return
                view.on_upload(kind, raw)
                self._send(202, b"ok", "text/plain")

            def do_PUT(self) -> None:
                self._send(405, b"read only", "text/plain")

            do_DELETE = do_PATCH = do_PUT

        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]          # the real port, when 0 was asked for
        threading.Thread(target=self._server.serve_forever, name="window", daemon=True).start()
        threading.Thread(target=self._watch, name="window-watch", daemon=True).start()
        return self.url

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
