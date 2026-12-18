"""Offline unit tests: python -m tests.test_modules (no API key, mic or speakers needed)."""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from safety import guard
from tools import registry
from tools.system import parse_when
from tools.web import to_url
from brain.claude_client import clean_for_speech
from brain.memory import ConversationMemory
from main import is_sleep_command

fails = 0


def check(cond, label):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        fails += 1


class FakeIO:
    def __init__(self, reply):
        self.reply, self.said = reply, []
    def say_and_wait(self, text):
        self.said.append(text)
    def listen_reply(self, timeout):
        return self.reply


# --- registry
names = registry.names()
expected = {"open_app", "close_app", "run_shell_command", "open_website", "search_files", "open_file",
            "create_file", "read_file", "get_system_info", "set_volume", "set_mute", "set_brightness",
            "take_screenshot", "type_text", "press_keys", "media_control", "lock_screen", "sleep",
            "shutdown", "restart", "set_timer", "set_reminder", "get_clipboard", "set_clipboard",
            "delete_path", "move_path", "list_timers", "cancel_timer"}
check(expected <= set(names), f"registry has all {len(expected)} tools ({len(names)} total)")
check(all(s["input_schema"]["type"] == "object" for s in registry.schemas()), "schemas are objects")

# --- guard classification
sysroot = os.environ.get("SystemRoot", r"C:\Windows") if config.IS_WINDOWS else "/etc"
check(guard.assess("delete_path", {"path": os.path.join(sysroot, "x.txt")})[0] == guard.BLOCKED, "delete in system folder blocked")
check(guard.assess("create_file", {"path": os.path.join(sysroot, "..", os.path.basename(sysroot), "x")})[0] == guard.BLOCKED, "path traversal into system folder blocked")
check(guard.assess("delete_path", {"path": str(Path.home() / "x.txt")})[0] == guard.HIGH, "delete in home is HIGH")
check(guard.assess("create_file", {"path": str(Path.home() / "x.txt")})[0] == guard.LOW, "create in home is LOW")
check(guard.assess("shutdown", {})[0] == guard.HIGH, "shutdown HIGH")
check(guard.assess("run_shell_command", {"command": "Get-Date -Format yyyy"})[0] == guard.LOW, "Get-Date -Format is LOW")
for cmd in ["rm -rf ~/x", "del foo.txt", "Remove-Item x", "sudo apt update", "format D:", "rmdir x", "reg add HKCU\\x", "chmod -R 777 ~"]:
    check(guard.assess("run_shell_command", {"command": cmd})[0] == guard.HIGH, f"destructive: {cmd}")
check(guard.assess("run_shell_command", {"command": f"del {sysroot}\\system32\\x.dll"})[0] == guard.BLOCKED, "destructive on system path BLOCKED")
check(guard.assess("close_app", {"name": "explorer.exe"})[0] == guard.HIGH, "killing explorer is HIGH")
check(guard.assess("close_app", {"name": "chrome"})[0] == guard.LOW, "closing chrome is LOW")
config.SAFE_MODE = True
check(guard.assess("run_shell_command", {"command": "echo hi"})[0] == guard.BLOCKED, "SAFE_MODE blocks shell")
config.SAFE_MODE = False

# --- confirmation words
for w in ["yes", "Yes, go ahead.", "confirm", "sige", "opo"]:
    check(guard.is_affirmative(w), f"affirmative: {w}")
for w in ["no", "don't do that", "cancel", "maybe", None, "", "yes no"]:
    check(not guard.is_affirmative(w), f"not affirmative: {w!r}")

# --- dispatch through guard (high risk declined / accepted)
tmp = Path(tempfile.mkdtemp(dir=Path.home())) / "jarvis_test.txt"
out, err = registry.dispatch("create_file", {"path": str(tmp), "content": "hello jarvis"})
check(not err and tmp.exists(), "create_file works")
out, err = registry.dispatch("read_file", {"path": str(tmp)})
check(out == "hello jarvis", "read_file works")
io = FakeIO("no")
out, err = registry.dispatch("delete_path", {"path": str(tmp)}, io)
check(err and tmp.exists() and io.said, "delete declined -> file kept, Jarvis asked")
io = FakeIO(None)
out, err = registry.dispatch("delete_path", {"path": str(tmp)}, io)
check(err and tmp.exists(), "delete timeout -> cancelled")
io = FakeIO("yes go ahead")
out, err = registry.dispatch("delete_path", {"path": str(tmp)}, io)
check(not err and not tmp.exists(), f"delete confirmed -> deleted ({out})")
os.rmdir(tmp.parent)
out, err = registry.dispatch("nope", {})
check(err, "unknown tool -> error")
out, err = registry.dispatch("set_timer", {"bogus": 1})
check(err and "Invalid arguments" in out, "bad args -> error")
out, err = registry.dispatch("get_system_info", {})
check(not err and "Battery" in out and "Time" in out, "get_system_info:\n" + out)
out, err = registry.dispatch("run_shell_command", {"command": "echo jarvis-ok"})
check(not err and "jarvis-ok" in out, "run_shell_command echo")
out, err = registry.dispatch("search_files", {"query": "jarvis", "folder": str(config.BASE_DIR)})
check(not err and "main.py" not in out and "jarvis" in out.lower(), "search_files")
out, err = registry.dispatch("set_clipboard", {"text": "jarvis clip"})
out2, _ = registry.dispatch("get_clipboard", {})
check(out2 == "jarvis clip", "clipboard round trip")
log_lines = config.ACTIONS_LOG.read_text(encoding="utf-8").strip().splitlines()
check(len(log_lines) >= 5 and '"confirmed": false' in "\n".join(log_lines), "actions.log written")

# --- time parsing
now = datetime(2026, 12, 16, 14, 0, 0)
check(parse_when("in 10 minutes", now) == datetime(2026, 12, 16, 14, 10), "in 10 minutes")
check(parse_when("1 hour and 30 minutes", now) == datetime(2026, 12, 16, 15, 30), "1 hour and 30 minutes")
check(parse_when("5:30 pm", now) == datetime(2026, 12, 16, 17, 30), "5:30 pm")
check(parse_when("9am", now) == datetime(2026, 12, 17, 9, 0), "9am (tomorrow since passed)")
check(parse_when("tomorrow 8:15 am", now) == datetime(2026, 12, 17, 8, 15), "tomorrow 8:15 am")
check(parse_when("2026-12-20T10:00", now) == datetime(2026, 12, 20, 10, 0), "ISO")

# --- misc
check(to_url("youtube.com") == ("https://youtube.com", False), "domain -> url")
check(to_url("weather in manila")[1], "query -> search")
check(clean_for_speech("**Done!** 🎉 Opened `chrome`.") == "Done! Opened chrome.", "clean_for_speech")
check(is_sleep_command("Jarvis, go to sleep.") and is_sleep_command("go to sleep"), "sleep phrase")
check(not is_sleep_command("put the computer to sleep"), "computer sleep is not Jarvis sleep")
m = ConversationMemory(max_exchanges=3)
for i in range(5):
    m.add(f"u{i}", f"a{i}")
msgs = m.messages()
check(len(msgs) == 6 and msgs[0]["content"] == "u2", "memory keeps last N exchanges")

print(f"\n{'ALL PASSED' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
