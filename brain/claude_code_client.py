"""Brain backend that runs Claude Code headless (`claude -p`) with your Claude Code login.

No API key needed. Claude Code gets only Jarvis's tools (through mcp_server.py and the local
tool bridge). Its built-in tools are disabled, so the safety guard still sees every action.
"""
from __future__ import annotations

import atexit
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

import config
from brain.claude_client import NOTE_PREFIX, SERVER_TROUBLE, clean_for_speech
from brain.memory import ConversationMemory
from brain.personality import system_prompt
from safety.guard import ConfirmIO
from tools.bridge import ToolBridge

log = logging.getLogger("jarvis.claude_code")

TIMEOUT = 240  # seconds per command (includes time waiting for spoken confirmations)


def find_claude() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    for cand in (os.path.expanduser("~/.local/bin/claude.exe"), os.path.expanduser("~/.local/bin/claude"),
                 os.path.expanduser("~/.claude/local/claude")):
        if os.path.exists(cand):
            return cand
    return None


class ClaudeCodeBrain:
    def __init__(self, io: ConfirmIO | None = None, memory: ConversationMemory | None = None):
        self.claude = find_claude()
        if not self.claude:
            raise RuntimeError("Claude Code CLI ('claude') not found on PATH")
        self.memory = memory or ConversationMemory()
        self.bridge = ToolBridge(io)
        self.system = system_prompt() + (
            "\n\nYour tools come from the 'jarvis' MCP server. Use them to act on the computer. "
            "Reply with only the words to speak aloud.\n\n"
            f"Earlier Jarvis turns may end with a bracketed '{NOTE_PREFIX} ...]' note that the system "
            "recorded for your reference. Never write such notes yourself."
        )
        fd, self.mcp_config = tempfile.mkstemp(prefix="jarvis_mcp_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"jarvis": {
                "command": sys.executable,
                "args": [str(config.BASE_DIR / "mcp_server.py")],
                "env": {"JARVIS_BRIDGE_URL": self.bridge.url, "JARVIS_BRIDGE_TOKEN": self.bridge.token,
                        "PYTHONIOENCODING": "utf-8"},
            }}}, f)
        atexit.register(self._cleanup)

    def _cleanup(self) -> None:
        try:
            os.remove(self.mcp_config)
        except OSError:
            pass

    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        # Don't look like a nested Claude Code session, and use the Claude Code login (not an API key).
        for k in list(env):
            if k == "CLAUDECODE" or k.startswith("CLAUDE_CODE_") or k in ("ANTHROPIC_API_KEY", "CLAUDE_EFFORT"):
                env.pop(k)
        return env

    def _prompt(self, user_text: str) -> str:
        lines = []
        history = self.memory.messages()
        if history:
            lines.append("Conversation so far (most recent last):")
            for m in history:
                who = "User" if m["role"] == "user" else "Jarvis"
                lines.append(f"{who}: {m['content']}")
            lines.append("")
        lines.append(f"(Local time: {datetime.now():%A %Y-%m-%d %I:%M %p})")
        lines.append(f"User says: {user_text}")
        return "\n".join(lines)

    def ask(self, user_text: str) -> str:
        cmd = [
            self.claude, "-p",
            "--output-format", "json",
            "--model", config.CLAUDE_MODEL,
            "--effort", config.CLAUDE_EFFORT,
            "--tools", "",
            "--strict-mcp-config", "--mcp-config", self.mcp_config,
            "--allowedTools", "mcp__jarvis",
            "--system-prompt", self.system,
            "--setting-sources", "",
            "--no-session-persistence",
        ]
        self.bridge.calls.clear()
        try:
            proc = subprocess.run(cmd, input=self._prompt(user_text), capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=TIMEOUT, env=self._env(),
                                  cwd=str(config.BASE_DIR))
        except subprocess.TimeoutExpired:
            log.error("claude -p timed out")
            return f"That took too long, {config.USER_NAME}. I've given up on it."
        except OSError as e:
            log.error("Could not run Claude Code: %s", e)
            return SERVER_TROUBLE

        data = None
        for line in reversed(proc.stdout.strip().splitlines()):
            try:
                data = json.loads(line)
                break
            except json.JSONDecodeError:
                continue
        if not data:
            log.error("claude -p failed (exit %s): %s %s", proc.returncode, proc.stdout[-500:], proc.stderr[-1000:])
            if "login" in (proc.stdout + proc.stderr).lower():
                return f"Claude Code isn't signed in, {config.USER_NAME}. Please run claude and log in."
            return SERVER_TROUBLE
        if data.get("is_error"):
            log.error("claude -p error: %s", str(data)[:800])
            text = str(data.get("result", "")).lower()
            if "login" in text or "auth" in text:
                return f"Claude Code isn't signed in, {config.USER_NAME}. Please run claude and log in."
            if "limit" in text:
                return f"I've hit my usage limit for now, {config.USER_NAME}."
            return SERVER_TROUBLE

        reply = clean_for_speech(str(data.get("result", ""))) or ("Done." if self.bridge.calls else "Done.")
        note = (f"\n{NOTE_PREFIX} " + "; ".join(self.bridge.calls)[:1200] + "]") if self.bridge.calls else ""
        self.memory.add(user_text, reply + note)
        return reply
