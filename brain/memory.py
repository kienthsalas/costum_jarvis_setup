"""Short-term rolling conversation memory.

Only plain text is kept between turns (the user's words, Jarvis's reply and a
compact note of the tools used). Thinking and tool blocks live only inside one
turn, so old exchanges can be trimmed from the front safely.
"""
from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass

import config

MAX_CHARS = 24_000  # rough cap on remembered text to control cost


@dataclass
class Exchange:
    user: str
    assistant: str


class ConversationMemory:
    def __init__(self, max_exchanges: int = config.MEMORY_EXCHANGES):
        self._items: deque[Exchange] = deque(maxlen=max_exchanges)
        self._lock = threading.Lock()

    def add(self, user: str, assistant: str) -> None:
        with self._lock:
            self._items.append(Exchange(user, assistant or "(no reply)"))
            while len(self._items) > 1 and sum(len(e.user) + len(e.assistant) for e in self._items) > MAX_CHARS:
                self._items.popleft()

    def messages(self) -> list[dict]:
        with self._lock:
            out: list[dict] = []
            for e in self._items:
                out.append({"role": "user", "content": e.user})
                out.append({"role": "assistant", "content": e.assistant})
            return out

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        return len(self._items)
