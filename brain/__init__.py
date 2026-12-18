"""Brain backends: the Anthropic API (claude_client) or Claude Code headless (claude_code_client)."""
from __future__ import annotations

import logging

import config

log = logging.getLogger("jarvis.brain")


def backend_name() -> str:
    b = config.JARVIS_BACKEND
    if b in ("api", "claude_code"):
        return b
    if config.ANTHROPIC_API_KEY:
        return "api"
    from brain.claude_code_client import find_claude
    return "claude_code" if find_claude() else "api"


def make_brain(io=None):
    name = backend_name()
    if name == "claude_code":
        from brain.claude_code_client import ClaudeCodeBrain
        log.info("Brain: Claude Code (claude -p, your Claude Code login)")
        return ClaudeCodeBrain(io=io)
    from brain.claude_client import Brain
    log.info("Brain: Anthropic API")
    return Brain(io=io)
