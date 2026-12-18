"""'Hey Jarvis' wake word (openWakeWord) and the push-to-talk hotkey."""
from __future__ import annotations

import logging
import time
from typing import Callable

import numpy as np

import config

log = logging.getLogger("jarvis.wake")

OWW_CHUNK = 1280  # 80 ms at 16 kHz


class WakeWordDetector:
    def __init__(self, threshold: float = config.WAKE_WORD_THRESHOLD):
        import openwakeword
        from openwakeword.model import Model

        self.threshold = threshold
        try:
            self.model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        except Exception:
            # First run: fetch the pretrained models, then retry.
            log.info("Downloading openWakeWord models...")
            openwakeword.utils.download_models(model_names=["hey_jarvis"])
            self.model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        self._buf = np.zeros(0, dtype=np.int16)
        self._cooldown_until = 0.0
        self._near_miss_until = 0.0

    def process(self, frame: np.ndarray) -> bool:
        """Feed int16 audio; returns True when the wake word is heard."""
        self._buf = np.concatenate([self._buf, frame])
        fired = False
        while len(self._buf) >= OWW_CHUNK:
            chunk, self._buf = self._buf[:OWW_CHUNK], self._buf[OWW_CHUNK:]
            scores = self.model.predict(chunk)
            score = max(scores.values()) if scores else 0.0
            if score >= self.threshold and time.time() >= self._cooldown_until:
                log.info("Wake word detected (score %.2f)", score)
                fired = True
            elif score >= self.threshold * 0.4 and time.time() >= self._near_miss_until:
                # Helps tune WAKE_WORD_THRESHOLD: shows how close "Hey Jarvis" got.
                log.info("Wake word near miss (score %.2f, threshold %.2f)", score, self.threshold)
                self._near_miss_until = time.time() + 1.0
        if fired:
            self.reset()
            self._cooldown_until = time.time() + 1.5
        return fired

    def reset(self) -> None:
        self._buf = np.zeros(0, dtype=np.int16)
        try:
            self.model.reset()
        except Exception:
            pass


class Hotkey:
    """Global push-to-talk hotkey. Uses `keyboard` on Windows, `pynput` elsewhere."""

    def __init__(self, combo: str, callback: Callable[[], None]):
        self.combo = combo
        self.callback = callback
        self._listener = None

    def start(self) -> bool:
        if config.IS_WINDOWS:
            try:
                import keyboard
                keyboard.add_hotkey(self.combo, self.callback, suppress=False)
                self._listener = "keyboard"
                return True
            except Exception as e:
                log.warning("keyboard hotkey failed (%s); trying pynput", e)
        try:
            from pynput import keyboard as pk
            parts = []
            for p in self.combo.lower().split("+"):
                p = p.strip()
                if p in ("ctrl", "alt", "shift", "cmd", "win", "super", "control", "option"):
                    p = {"win": "cmd", "super": "cmd", "control": "ctrl", "option": "alt"}.get(p, p)
                    parts.append(f"<{p}>")
                elif len(p) == 1:
                    parts.append(p)
                else:
                    parts.append(f"<{p}>")
            self._listener = pk.GlobalHotKeys({"+".join(parts): self.callback})
            self._listener.start()
            return True
        except Exception as e:
            log.warning("Hotkey %s unavailable: %s", self.combo, e)
            return False

    def stop(self) -> None:
        try:
            if self._listener == "keyboard":
                import keyboard
                keyboard.unhook_all_hotkeys()
            elif self._listener is not None:
                self._listener.stop()
        except Exception:
            pass
