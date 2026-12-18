"""Claude API client with a full manual tool-use loop."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any

import anthropic

import config
from brain.memory import ConversationMemory
from brain.personality import system_prompt
from safety.guard import ConfirmIO
from tools import registry

log = logging.getLogger("jarvis.brain")

SERVER_TROUBLE = f"I'm having trouble reaching my servers, {config.USER_NAME}."
MAX_TOOL_ROUNDS = 12
FALLBACK_BETA = "server-side-fallback-2026-07-01"
NOTE_PREFIX = "[Tools used this turn:"


class Brain:
    def __init__(self, io: ConfirmIO | None = None, memory: ConversationMemory | None = None):
        self.io = io
        self.memory = memory or ConversationMemory()
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY or None, max_retries=2, timeout=90)
        self.tools = registry.schemas()
        self.system = system_prompt() + (
            f"\n\nEarlier assistant turns may end with a bracketed '{NOTE_PREFIX} ...]' note that the system "
            "recorded for your reference. Never write such notes yourself."
        )
        self.use_fallbacks = config.CLAUDE_FALLBACKS

    # ------------------------------------------------------------------ API call
    def _create(self, messages: list[dict[str, Any]]):
        kwargs: dict[str, Any] = dict(
            model=config.CLAUDE_MODEL,
            max_tokens=config.CLAUDE_MAX_TOKENS,
            system=self.system,
            tools=self.tools,
            messages=messages,
            output_config={"effort": config.CLAUDE_EFFORT},
            cache_control={"type": "ephemeral"},
        )
        if self.use_fallbacks:
            try:
                return self.client.beta.messages.create(
                    betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            except anthropic.BadRequestError as e:
                if "fallback" not in str(e).lower():
                    raise
                log.warning("Server-side fallbacks unavailable, disabling: %s", e)
                self.use_fallbacks = False
        return self.client.messages.create(**kwargs)

    # ------------------------------------------------------------------ main entry
    def ask(self, user_text: str) -> str:
        """Send the user's words, run tools until Claude answers, return the spoken reply."""
        context = f"(Local time: {datetime.now():%A %Y-%m-%d %I:%M %p})"
        turn_messages: list[dict[str, Any]] = [{
            "role": "user",
            "content": [{"type": "text", "text": context}, {"type": "text", "text": user_text}],
        }]
        actions: list[str] = []
        reply = ""
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                response = self._create(self.memory.messages() + turn_messages)
                if response.stop_reason == "refusal":
                    reply = f"I'm afraid I can't help with that one, {config.USER_NAME}."
                    break

                turn_messages.append({"role": "assistant", "content": response.content})
                tool_uses = [b for b in response.content if b.type == "tool_use"]
                text = " ".join(b.text for b in response.content if b.type == "text").strip()

                if response.stop_reason != "tool_use" or not tool_uses:
                    reply = text
                    break

                results = []
                for block in tool_uses:
                    args = block.input if isinstance(block.input, dict) else {}
                    log.info("tool %s %s", block.name, json.dumps(args, ensure_ascii=False)[:300])
                    result, is_error = registry.dispatch(block.name, args, self.io)
                    log.info(" -> %s", result[:300].replace("\n", " | "))
                    actions.append(f"{block.name}({_short_args(args)}) -> {result[:160]}".replace("\n", " "))
                    item: dict[str, Any] = {"type": "tool_result", "tool_use_id": block.id, "content": result}
                    if is_error:
                        item["is_error"] = True
                    results.append(item)
                # All results go back in one user message.
                turn_messages.append({"role": "user", "content": results})
            else:
                reply = reply or f"That took more steps than I'd like, {config.USER_NAME}. I've stopped there."
        except anthropic.AuthenticationError:
            log.error("Authentication failed - check ANTHROPIC_API_KEY")
            return f"My API key isn't working, {config.USER_NAME}. Please check the settings."
        except (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError) as e:
            log.error("API unavailable: %s", e)
            return SERVER_TROUBLE
        except anthropic.APIStatusError as e:
            log.error("API error %s: %s", e.status_code, e.message)
            return SERVER_TROUBLE
        except TypeError as e:
            if "authentication" in str(e).lower():
                log.error("No Anthropic credentials: set ANTHROPIC_API_KEY in .env")
                return f"I don't have an API key yet, {config.USER_NAME}. Please add one to the settings file."
            log.exception("Unexpected error in the tool loop")
            return SERVER_TROUBLE
        except Exception:
            log.exception("Unexpected error in the tool loop")
            return SERVER_TROUBLE

        reply = clean_for_speech(reply) or ("Done." if actions else f"Sorry {config.USER_NAME}, I have nothing to add.")
        note = f"\n{NOTE_PREFIX} " + "; ".join(actions)[:1200] + "]" if actions else ""
        self.memory.add(user_text, reply + note)
        return reply


def _short_args(args: dict[str, Any]) -> str:
    s = json.dumps(args, ensure_ascii=False)
    return s if len(s) <= 120 else s[:117] + "..."


def clean_for_speech(text: str) -> str:
    """Strip markdown / emojis / internal notes so TTS reads cleanly."""
    if not text:
        return ""
    text = text.split(NOTE_PREFIX)[0]
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\*\*|__|\*|#+\s|^\s*[-•]\s+", "", text, flags=re.M)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF️]", "", text)
    return re.sub(r"\s+", " ", text).strip()
