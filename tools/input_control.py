"""Keyboard typing, hotkeys and media keys (pyautogui)."""
from __future__ import annotations

import config
from tools.registry import tool
from ui import pointer_markers

KEY_ALIASES = {
    "control": "ctrl", "cmd": "command", "windows": "win", "super": "win", "meta": "win",
    "escape": "esc", "return": "enter", "del": "delete", "page up": "pageup", "page down": "pagedown",
    "spacebar": "space", "option": "alt",
}


def _pyautogui():
    import pyautogui  # imported lazily: it needs a display
    pyautogui.FAILSAFE = True
    return pyautogui


@tool("type_text", "Type text at the current cursor position as if from the keyboard.",
      {"text": {"type": "string", "description": "Text to type"}}, ["text"])
def type_text(text: str) -> str:
    pg = _pyautogui()
    pointer_markers.notify("type")
    if text.isascii():
        pg.write(text, interval=0.01)
    else:
        # pyautogui can't type non-ASCII; paste via the clipboard instead.
        import pyperclip
        old = pyperclip.paste()
        pyperclip.copy(text)
        pg.hotkey("command" if config.IS_MAC else "ctrl", "v")
        pyperclip.copy(old)
    return f"Typed {len(text)} characters."


@tool("press_keys",
      "Press a key or key combination, e.g. 'enter', 'ctrl+c', 'alt+tab', 'win+d', 'ctrl+shift+esc'.",
      {"keys": {"type": "string", "description": "Keys joined with '+'"}}, ["keys"])
def press_keys(keys: str) -> str:
    pg = _pyautogui()
    parts = [KEY_ALIASES.get(k.strip().lower(), k.strip().lower()) for k in keys.replace(" + ", "+").split("+") if k.strip()]
    if config.IS_MAC:
        parts = ["command" if p == "win" else p for p in parts]
    bad = [p for p in parts if p not in pg.KEYBOARD_KEYS]
    if bad:
        return f"Unknown key(s): {', '.join(bad)}"
    pointer_markers.notify("click")
    if len(parts) == 1:
        pg.press(parts[0])
    else:
        pg.hotkey(*parts)
    return f"Pressed {'+'.join(parts)}."


MEDIA_KEYS = {"play": "playpause", "pause": "playpause", "play_pause": "playpause", "toggle": "playpause",
              "next": "nexttrack", "previous": "prevtrack", "prev": "prevtrack", "stop": "stop"}


@tool("media_control", "Control media playback with the system media keys.",
      {"action": {"type": "string", "enum": ["play_pause", "next", "previous", "stop"],
                  "description": "play_pause toggles play/pause"}},
      ["action"])
def media_control(action: str) -> str:
    key = MEDIA_KEYS.get(action.lower().strip())
    if not key:
        return f"Unknown media action '{action}'."
    if config.IS_LINUX:
        import shutil
        import subprocess
        if shutil.which("playerctl"):
            cmd = {"playpause": "play-pause", "nexttrack": "next", "prevtrack": "previous", "stop": "stop"}[key]
            subprocess.run(["playerctl", cmd], capture_output=True)
            return f"Media: {action}."
    if config.IS_MAC:
        # pyautogui media keys don't work on macOS; use AppleScript for Music/Spotify.
        import subprocess
        verb = {"playpause": "playpause", "nexttrack": "next track", "prevtrack": "previous track", "stop": "pause"}[key]
        for app in ("Spotify", "Music"):
            script = f'if application "{app}" is running then tell application "{app}" to {verb}'
            subprocess.run(["osascript", "-e", script], capture_output=True)
        return f"Media: {action}."
    _pyautogui().press(key)
    return f"Media: {action}."


@tool("mouse_move", "Move the mouse pointer to screen coordinates (x, y). Cursor markers follow it.",
      {"x": {"type": "integer"}, "y": {"type": "integer"}}, ["x", "y"])
def mouse_move(x: int, y: int) -> str:
    pg = _pyautogui()
    pointer_markers.notify("move")
    pg.moveTo(int(x), int(y), duration=0.4)
    return f"Moved mouse to {x}, {y}."


@tool("mouse_click", "Click the mouse, optionally at screen coordinates (x, y). Cursor markers flash on the click.",
      {"x": {"type": "integer"}, "y": {"type": "integer"},
       "button": {"type": "string", "enum": ["left", "right", "middle"]},
       "double": {"type": "boolean", "description": "Double-click"}}, [])
def mouse_click(x: int | None = None, y: int | None = None, button: str = "left", double: bool = False) -> str:
    pg = _pyautogui()
    pointer_markers.notify("move")
    if x is not None and y is not None:
        pg.moveTo(int(x), int(y), duration=0.4)
    pointer_markers.notify("click")
    pg.click(clicks=2 if double else 1, button=button)
    return f"{'Double-clicked' if double else 'Clicked'} {button}."
