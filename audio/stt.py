"""Microphone capture, voice-activity recording and faster-whisper speech-to-text."""
from __future__ import annotations

import collections
import logging
import queue
import threading
import time

import numpy as np

import config

log = logging.getLogger("jarvis.stt")

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 480
ALLOWED_LANGS = ("en", "tl")  # English and Filipino/Tagalog


class Microphone:
    """Continuous 16 kHz mono int16 capture into a queue of 30 ms frames."""

    def __init__(self, device: int | str | None = None):
        import sounddevice as sd

        self._q: queue.Queue[np.ndarray] = queue.Queue(maxsize=2000)
        self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                      blocksize=FRAME_SAMPLES, device=device, callback=self._callback)

    def _callback(self, indata, frames, time_info, status):
        if status:
            log.debug("mic status: %s", status)
        try:
            self._q.put_nowait(indata[:, 0].copy())
        except queue.Full:
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass

    def start(self) -> None:
        self._stream.start()

    def stop(self) -> None:
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass

    def read(self, timeout: float = 0.5) -> np.ndarray | None:
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None

    def flush(self) -> None:
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass


class _Vad:
    """webrtcvad if available, otherwise an adaptive energy threshold."""

    def __init__(self, aggressiveness: int = 2):
        self.noise = 300.0
        try:
            import webrtcvad
            self._vad = webrtcvad.Vad(aggressiveness)
        except Exception:
            log.warning("webrtcvad not available; using energy-based VAD")
            self._vad = None

    def is_speech(self, frame: np.ndarray) -> bool:
        rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) if len(frame) else 0.0
        if self._vad is not None:
            try:
                return self._vad.is_speech(frame.tobytes(), SAMPLE_RATE) and rms > 120
            except Exception:
                pass
        speech = rms > max(500.0, self.noise * 3)
        if not speech:
            self.noise = 0.95 * self.noise + 0.05 * rms
        return speech


def record_until_silence(mic: Microphone, silence_s: float = config.SILENCE_SECONDS,
                         max_s: float = config.MAX_RECORD_SECONDS, start_timeout: float = 6.0,
                         cancel: threading.Event | None = None) -> np.ndarray | None:
    """Record one utterance. Returns float32 audio at 16 kHz, or None if nothing was said."""
    vad = _Vad()
    preroll: collections.deque[np.ndarray] = collections.deque(maxlen=10)  # 300 ms
    frames: list[np.ndarray] = []
    started = False
    silent = 0
    voiced = 0
    need_silence = int(silence_s * 1000 / FRAME_MS)
    t0 = time.time()
    while True:
        if cancel is not None and cancel.is_set():
            return None
        frame = mic.read(timeout=0.5)
        now = time.time()
        if frame is None:
            if not started and now - t0 > start_timeout:
                return None
            continue
        speech = vad.is_speech(frame)
        if not started:
            preroll.append(frame)
            if speech:
                voiced += 1
                if voiced >= 3:  # ~90 ms of speech to start
                    started = True
                    frames.extend(preroll)
            else:
                voiced = 0
            if not started and now - t0 > start_timeout:
                return None
            continue
        frames.append(frame)
        silent = 0 if speech else silent + 1
        if silent >= need_silence or now - t0 > max_s:
            break
    audio = np.concatenate(frames).astype(np.float32) / 32768.0
    return audio


class Transcriber:
    def __init__(self, model_size: str = config.WHISPER_MODEL, device: str = config.WHISPER_DEVICE,
                 language: str = config.WHISPER_LANGUAGE):
        self.language = None if language in ("", "auto") else language
        self.model_size = model_size
        self.device = device
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is not None:
            return self._model
        from faster_whisper import WhisperModel

        device = self.device
        if device == "auto":
            try:
                import ctranslate2
                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:
                device = "cpu"
        compute = "float16" if device == "cuda" else "int8"
        log.info("Loading Whisper '%s' on %s (%s)...", self.model_size, device, compute)
        try:
            self._model = WhisperModel(self.model_size, device=device, compute_type=compute)
        except Exception as e:
            if device == "cuda":
                log.warning("CUDA load failed (%s); falling back to CPU", e)
                self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
            else:
                raise
        return self._model

    def preload(self) -> None:
        with self._lock:
            self._load()

    def transcribe(self, audio: np.ndarray) -> tuple[str, str]:
        """Return (text, language_code). Auto-detects English vs Filipino."""
        with self._lock:
            model = self._load()
            segments, info = model.transcribe(audio, language=self.language, beam_size=5, vad_filter=False,
                                              condition_on_previous_text=False)
            lang = info.language
            text = " ".join(s.text for s in segments).strip()
            if self.language is None and lang not in ALLOWED_LANGS:
                # Misdetected (Taglish is often tagged as Indonesian/Malay): choose between en and tl.
                probs = dict(getattr(info, "all_language_probs", None) or [])
                lang = max(ALLOWED_LANGS, key=lambda code: probs.get(code, 0.0))
                segments, _ = model.transcribe(audio, language=lang, beam_size=5, vad_filter=False,
                                               condition_on_previous_text=False)
                text = " ".join(s.text for s in segments).strip()
        return _clean(text), lang


_HALLUCINATIONS = {"thank you.", "thanks for watching!", "you", "thank you for watching.", ".", "bye."}


def _clean(text: str) -> str:
    t = text.strip()
    if t.lower() in _HALLUCINATIONS:
        return ""
    return t
