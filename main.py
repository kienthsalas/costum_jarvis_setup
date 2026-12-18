"""JARVIS - voice-controlled AI assistant.

    python main.py            # voice mode ("Hey Jarvis" or Ctrl+Alt+J)
    python main.py --text     # type commands instead of speaking
"""
from __future__ import annotations

import argparse
import logging
import os
import queue
import re
import signal
import sys
import threading
import time
from datetime import datetime

import config
from ui import state

log = logging.getLogger("jarvis")

SLEEP_PHRASE = re.compile(
    r"^\W*(?:(?:hey\s+)?jarvis\W*)?(?:go to sleep|goodbye|good night|that'?s all|that will be all|"
    r"shut ?down jarvis|exit|quit)\W*(?:jarvis)?\W*$|\bjarvis\W+go to sleep\b",
    re.I,
)


def setup_logging(verbose: bool) -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.FileHandler(config.APP_LOG, encoding="utf-8")
    fh.setFormatter(fmt)
    fh.setLevel(logging.INFO)
    ch = logging.StreamHandler()
    ch.setFormatter(logging.Formatter("  [%(levelname)s] %(message)s"))
    ch.setLevel(logging.INFO if verbose else logging.WARNING)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(fh)
    root.addHandler(ch)
    for noisy in ("httpx", "httpx2", "httpcore", "httpcore2", "huggingface_hub", "anthropic", "faster_whisper", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def greeting() -> str:
    h = datetime.now().hour
    part = "morning" if 5 <= h < 12 else "afternoon" if 12 <= h < 18 else "evening"
    return f"Good {part}, {config.USER_NAME}. All systems online."


def is_sleep_command(text: str) -> bool:
    return bool(SLEEP_PHRASE.search(text.strip()))


# ============================================================================ text mode
class TextIO:
    """Console I/O. A single stdin reader thread feeds a queue (works with piped input too)."""

    def __init__(self, speaker):
        self.speaker = speaker
        self.lines: queue.Queue[str | None] = queue.Queue()
        threading.Thread(target=self._reader, daemon=True, name="stdin").start()

    def _reader(self):
        for line in sys.stdin:
            self.lines.put(line.rstrip("\r\n"))
        self.lines.put(None)

    def show(self, text: str) -> None:
        print(f"Jarvis: {text}", flush=True)

    def say(self, text: str) -> None:
        self.show(text)
        if self.speaker:
            self.speaker.say(text)

    # ConfirmIO protocol
    def say_and_wait(self, text: str) -> None:
        self.show(text)
        if self.speaker:
            self.speaker.say_and_wait(text)

    def listen_reply(self, timeout: float) -> str | None:
        print(f"  (type yes/no within {timeout:.0f}s)> ", end="", flush=True)
        try:
            reply = self.lines.get(timeout=timeout)
        except queue.Empty:
            print()
            return None
        if reply is None:
            self.lines.put(None)  # keep EOF visible to the main loop
            return None
        if not sys.stdin.isatty():
            print(reply)
        return reply


def run_text_mode(args) -> None:
    from audio.tts import Speaker
    from brain import make_brain
    from tools import registry

    speaker = None if args.quiet else Speaker()
    io = TextIO(speaker)
    registry.notify = io.say
    brain = make_brain(io=io)

    io.say(greeting())
    print("(Type a command. 'exit' or 'Jarvis, go to sleep' to quit.)", flush=True)
    while True:
        print("You: ", end="", flush=True)
        line = ""
        try:
            while True:  # poll so Ctrl+C works on Windows
                try:
                    line = io.lines.get(timeout=0.3)
                    break
                except queue.Empty:
                    continue
        except KeyboardInterrupt:
            break
        if line is None:
            print()
            break
        if not sys.stdin.isatty():
            print(line)
        text = line.strip()
        if not text:
            continue
        if is_sleep_command(text):
            break
        if speaker:
            speaker.stop()
        t0 = time.time()
        reply = brain.ask(text)
        log.info("reply in %.1fs", time.time() - t0)
        io.say(reply)

    # Let pending timers fire if stdin was piped and timers are still running (for testing).
    if args.wait_timers:
        from tools.system import _timers
        while _timers:
            time.sleep(0.5)
    io.say(f"Going offline. Goodbye, {config.USER_NAME}.")
    if speaker:
        speaker.wait_until_done(15)


# ============================================================================ voice mode
class ListenRequest:
    def __init__(self, timeout: float):
        self.timeout = timeout
        self.result: str | None = None
        self.done = threading.Event()


class VoiceAssistant:
    def __init__(self, args):
        from audio.stt import Microphone, Transcriber
        from audio.tts import Speaker
        from audio.wakeword import Hotkey, WakeWordDetector
        from brain import make_brain
        from tools import registry

        self.args = args
        self.speaker = Speaker()
        print("Loading speech recognition...", flush=True)
        self.transcriber = Transcriber()
        self.transcriber.preload()
        print("Loading wake word model...", flush=True)
        try:
            self.wake = WakeWordDetector()
        except Exception as e:
            log.error("Wake word unavailable (%s). Use the hotkey %s.", e, config.HOTKEY)
            self.wake = None
        self.mic = Microphone()
        self.hotkey_event = threading.Event()
        self.hotkey = Hotkey(config.HOTKEY, self.hotkey_event.set)
        self.listen_requests: queue.Queue[ListenRequest] = queue.Queue()
        self.commands: queue.Queue[str] = queue.Queue()
        self.brain = make_brain(io=self)
        registry.notify = self._notify
        self.threads: list[threading.Thread] = []
        self.said_goodbye = False
        # Set after Jarvis answers: listen for a follow-up without the wake word.
        self.follow_up = threading.Event()

    # ---- ConfirmIO protocol (called from the brain thread)
    def say_and_wait(self, text: str) -> None:
        print(f"Jarvis: {text}", flush=True)
        self.speaker.say_and_wait(text)

    def listen_reply(self, timeout: float) -> str | None:
        req = ListenRequest(timeout)
        self.listen_requests.put(req)
        req.done.wait(timeout + 30)
        return req.result

    def _notify(self, text: str) -> None:
        from audio.tts import play_chime
        print(f"Jarvis: {text}", flush=True)
        play_chime("done")
        self.speaker.say(text)

    # ---- mic loop
    def _record_and_transcribe(self, start_timeout: float) -> str | None:
        from audio.stt import record_until_silence
        from audio.tts import play_chime

        state.set_state(state.LISTENING)
        play_chime("listen")
        self.mic.flush()
        audio = record_until_silence(self.mic, start_timeout=start_timeout, cancel=state.shutdown_event)
        if audio is None or len(audio) < 16000 * 0.3:
            state.set_state(state.IDLE)
            return None
        state.set_state(state.THINKING)
        t0 = time.time()
        text, lang = self.transcriber.transcribe(audio)
        log.info("heard (%s, %.1fs): %s", lang, time.time() - t0, text)
        if not text:
            state.set_state(state.IDLE)
            return None
        print(f"You: {text}", flush=True)
        return text

    def mic_loop(self) -> None:
        self.mic.start()
        while not state.shutdown_event.is_set():
            try:
                req = self.listen_requests.get_nowait()
            except queue.Empty:
                req = None
            if req is not None:
                self.speaker.wait_until_done(30)
                req.result = self._record_and_transcribe(start_timeout=req.timeout)
                req.done.set()
                if self.wake:
                    self.wake.reset()
                continue

            frame = self.mic.read(timeout=0.3)
            if state.is_paused():
                self.hotkey_event.clear()
                self.follow_up.clear()
                continue
            # Conversation mode: once Jarvis has finished answering, keep listening
            # for a few seconds so you can reply without saying "Hey Jarvis" again.
            if self.follow_up.is_set() and not self.speaker.is_speaking and not self.hotkey_event.is_set():
                self.follow_up.clear()
                time.sleep(0.25)  # let the speaker's last syllable die out
                text = self._record_and_transcribe(start_timeout=config.FOLLOW_UP_SECONDS)
                if self.wake:
                    self.wake.reset()
                if not self._handle_utterance(text):
                    break
                continue
            triggered = self.hotkey_event.is_set()
            if not triggered and frame is not None and self.wake is not None:
                triggered = self.wake.process(frame)
            if not triggered:
                continue
            self.hotkey_event.clear()
            self.follow_up.clear()
            if self.speaker.is_speaking:
                self.speaker.stop()  # interruption
                time.sleep(0.15)
            text = self._record_and_transcribe(start_timeout=6.0)
            if self.wake:
                self.wake.reset()
            if not self._handle_utterance(text):
                break
        self.mic.stop()

    def _handle_utterance(self, text: str | None) -> bool:
        """Queue a heard command. Returns False when Jarvis should shut down."""
        if not text:
            return True
        if is_sleep_command(text):
            self.said_goodbye = True
            self.speaker.say_and_wait(f"Going offline. Goodbye, {config.USER_NAME}.")
            request_shutdown()
            return False
        self.commands.put(text)
        return True

    def brain_loop(self) -> None:
        while not state.shutdown_event.is_set():
            try:
                text = self.commands.get(timeout=0.5)
            except queue.Empty:
                continue
            state.set_state(state.THINKING)
            reply = self.brain.ask(text)
            print(f"Jarvis: {reply}", flush=True)
            self.speaker.say(reply)
            if config.FOLLOW_UP_SECONDS > 0 and not state.shutdown_event.is_set():
                self.follow_up.set()
            time.sleep(0.1)
            if not self.speaker.is_speaking and state.get_state() == state.THINKING:
                state.set_state(state.IDLE)

    def start(self) -> None:
        if self.hotkey.start():
            print(f"Push-to-talk hotkey: {config.HOTKEY}", flush=True)
        for target, name in ((self.mic_loop, "mic"), (self.brain_loop, "brain")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self.threads.append(t)
        g = greeting()
        print(f"Jarvis: {g}", flush=True)
        self.speaker.say(g)
        if self.wake:
            print("Listening for 'Hey Jarvis'...", flush=True)

    def stop(self) -> None:
        self.hotkey.stop()
        self.speaker.wait_until_done(8)


def request_shutdown(*_):
    state.shutdown_event.set()


def run_voice_mode(args) -> None:
    from ui.overlay import Overlay, Tray

    assistant = VoiceAssistant(args)
    signal.signal(signal.SIGINT, request_shutdown)
    tray = Tray(on_quit=request_shutdown)
    show_overlay = config.SHOW_OVERLAY and not args.no_ui
    show_tray = config.SHOW_TRAY and not args.no_ui

    assistant.start()
    if show_tray and not (config.IS_MAC and show_overlay):
        tray.start(detached=not config.IS_MAC)
    try:
        if show_overlay:
            try:
                Overlay(on_quit=request_shutdown).run()
            except Exception as e:
                log.warning("Overlay unavailable: %s", e)
        while not state.shutdown_event.is_set():
            state.shutdown_event.wait(0.3)
    except KeyboardInterrupt:
        pass
    state.shutdown_event.set()
    if not assistant.said_goodbye:
        print(f"Jarvis: Going offline. Goodbye, {config.USER_NAME}.", flush=True)
        assistant.speaker.stop()
        assistant.speaker.say(f"Going offline. Goodbye, {config.USER_NAME}.")
    assistant.stop()
    tray.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="JARVIS voice assistant")
    parser.add_argument("--text", action="store_true", help="type commands instead of speaking")
    parser.add_argument("--quiet", action="store_true", help="text mode: don't speak replies aloud")
    parser.add_argument("--no-ui", action="store_true", help="voice mode: no overlay or tray icon")
    parser.add_argument("--wait-timers", action="store_true", help="text mode: wait for timers before exiting")
    parser.add_argument("-v", "--verbose", action="store_true", help="show tool calls and debug info")
    args = parser.parse_args()
    setup_logging(args.verbose)

    from brain import backend_name
    backend = backend_name()
    print("Brain: " + ("Claude Code (your Claude Code login)" if backend == "claude_code" else "Anthropic API"), flush=True)
    if backend == "api" and not config.ANTHROPIC_API_KEY:
        print("No API key: open .env and replace 'put your api key here' after ANTHROPIC_API_KEY= "
              "with your Anthropic API key. Jarvis will not start without it.", flush=True)
        sys.exit(3)  # run_jarvis.bat stops on exit code 3 instead of restarting
    if config.SAFE_MODE:
        print("SAFE_MODE is on: shell commands are disabled.", flush=True)

    try:
        if args.text:
            run_text_mode(args)
        else:
            run_voice_mode(args)
    except KeyboardInterrupt:
        pass
    finally:
        state.shutdown_event.set()
    os._exit(0)  # don't wait on daemon threads (audio streams, hooks)


if __name__ == "__main__":
    main()
