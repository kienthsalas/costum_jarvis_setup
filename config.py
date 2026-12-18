"""Settings loaded from .env (with sensible defaults)."""
from __future__ import annotations

import os
import platform
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)  # .env wins over inherited env vars


def _bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


OS_NAME = platform.system()  # "Windows", "Darwin", "Linux"
IS_WINDOWS = OS_NAME == "Windows"
IS_MAC = OS_NAME == "Darwin"
IS_LINUX = OS_NAME == "Linux"

# API keys come ONLY from .env (never hardcode one here). The placeholder counts as "no key".
KEY_PLACEHOLDER = "put your api key here"


def _secret(name: str) -> str:
    val = os.getenv(name, "").strip().strip('"').strip("'")
    return "" if val.lower() == KEY_PLACEHOLDER else val


ANTHROPIC_API_KEY = _secret("ANTHROPIC_API_KEY")
# api (default) = needs ANTHROPIC_API_KEY in .env; claude_code = opt-in, uses your Claude Code login;
# auto = API key if set, otherwise Claude Code
JARVIS_BACKEND = os.getenv("JARVIS_BACKEND", "api").strip().lower() or "api"
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5").strip() or "claude-sonnet-5-5"
# Effort controls thinking depth / latency. "low" keeps voice replies snappy.
CLAUDE_EFFORT = os.getenv("JARVIS_EFFORT", "low").strip() or "low"
CLAUDE_MAX_TOKENS = int(_float("JARVIS_MAX_TOKENS", 16000))
# Server-side refusal fallback (beta). Set to false if your platform rejects it.
CLAUDE_FALLBACKS = _bool("JARVIS_FALLBACKS", True)

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base").strip() or "base"
# auto = detect English vs Filipino per utterance; or force "en" / "tl"
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "auto").strip().lower() or "auto"
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto").strip() or "auto"  # auto | cpu | cuda
TTS_VOICE = os.getenv("TTS_VOICE", "en-GB-RyanNeural").strip() or "en-GB-RyanNeural"
WAKE_WORD_THRESHOLD = _float("WAKE_WORD_THRESHOLD", 0.3)
HOTKEY = os.getenv("HOTKEY", "ctrl+alt+j").strip() or "ctrl+alt+j"
SAFE_MODE = _bool("SAFE_MODE", False)
SHOW_OVERLAY = _bool("SHOW_OVERLAY", True)
SHOW_TRAY = _bool("SHOW_TRAY", True)
USER_NAME = os.getenv("USER_NAME", "sir").strip() or "sir"

SILENCE_SECONDS = _float("SILENCE_SECONDS", 1.5)
MAX_RECORD_SECONDS = _float("MAX_RECORD_SECONDS", 20)
CONFIRM_TIMEOUT = _float("CONFIRM_TIMEOUT", 10)
# After Jarvis answers, listen this many seconds for a follow-up without the wake word (0 = off).
FOLLOW_UP_SECONDS = _float("FOLLOW_UP_SECONDS", 8)
MEMORY_EXCHANGES = int(_float("MEMORY_EXCHANGES", 20))

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
ACTIONS_LOG = LOG_DIR / "actions.log"
APP_LOG = LOG_DIR / "jarvis.log"
SCREENSHOT_DIR = Path.home() / "Pictures" / "Jarvis"
