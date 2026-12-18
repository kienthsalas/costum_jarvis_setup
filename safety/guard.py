"""Risk classification, spoken confirmation and the action log."""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import config

LOW, HIGH, BLOCKED = "low", "high", "blocked"

# Tools that are always high risk.
ALWAYS_HIGH = {"delete_path", "move_path", "shutdown", "restart"}

# Tools that write somewhere on disk (checked against protected folders).
WRITE_TOOLS = {"create_file": ("path",), "delete_path": ("path",), "move_path": ("source", "destination")}

DESTRUCTIVE_PATTERNS = [
    r"\brm\b", r"\brmdir\b", r"\brd\b", r"\bdel\b", r"\berase\b", r"(?<![-.])\bformat\b(?!-)",
    r"\bshutdown\b", r"\breboot\b", r"\bpoweroff\b", r"\bhalt\b", r"\breg\b",
    r"\bregedit\b", r"\bsudo\b", r"\bsu\b", r"\bmkfs", r"\bchmod\s+-r", r"\bchown\s+-r",
    r"\bdd\b", r"\bdiskpart\b", r"\bbcdedit\b", r"\bkill\b", r"\bkillall\b", r"\bpkill\b",
    r"\btaskkill\b", r"\bstop-process\b", r"\bremove-item\b", r"\bri\b", r"\bformat-volume\b",
    r"\bclear-disk\b", r"\bmv\b", r"\bmove\b", r"\bmove-item\b", r"\bcipher\s+/w",
    r"\bvssadmin\b", r"\bwmic\b", r"\bnet\s+user\b", r"\bset-executionpolicy\b",
    r">\s*/dev/", r":\(\)\s*\{", r"\bgit\s+(push\s+--force|reset\s+--hard|clean\s+-f)",
    r"\bsc\s+(delete|stop|config)\b", r"\bschtasks\b", r"\bcrontab\s+-r\b",
]

PROTECTED_PROCESSES = {
    # Windows
    "system", "system idle process", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "svchost.exe", "dwm.exe", "explorer.exe", "fontdrvhost.exe",
    "registry", "memcompression", "spoolsv.exe", "audiodg.exe",
    # macOS
    "kernel_task", "launchd", "windowserver", "loginwindow", "finder", "dock", "systemuiserver",
    # Linux
    "systemd", "init", "kthreadd", "xorg", "gnome-shell", "plasmashell", "dbus-daemon", "sshd",
}


def _protected_roots() -> list[str]:
    if config.IS_WINDOWS:
        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        drive = os.environ.get("SystemDrive", "C:")
        roots = [sysroot, drive + "\\Program Files", drive + "\\Program Files (x86)",
                 drive + "\\ProgramData", drive + "\\Recovery", drive + "\\$Recycle.Bin",
                 drive + "\\System Volume Information", drive + "\\Boot"]
    elif config.IS_MAC:
        roots = ["/System", "/Library", "/usr", "/bin", "/sbin", "/etc", "/private", "/var",
                 "/Applications", "/cores", "/dev"]
    else:
        roots = ["/etc", "/usr", "/bin", "/sbin", "/boot", "/lib", "/lib32", "/lib64", "/sys",
                 "/proc", "/dev", "/var", "/root", "/opt", "/snap", "/srv"]
    return [os.path.normcase(os.path.abspath(r)) for r in roots]


def normalize(path: str) -> str:
    return os.path.normcase(os.path.abspath(os.path.expandvars(os.path.expanduser(path.strip().strip('"')))))


def is_protected_path(path: str) -> bool:
    try:
        p = normalize(path)
        try:
            p = os.path.normcase(str(Path(p).resolve()))  # follow symlinks / junctions
        except OSError:
            pass
    except Exception:
        return True
    if config.IS_WINDOWS and re.fullmatch(r"[a-z]:\\?", p):
        return True  # a drive root itself
    if not config.IS_WINDOWS and p == "/":
        return True
    for root in _protected_roots():
        if p == root or p.startswith(root.rstrip("\\/") + os.sep):
            return True
    return False


def is_destructive_command(command: str) -> bool:
    c = command.lower()
    return any(re.search(p, c) for p in DESTRUCTIVE_PATTERNS)


def _command_touches_system(command: str) -> bool:
    c = command.lower().replace("/", os.sep) if config.IS_WINDOWS else command.lower()
    for root in _protected_roots():
        if root.lower() in c:
            return True
    if config.IS_WINDOWS and re.search(r"%(systemroot|windir|programfiles)%|\$env:(windir|systemroot)", c):
        return True
    return False


def assess(tool: str, args: dict[str, Any]) -> tuple[str, str]:
    """Return (risk, reason)."""
    if tool == "run_shell_command":
        cmd = str(args.get("command", ""))
        if config.SAFE_MODE:
            return BLOCKED, "SAFE_MODE is on, so shell commands are disabled."
        if is_destructive_command(cmd):
            if _command_touches_system(cmd):
                return BLOCKED, "That command would modify a protected system folder."
            return HIGH, "it looks like a destructive shell command"
        return LOW, ""

    for key in WRITE_TOOLS.get(tool, ()):
        val = args.get(key)
        if val and is_protected_path(str(val)):
            return BLOCKED, f"Access to protected system location '{val}' is not allowed."

    if tool == "close_app":
        name = str(args.get("name", "")).lower().strip()
        bare = name.removesuffix(".exe")
        if name in PROTECTED_PROCESSES or bare in {p.removesuffix(".exe") for p in PROTECTED_PROCESSES}:
            return HIGH, "it is a system process"
        if args.get("force"):
            return HIGH, "it force-kills processes"
        return LOW, ""

    if tool in ALWAYS_HIGH:
        return HIGH, "it can't easily be undone"
    return LOW, ""


def describe(tool: str, args: dict[str, Any]) -> str:
    """A short spoken description of a pending high-risk action."""
    if tool == "delete_path":
        return f"delete {Path(str(args.get('path', ''))).name or args.get('path')}"
    if tool == "move_path":
        return f"move {args.get('source')} to {args.get('destination')}"
    if tool == "shutdown":
        return "shut down the computer"
    if tool == "restart":
        return "restart the computer"
    if tool == "close_app":
        return f"close {args.get('name')}"
    if tool == "run_shell_command":
        cmd = str(args.get("command", ""))
        return "run the command: " + (cmd if len(cmd) < 120 else cmd[:117] + "...")
    return f"run {tool.replace('_', ' ')}"


YES_WORDS = re.compile(
    r"\b(yes|yeah|yep|yup|confirm|confirmed|go ahead|do it|proceed|affirmative|sure|"
    r"of course|please do|oo|opo|sige|tuloy)\b"
)
NO_WORDS = re.compile(r"\b(no|nope|don'?t|do not|cancel|stop|wait|abort|never|hindi|huwag|wag|ayaw)\b")


def is_affirmative(reply: str | None) -> bool:
    if not reply:
        return False
    r = reply.lower().strip()
    if NO_WORDS.search(r):
        return False
    return bool(YES_WORDS.search(r))


class ConfirmIO(Protocol):
    def say_and_wait(self, text: str) -> None: ...
    def listen_reply(self, timeout: float) -> str | None: ...


def confirm(io: ConfirmIO, tool: str, args: dict[str, Any], reason: str) -> bool:
    action = describe(tool, args)
    io.say_and_wait(f"I'm about to {action}, {config.USER_NAME}. Shall I go ahead?")
    reply = io.listen_reply(config.CONFIRM_TIMEOUT)
    ok = is_affirmative(reply)
    if not ok:
        io.say_and_wait("Cancelled." if reply else "No confirmation received. Cancelled.")
    return ok


_log_lock = threading.Lock()


def log_action(tool: str, args: dict[str, Any], result: str, risk: str, confirmed: bool | None) -> None:
    entry = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "tool": tool,
        "args": args,
        "risk": risk,
        "confirmed": confirmed,
        "result": (result[:500] + "...") if len(result) > 500 else result,
    }
    with _log_lock:
        with open(config.ACTIONS_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
