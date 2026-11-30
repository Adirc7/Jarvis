"""The native confirmation box (ROADMAP Phase 2, piece 8).

A small always-on-top window (tkinter, built into Python) shows exactly what will happen, in words
written by the tool's code from the checked arguments, never by the model. Jarvis also says the
question. A risky action is approved only by clicking the native window's
``Yes, do it`` button. Other inputs are deliberately cancellation-only:

    native click        "Yes, do it" approves; Cancel refuses
    keyboard            Enter and Escape cancel; Cancel has the focus
    voice or typing     a clear no cancels; yes leaves the box waiting for a trusted click
    hand gesture        thumbs down cancels; thumbs up never approves

Not from the phone, virtual mouse, injected events, or words in a web page or
file. No answer within 60 seconds counts as cancelled.
"""

from __future__ import annotations

import gc
import threading
from collections.abc import Callable
from typing import Any

_one_at_a_time = threading.Lock()

YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed", "ow", "owu", "ou", "ov", "hari",
       "ha", "ඔව්", "ඔව", "හරි", "හා", "ஆம்", "சரி", "aam", "sari", "do it", "go ahead", "yes please"}
NO = {"no", "nope", "nah", "cancel", "stop", "dont", "don't", "wait", "epa", "එපා", "නෑ", "නැහැ", "naa", "na",
      "nehe", "wenda", "வேண்டாம்", "இல்லை", "illai", "nawaththanna", "නවත්තන්න"}


def yes_or_no(text: str) -> bool | None:
    """A short answer: True for yes ("ඔව් කරන්න", "yes do it"), False for no; None when it's something else.
    No wins over yes ("yes, no, wait": no), so a muddled answer never confirms."""
    import re
    words = re.sub(r"[^\w\s'\u0D80-\u0DFF\u0B80-\u0BFF]", " ", text.lower().replace("\u200d", "")).split()
    words = [w for w in words if w not in {"jarvis", "friday", "please", "sir", "karanna", "කරන්න", "it", "that"}]
    if not words or len(words) > 5:
        return None
    joined = " ".join(words)
    if any(w in NO for w in words) or "don t" in joined:
        return False
    if words[0] in YES or joined in YES or " ".join(words[:2]) in YES:
        return True
    return None


class Asker:
    """Callable like the gate's Confirm; only the native approval button returns True."""

    def __init__(self, show: Callable[[str, float, dict], bool] | None = None):
        self.show = show or _show
        self.on_ask: Callable[[str], None] | None = None     # the app says the question out loud
        self.on_done: Callable[[], None] | None = None
        self.last_how: str | None = None
        self._pending: dict | None = None
        self._state_lock = threading.RLock()

    def __call__(self, tool: Any, args: dict, words: str, timeout_s: float = 60.0) -> bool:
        return self.ask_for_action(tool, args, words, timeout_s=timeout_s)

    def ask_for_action(self, tool: Any, args: dict, words: str, *, turn_id: str | None = None,
                       action_id: str | None = None, timeout_s: float = 60.0) -> bool:
        """Ask with safe provenance metadata while preserving the old callable API."""
        with _one_at_a_time:
            state: dict[str, Any] = {
                "answer": None,
                "how": None,
                "words": words,
                "turn_id": turn_id,
                "action_id": action_id,
                "tool": str(getattr(tool, "name", "") or ""),
                "tier": str(getattr(getattr(tool, "tier", None), "value", "") or ""),
            }
            self.last_how = None
            with self._state_lock:
                self._pending = state
            if self.on_ask is not None:
                try:
                    self.on_ask(words)
                except Exception:  # noqa: BLE001 - the box still asks
                    pass
            try:
                clicked = self.show(words, timeout_s, state)
            finally:
                with self._state_lock:
                    self._pending = None
                gc.collect()        # Tk's objects freed on this thread (see _show)
                if self.on_done is not None:
                    try:
                        self.on_done()
                    except Exception:  # noqa: BLE001
                        pass
            if state["answer"] is not None:
                self.last_how = state["how"]
                return False                         # external inputs are cancellation-only
            if clicked:
                self.last_how = "click"
                return True
            return False

    @property
    def waiting(self) -> str | None:
        """What Jarvis is asking about, while the box is open."""
        with self._state_lock:
            pending = self._pending
            return None if pending is None or pending["answer"] is not None else pending["words"]

    @property
    def pending_context(self) -> dict[str, str] | None:
        """Opaque IDs and fixed labels for the pending action; never its arguments or wording."""
        with self._state_lock:
            pending = self._pending
            if pending is None or pending["answer"] is not None:
                return None
            return {key: str(pending[key]) for key in ("turn_id", "action_id", "tool", "tier")
                    if pending.get(key)}

    def answer(self, yes: bool, how: str) -> bool:
        """Cancel from an external channel; positive external answers never approve."""
        with self._state_lock:
            pending = self._pending
            if pending is None or pending["answer"] is not None:
                return False
            if yes:
                return False
            pending["how"], pending["answer"] = how, False
            return True


def _show(words: str, timeout_s: float, state: dict) -> bool:
    """True only if the user clicked "Yes, do it" before the time ran out; closes when `state` gets an answer.

    Runs on the gate's worker thread. Tk must also be torn down on the thread that made it ("Tcl_AsyncDelete:
    async handler deleted by the wrong thread" aborts the whole program otherwise), so the window's objects
    are freed there, before returning, not later by the garbage collector elsewhere.
    """
    import tkinter as tk

    answer = {"yes": False}
    root = tk.Tk()
    root.title("Jarvis asks")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    frame = tk.Frame(root, padx=18, pady=14)
    frame.pack()
    tk.Label(frame, text="Jarvis wants to:", font=("Segoe UI", 10)).pack(anchor="w")
    tk.Label(frame, text=words, font=("Segoe UI", 12, "bold"), wraplength=440,
             justify="left").pack(anchor="w", pady=(4, 10))
    tk.Label(frame, text="Click Yes to approve. Voice, typing and gestures can only cancel.", font=("Segoe UI", 9),
             fg="gray").pack(anchor="w")
    left = tk.Label(frame, text="", font=("Segoe UI", 9), fg="gray")
    left.pack(anchor="w")
    buttons = tk.Frame(frame, pady=8)
    buttons.pack(anchor="e")

    def yes() -> None:
        answer["yes"] = True
        root.destroy()

    tk.Button(buttons, text="Yes, do it", width=12, command=yes).pack(side="left", padx=4)
    cancel = tk.Button(buttons, text="Cancel", width=12, command=root.destroy, default="active")
    cancel.pack(side="left", padx=4)
    cancel.focus_set()
    root.bind("<Return>", lambda e: root.destroy())          # Enter cancels, it never confirms
    root.bind("<Escape>", lambda e: root.destroy())
    root.protocol("WM_DELETE_WINDOW", root.destroy)

    deadline = {"ticks": int(timeout_s * 10)}

    def tick() -> None:
        if state.get("answer") is not None or deadline["ticks"] <= 0:   # cancelled externally, or too late
            root.destroy()
            return
        if deadline["ticks"] % 10 == 0:
            left.config(text=f"Cancels by itself in {deadline['ticks'] // 10} s")
        deadline["ticks"] -= 1
        root.after(100, tick)

    tick()
    root.lift()
    root.mainloop()
    return answer["yes"]


confirm_box = Asker()      # one for Jarvis: the PC tools and MATLAB share it, and the app answers it

__all__ = ["Asker", "confirm_box", "yes_or_no"]
