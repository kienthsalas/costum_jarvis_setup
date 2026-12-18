"""Visible cursor markers: shows 5+ moving dots around the real mouse while Jarvis acts.

Runs a click-through, transparent, always-on-top tkinter window in a separate
process so it never conflicts with the main-thread overlay. Events are sent
over stdin: "move", "click", "type", "stop".

Usage:
    from ui import pointer_markers
    pointer_markers.notify("click")   # or "move", "type"
"""
from __future__ import annotations

import subprocess
import sys
import threading

try:
    import config
except ImportError:  # child runs isolated (-I), config isn't needed there
    config = None

MARKER_COUNT = 6
_proc: subprocess.Popen | None = None
_lock = threading.Lock()


def notify(event: str = "move") -> None:
    """Fire-and-forget; never raises, so it can't break a tool call."""
    global _proc
    try:
        if not getattr(config, "POINTER_MARKERS", True) or not config.IS_WINDOWS:
            return
        with _lock:
            if _proc is None or _proc.poll() is not None:
                _proc = subprocess.Popen(
                    [sys.executable, "-I", __file__, "--child"],
                    stdin=subprocess.PIPE, text=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            _proc.stdin.write(event + "\n")
            _proc.stdin.flush()
    except Exception:
        _proc = None


def _child() -> None:
    import ctypes
    import math
    import tkinter as tk

    key = "#010203"
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.attributes("-transparentcolor", key)
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{sw}x{sh}+0+0")
    cv = tk.Canvas(root, width=sw, height=sh, bg=key, highlightthickness=0)
    cv.pack()
    root.update_idletasks()
    try:  # click-through: WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
        ctypes.windll.user32.SetWindowLongW(hwnd, -20, style | 0x20 | 0x80000 | 0x80)
    except Exception:
        pass

    class Pt(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    state = {"until": 0.0, "click": 0.0, "type": 0.0}
    import time

    def mouse():
        p = Pt()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def tick():
        now = time.time()
        cv.delete("all")
        if now < state["until"]:
            mx, my = mouse()
            for i in range(MARKER_COUNT):
                a = now * 3 + i * 2 * math.pi / MARKER_COUNT
                r = 28 + 6 * math.sin(now * 5 + i)
                x, y = mx + r * math.cos(a), my + r * math.sin(a)
                cv.create_polygon(x, y, x + 12, y + 16, x + 5, y + 14, fill="#00e5ff", outline="white")
            if now < state["click"]:
                k = (state["click"] - now) / 0.4
                rad = 50 * (1 - k) + 10
                cv.create_oval(mx - rad, my - rad, mx + rad, my + rad, outline="#ffd24a", width=3)
            if now < state["type"]:
                cv.create_text(mx + 40, my + 40, text="typing...", fill="#00ff9c", font=("Segoe UI", 12, "bold"))
        root.after(30, tick)

    def read():
        for line in sys.stdin:
            ev = line.strip()
            if ev == "stop":
                root.after(0, root.destroy)
                return
            now = time.time()
            state["until"] = now + 2.5
            if ev == "click":
                state["click"] = now + 0.4
            elif ev == "type":
                state["type"] = now + 1.5
        root.after(0, root.destroy)

    threading.Thread(target=read, daemon=True).start()
    tick()
    root.mainloop()


if __name__ == "__main__" and "--child" in sys.argv:
    _child()
