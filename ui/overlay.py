"""Floating always-on-top status orb (tkinter) and system tray icon (pystray).

States: idle = dim blue, listening = pulsing cyan, thinking = spinning arc,
speaking = glowing gold-cyan. Drag the orb to move it; right-click for a menu.
"""
from __future__ import annotations

import logging
import math
import os
import subprocess
import threading
import time
from typing import Callable

import config
from ui import state

log = logging.getLogger("jarvis.ui")

SIZE = 72
TRANSPARENT = "#010203"


def open_path(path: str) -> None:
    try:
        if config.IS_WINDOWS:
            os.startfile(path)  # type: ignore[attr-defined]
        elif config.IS_MAC:
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        log.warning("Could not open %s: %s", path, e)


def open_settings() -> None:
    env = config.BASE_DIR / ".env"
    if not env.exists():
        example = config.BASE_DIR / ".env.example"
        env.write_text(example.read_text(encoding="utf-8") if example.exists() else "", encoding="utf-8")
    open_path(str(env))


def open_logs() -> None:
    open_path(str(config.LOG_DIR))


def _mix(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> str:
    r, g, b = (int(a + (b_ - a) * t) for a, b_ in zip(c1, c2))
    return f"#{r:02x}{g:02x}{b:02x}"


class Overlay:
    """Must be created and run on the main thread."""

    def __init__(self, on_quit: Callable[[], None]):
        import tkinter as tk

        self.on_quit = on_quit
        self.root = tk.Tk()
        self.root.title("Jarvis")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        bg = TRANSPARENT
        if config.IS_WINDOWS:
            self.root.attributes("-transparentcolor", TRANSPARENT)
        elif config.IS_MAC:
            try:
                self.root.attributes("-transparent", True)
                bg = "systemTransparent"
            except Exception:
                bg = "#111111"
        else:
            bg = "#111111"
            try:
                self.root.attributes("-alpha", 0.9)
            except Exception:
                pass
        self.root.configure(bg=bg)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{SIZE}x{SIZE}+{sw - SIZE - 24}+{sh - SIZE - 72}")
        self.canvas = tk.Canvas(self.root, width=SIZE, height=SIZE, bg=bg, highlightthickness=0)
        self.canvas.pack()

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Pause / resume listening", command=lambda: state.toggle_paused())
        self.menu.add_command(label="Settings", command=open_settings)
        self.menu.add_command(label="Open logs", command=open_logs)
        self.menu.add_separator()
        self.menu.add_command(label="Quit", command=self._quit)

        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        self.canvas.bind("<Button-2>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        self._drag_off = (0, 0)
        self._t0 = time.time()
        self._tick()

    def _start_drag(self, e):
        self._drag_off = (e.x, e.y)

    def _drag(self, e):
        x = self.root.winfo_x() + e.x - self._drag_off[0]
        y = self.root.winfo_y() + e.y - self._drag_off[1]
        self.root.geometry(f"+{x}+{y}")

    def _quit(self):
        self.on_quit()

    def _tick(self):
        if state.shutdown_event.is_set():
            self.root.destroy()
            return
        c = self.canvas
        c.delete("all")
        t = time.time() - self._t0
        st = state.get_state()
        mid, r = SIZE / 2, SIZE / 2 - 8
        if state.is_paused():
            c.create_oval(mid - r, mid - r, mid + r, mid + r, fill="#2a2a2a", outline="#555555", width=2)
            c.create_rectangle(mid - 9, mid - 10, mid - 3, mid + 10, fill="#888888", outline="")
            c.create_rectangle(mid + 3, mid - 10, mid + 9, mid + 10, fill="#888888", outline="")
        elif st == state.LISTENING:
            p = (math.sin(t * 6) + 1) / 2
            rr = r - 4 + 4 * p
            c.create_oval(mid - r - 2, mid - r - 2, mid + r + 2, mid + r + 2, outline=_mix((0, 80, 100), (0, 255, 255), p), width=3)
            c.create_oval(mid - rr, mid - rr, mid + rr, mid + rr, fill=_mix((0, 120, 140), (0, 230, 255), p), outline="")
        elif st == state.THINKING:
            c.create_oval(mid - r, mid - r, mid + r, mid + r, fill="#0b2545", outline="#13315c", width=2)
            start = (t * 360) % 360
            c.create_arc(mid - r + 4, mid - r + 4, mid + r - 4, mid + r - 4, start=-start, extent=100,
                         style="arc", outline="#4cc9f0", width=5)
            c.create_arc(mid - r + 4, mid - r + 4, mid + r - 4, mid + r - 4, start=-start + 180, extent=60,
                         style="arc", outline="#4361ee", width=5)
        elif st == state.SPEAKING:
            p = (math.sin(t * 10) + 1) / 2
            for i, alpha in enumerate((0.25, 0.5, 1.0)):
                rr = r - i * 6 + 2 * p
                c.create_oval(mid - rr, mid - rr, mid + rr, mid + rr,
                              fill=_mix((20, 40, 70), (120, 220, 255), alpha * (0.6 + 0.4 * p)), outline="")
        else:  # idle
            c.create_oval(mid - r, mid - r, mid + r, mid + r, fill="#0d1b2a", outline="#1b3a5c", width=2)
            c.create_oval(mid - 6, mid - 6, mid + 6, mid + 6, fill="#1f4e79", outline="")
        self.root.after(40, self._tick)

    def run(self) -> None:
        self.root.mainloop()


class Tray:
    def __init__(self, on_quit: Callable[[], None]):
        self.on_quit = on_quit
        self.icon = None

    @staticmethod
    def _image():
        from PIL import Image, ImageDraw
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((4, 4, 60, 60), fill=(13, 27, 42, 255), outline=(76, 201, 240, 255), width=4)
        d.ellipse((24, 24, 40, 40), fill=(76, 201, 240, 255))
        return img

    def start(self, detached: bool = True) -> bool:
        try:
            import pystray
        except Exception as e:
            log.warning("pystray unavailable: %s", e)
            return False

        def paused_checked(item):
            return state.is_paused()

        menu = pystray.Menu(
            pystray.MenuItem("Pause listening", lambda icon, item: state.toggle_paused(), checked=paused_checked),
            pystray.MenuItem("Settings", lambda icon, item: open_settings()),
            pystray.MenuItem("Open logs", lambda icon, item: open_logs()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda icon, item: self.on_quit()),
        )
        self.icon = pystray.Icon("jarvis", self._image(), "Jarvis", menu)
        try:
            if detached:
                self.icon.run_detached()
            else:
                threading.Thread(target=self.icon.run, daemon=True).start()
            return True
        except Exception as e:
            log.warning("Tray icon failed: %s", e)
            return False

    def stop(self) -> None:
        try:
            if self.icon:
                self.icon.stop()
        except Exception:
            pass
