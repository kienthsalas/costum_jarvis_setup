"""Tiny thread-safe status bus shared by the voice loop, overlay and tray."""
from __future__ import annotations

import threading
from typing import Callable

IDLE, LISTENING, THINKING, SPEAKING = "idle", "listening", "thinking", "speaking"

_lock = threading.Lock()
_state = IDLE
_paused = False
_listeners: list[Callable[[str], None]] = []
shutdown_event = threading.Event()


def set_state(new_state: str) -> None:
    global _state
    with _lock:
        if _state == new_state:
            return
        _state = new_state
        listeners = list(_listeners)
    for cb in listeners:
        try:
            cb(new_state)
        except Exception:
            pass


def get_state() -> str:
    return _state


def subscribe(cb: Callable[[str], None]) -> None:
    with _lock:
        _listeners.append(cb)


def is_paused() -> bool:
    return _paused


def set_paused(value: bool) -> None:
    global _paused
    _paused = value


def toggle_paused() -> bool:
    set_paused(not _paused)
    return _paused
