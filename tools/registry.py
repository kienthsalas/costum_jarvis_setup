"""Tool definitions (JSON schemas) and the dispatcher.

Add a tool: write a function in any tools/*.py module and decorate it with
@tool(...). Import that module in _load_all() below. Done.
"""
from __future__ import annotations

import json
import logging
import traceback
from dataclasses import dataclass
from typing import Any, Callable

from safety import guard

log = logging.getLogger("jarvis.tools")

MAX_RESULT_CHARS = 3000


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    func: Callable[..., Any]


_TOOLS: dict[str, Tool] = {}

# Set by main.py: called with a sentence to speak (timers / reminders).
notify: Callable[[str], None] = lambda text: print(f"[Jarvis] {text}")


def tool(name: str, description: str, properties: dict[str, Any] | None = None,
         required: list[str] | None = None):
    """Register a function as a Claude tool."""
    def deco(func: Callable[..., Any]):
        _TOOLS[name] = Tool(
            name=name,
            description=description,
            input_schema={
                "type": "object",
                "properties": properties or {},
                "required": required or [],
            },
            func=func,
        )
        return func
    return deco


_loaded = False


def _load_all() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    # Importing registers the tools.
    from tools import apps, files, input_control, system, web  # noqa: F401


def schemas() -> list[dict[str, Any]]:
    """Tool definitions for the Claude API, in a stable order (keeps the prompt cache warm)."""
    _load_all()
    return [
        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        for t in sorted(_TOOLS.values(), key=lambda t: t.name)
    ]


def names() -> list[str]:
    _load_all()
    return sorted(_TOOLS)


def _truncate(text: str) -> str:
    if len(text) <= MAX_RESULT_CHARS:
        return text
    return text[:MAX_RESULT_CHARS] + f"\n...[truncated, {len(text) - MAX_RESULT_CHARS} more chars]"


def dispatch(name: str, args: dict[str, Any], io: guard.ConfirmIO | None = None) -> tuple[str, bool]:
    """Run a tool through the safety guard. Returns (result_text, is_error)."""
    _load_all()
    t = _TOOLS.get(name)
    if t is None:
        msg = f"Unknown tool: {name}"
        guard.log_action(name, args, msg, "unknown", None)
        return msg, True
    if not isinstance(args, dict):
        args = {}

    risk, reason = guard.assess(name, args)
    confirmed: bool | None = None
    if risk == guard.BLOCKED:
        msg = f"Blocked by safety policy: {reason}"
        guard.log_action(name, args, msg, risk, None)
        return msg, True
    if risk == guard.HIGH:
        if io is None:
            confirmed = False
        else:
            confirmed = guard.confirm(io, name, args, reason)
        if not confirmed:
            msg = "The user did not confirm this high-risk action, so it was cancelled. Do not retry it."
            guard.log_action(name, args, msg, risk, False)
            return msg, True

    try:
        result = t.func(**args)
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
        is_error = False
    except TypeError as e:
        text, is_error = f"Invalid arguments for {name}: {e}", True
    except Exception as e:
        log.debug(traceback.format_exc())
        text, is_error = f"Error in {name}: {type(e).__name__}: {e}", True
    text = _truncate(text)
    guard.log_action(name, args, text, risk, confirmed)
    return text, is_error
