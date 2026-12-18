"""Text-to-speech: edge-tts (online, neural voice) with a pyttsx3 offline fallback.

Speech runs on its own thread so the wake word / hotkey can interrupt it.
"""
from __future__ import annotations

import asyncio
import logging
import os
import queue
import tempfile
import threading
import time

import config

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
from ui import state

log = logging.getLogger("jarvis.tts")


class Speaker:
    def __init__(self, voice: str = config.TTS_VOICE, enabled: bool = True):
        self.voice = voice
        self.enabled = enabled
        self._q: queue.Queue[tuple[str, threading.Event | None]] = queue.Queue()
        self._stop = threading.Event()
        self._speaking = threading.Event()
        self._mixer_ready = False
        self._offline_engine = None
        self._edge_failed_at = 0.0
        self._thread = threading.Thread(target=self._worker, name="tts", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ public
    @property
    def is_speaking(self) -> bool:
        return self._speaking.is_set() or not self._q.empty()

    def say(self, text: str) -> None:
        """Queue text to speak and return immediately."""
        if text:
            self._q.put((text, None))

    def say_and_wait(self, text: str, timeout: float = 120) -> None:
        if not text:
            return
        done = threading.Event()
        self._q.put((text, done))
        done.wait(timeout)

    def stop(self) -> None:
        """Interrupt current speech and drop anything queued."""
        try:
            while True:
                _, ev = self._q.get_nowait()
                if ev:
                    ev.set()
        except queue.Empty:
            pass
        if self._speaking.is_set():
            self._stop.set()

    def wait_until_done(self, timeout: float = 120) -> None:
        end = time.time() + timeout
        while self.is_speaking and time.time() < end:
            time.sleep(0.05)

    # ------------------------------------------------------------------ worker
    def _worker(self) -> None:
        while True:
            text, done = self._q.get()
            self._stop.clear()
            self._speaking.set()
            prev = state.get_state()
            state.set_state(state.SPEAKING)
            try:
                if self.enabled:
                    self._speak(text)
            except Exception:
                log.exception("TTS failed")
            finally:
                self._speaking.clear()
                if self._q.empty() and state.get_state() == state.SPEAKING:
                    state.set_state(state.IDLE if prev == state.SPEAKING else prev)
                if done:
                    done.set()

    def _speak(self, text: str) -> None:
        # Retry edge-tts at most once a minute after a failure (e.g. offline).
        if time.time() - self._edge_failed_at > 60:
            try:
                path = self._edge_synth(text)
            except Exception as e:
                log.warning("edge-tts unavailable (%s); using offline voice", e)
                self._edge_failed_at = time.time()
            else:
                try:
                    self._play_file(path)
                finally:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                return
        self._offline_say(text)

    def _edge_synth(self, text: str) -> str:
        import edge_tts

        fd, path = tempfile.mkstemp(suffix=".mp3", prefix="jarvis_")
        os.close(fd)

        async def run():
            await edge_tts.Communicate(text, self.voice).save(path)

        asyncio.run(asyncio.wait_for(run(), timeout=15))
        if os.path.getsize(path) == 0:
            raise RuntimeError("empty audio")
        return path

    def _play_file(self, path: str) -> None:
        import pygame

        if not self._mixer_ready:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            pygame.mixer.init()
            self._mixer_ready = True
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            if self._stop.is_set():
                pygame.mixer.music.stop()
                break
            time.sleep(0.03)
        pygame.mixer.music.unload()

    def _offline_say(self, text: str) -> None:
        import pyttsx3

        if self._offline_engine is None:
            engine = pyttsx3.init()
            # Prefer a British male voice if one is installed.
            for v in engine.getProperty("voices"):
                desc = f"{v.name} {v.id}".lower()
                if ("uk" in desc or "gb" in desc or "george" in desc or "daniel" in desc):
                    engine.setProperty("voice", v.id)
                    break
            engine.setProperty("rate", 175)

            def on_word(name, location, length):
                if self._stop.is_set():
                    engine.stop()

            engine.connect("started-word", on_word)
            self._offline_engine = engine
        self._offline_engine.say(text)
        self._offline_engine.runAndWait()


def play_chime(kind: str = "listen") -> None:
    """A short two-tone chime, generated on the fly."""
    try:
        import numpy as np
        import sounddevice as sd

        sr = 22050
        tones = {"listen": (880, 1320), "done": (1320, 880), "error": (440, 330)}[kind]
        parts = []
        for f in tones:
            t = np.linspace(0, 0.09, int(sr * 0.09), False)
            env = np.minimum(1, np.minimum(t / 0.01, (0.09 - t) / 0.03))
            parts.append(0.25 * np.sin(2 * np.pi * f * t) * env)
        sd.play(np.concatenate(parts).astype(np.float32), sr, blocking=True)
    except Exception as e:
        log.debug("chime failed: %s", e)
