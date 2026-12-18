"""System info, shell, volume, brightness, power, screenshots, timers, clipboard."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from datetime import datetime, timedelta

import psutil

import config
from tools import registry
from tools.registry import tool

SHELL_TIMEOUT = 30


def _run(args: list[str] | str, timeout: float = 15, shell: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, shell=shell,
                          encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------- shell
@tool("run_shell_command",
      "Run a shell command and return stdout/stderr (30 s timeout). On Windows it runs in PowerShell; "
      "on macOS/Linux in bash. Destructive commands require the user's spoken confirmation, and the "
      "tool is disabled when SAFE_MODE is on.",
      {"command": {"type": "string", "description": "The command line to run"}}, ["command"])
def run_shell_command(command: str) -> str:
    if config.IS_WINDOWS:
        args: list[str] | str = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
        shell = False
    else:
        args, shell = command, True
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=SHELL_TIMEOUT, shell=shell,
                           encoding="utf-8", errors="replace", cwd=str(os.path.expanduser("~")),
                           executable="/bin/bash" if shell and os.path.exists("/bin/bash") else None)
    except subprocess.TimeoutExpired:
        return f"Command timed out after {SHELL_TIMEOUT} seconds."
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    parts = [f"exit code {r.returncode}"]
    if out:
        parts.append("stdout:\n" + out)
    if err:
        parts.append("stderr:\n" + err)
    return "\n".join(parts)


# --------------------------------------------------------------------------- info
def _wifi_status() -> str:
    try:
        if config.IS_WINDOWS:
            r = _run(["netsh", "wlan", "show", "interfaces"])
            state = re.search(r"^\s*State\s*:\s*(.+)$", r.stdout, re.M)
            ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", r.stdout, re.M)
            signal = re.search(r"^\s*Signal\s*:\s*(.+)$", r.stdout, re.M)
            if state and "connected" == state.group(1).strip().lower() and ssid:
                return f"connected to {ssid.group(1).strip()}" + (f" ({signal.group(1).strip()} signal)" if signal else "")
            if state:
                return state.group(1).strip()
            # netsh needs Location permission on Windows 11; fall back to the adapter state.
            stats = psutil.net_if_stats()
            wifi = [n for n in stats if re.search(r"wi-?fi|wlan|wireless", n, re.I)]
            if not wifi:
                return "no Wi-Fi adapter found"
            up = any(stats[n].isup for n in wifi)
            hint = " (network name hidden: enable Location services to see it)" if "location" in r.stdout.lower() else ""
            return ("connected" if up else "disconnected") + hint
        if config.IS_MAC:
            for dev in ("en0", "en1"):
                r = _run(["networksetup", "-getairportnetwork", dev])
                if "Current Wi-Fi Network" in r.stdout:
                    return "connected to " + r.stdout.split(":", 1)[1].strip()
            return "not connected"
        if shutil.which("nmcli"):
            r = _run(["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"])
            for line in r.stdout.splitlines():
                if line.startswith("yes:"):
                    return "connected to " + line[4:]
            return "not connected"
    except Exception as e:
        return f"unknown ({e})"
    return "unknown"


@tool("get_system_info",
      "Get the current time and date, battery level, CPU and RAM usage, disk space and Wi-Fi status.")
def get_system_info() -> str:
    now = datetime.now()
    lines = [f"Time: {now.strftime('%I:%M %p').lstrip('0')}", f"Date: {now.strftime('%A, %B %d, %Y')}"]
    bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if bat:
        status = "charging" if bat.power_plugged else "on battery"
        left = ""
        if not bat.power_plugged and bat.secsleft not in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN) and bat.secsleft > 0:
            h, m = divmod(bat.secsleft // 60, 60)
            left = f", about {h}h {m}m left"
        lines.append(f"Battery: {bat.percent:.0f}% ({status}{left})")
    else:
        lines.append("Battery: none detected (desktop or unsupported)")
    lines.append(f"CPU: {psutil.cpu_percent(interval=0.5):.0f}% used, {psutil.cpu_count()} logical cores")
    vm = psutil.virtual_memory()
    lines.append(f"RAM: {vm.percent:.0f}% used ({vm.used / 2**30:.1f} of {vm.total / 2**30:.1f} GB)")
    disk_root = os.environ.get("SystemDrive", "C:") + "\\" if config.IS_WINDOWS else "/"
    du = shutil.disk_usage(disk_root)
    lines.append(f"Disk {disk_root}: {du.free / 2**30:.0f} GB free of {du.total / 2**30:.0f} GB")
    lines.append(f"Wi-Fi: {_wifi_status()}")
    lines.append(f"OS: {config.OS_NAME}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- volume
def _win_endpoint():
    from pycaw.pycaw import AudioUtilities
    speakers = AudioUtilities.GetSpeakers()
    if hasattr(speakers, "EndpointVolume"):  # pycaw >= 20240316
        return speakers.EndpointVolume
    from ctypes import POINTER, cast

    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume
    iface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def _com(fn):
    """pycaw needs COM initialised on the calling thread."""
    import comtypes
    comtypes.CoInitialize()
    try:
        return fn()
    finally:
        comtypes.CoUninitialize()


@tool("set_volume", "Set the master output volume (0-100).",
      {"level": {"type": "integer", "minimum": 0, "maximum": 100}}, ["level"])
def set_volume(level: int) -> str:
    level = max(0, min(100, int(level)))
    if config.IS_WINDOWS:
        def _set():
            ep = _win_endpoint()
            ep.SetMute(0, None)
            ep.SetMasterVolumeLevelScalar(level / 100, None)
        _com(_set)
    elif config.IS_MAC:
        _run(["osascript", "-e", f"set volume output volume {level}"])
    else:
        if shutil.which("pactl"):
            _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"])
        elif shutil.which("amixer"):
            _run(["amixer", "-q", "sset", "Master", f"{level}%"])
        else:
            return "No volume control found (install pactl or amixer)."
    return f"Volume set to {level}%."


@tool("set_mute", "Mute or unmute the system audio output.",
      {"muted": {"type": "boolean", "description": "true to mute, false to unmute"}}, ["muted"])
def set_mute(muted: bool) -> str:
    if config.IS_WINDOWS:
        _com(lambda: _win_endpoint().SetMute(1 if muted else 0, None))
    elif config.IS_MAC:
        _run(["osascript", "-e", f"set volume output muted {'true' if muted else 'false'}"])
    else:
        if shutil.which("pactl"):
            _run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if muted else "0"])
        elif shutil.which("amixer"):
            _run(["amixer", "-q", "sset", "Master", "mute" if muted else "unmute"])
        else:
            return "No volume control found."
    return "Muted." if muted else "Unmuted."


def get_volume() -> int | None:
    if config.IS_WINDOWS:
        return round(_com(lambda: _win_endpoint().GetMasterVolumeLevelScalar()) * 100)
    return None


# --------------------------------------------------------------------------- brightness
@tool("set_brightness", "Set the screen brightness (0-100) on supported displays (mostly laptop screens).",
      {"level": {"type": "integer", "minimum": 0, "maximum": 100}}, ["level"])
def set_brightness(level: int) -> str:
    level = max(0, min(100, int(level)))
    try:
        import screen_brightness_control as sbc
        sbc.set_brightness(level)
        return f"Brightness set to {level}%."
    except Exception as e:
        if config.IS_MAC and shutil.which("brightness"):
            _run(["brightness", str(level / 100)])
            return f"Brightness set to {level}%."
        return f"Brightness control isn't supported on this display: {e}"


# --------------------------------------------------------------------------- screenshot
@tool("take_screenshot", "Take a screenshot of all screens and save it to ~/Pictures/Jarvis. Returns the file path.")
def take_screenshot() -> str:
    config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = config.SCREENSHOT_DIR / f"screenshot_{datetime.now():%Y-%m-%d_%H-%M-%S}.png"
    if config.IS_MAC:
        _run(["screencapture", "-x", str(path)])
    else:
        try:
            from PIL import ImageGrab
            ImageGrab.grab(all_screens=True).save(path)
        except Exception:
            if config.IS_LINUX and shutil.which("gnome-screenshot"):
                _run(["gnome-screenshot", "-f", str(path)])
            elif config.IS_LINUX and shutil.which("scrot"):
                _run(["scrot", str(path)])
            else:
                raise
    if not path.exists():
        return "Screenshot failed (on macOS, allow Screen Recording permission for your terminal)."
    return f"Saved screenshot to {path}"


# --------------------------------------------------------------------------- power
@tool("lock_screen", "Lock the computer screen.")
def lock_screen() -> str:
    if config.IS_WINDOWS:
        import ctypes
        ctypes.windll.user32.LockWorkStation()  # type: ignore[attr-defined]
    elif config.IS_MAC:
        _run(["osascript", "-e",
              'tell application "System Events" to keystroke "q" using {control down, command down}'])
    else:
        for cmd in (["loginctl", "lock-session"], ["xdg-screensaver", "lock"], ["gnome-screensaver-command", "-l"]):
            if shutil.which(cmd[0]) and _run(cmd).returncode == 0:
                break
    return "Screen locked."


def _later(fn, delay: float = 2.0) -> None:
    """Run fn after Jarvis has had a moment to speak."""
    t = threading.Timer(delay, fn)
    t.daemon = True
    t.start()


@tool("sleep", "Put the computer to sleep (suspend).")
def sleep() -> str:
    if config.IS_WINDOWS:
        _later(lambda: subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]), 3)
    elif config.IS_MAC:
        _later(lambda: subprocess.run(["pmset", "sleepnow"]), 3)
    else:
        _later(lambda: subprocess.run(["systemctl", "suspend"]), 3)
    return "Going to sleep in 3 seconds."


@tool("shutdown", "Shut down the computer. HIGH RISK: requires spoken confirmation.")
def shutdown() -> str:
    if config.IS_WINDOWS:
        _run(["shutdown", "/s", "/t", "15"])
        return "Shutting down in 15 seconds. Run 'shutdown /a' to abort."
    if config.IS_MAC:
        _later(lambda: subprocess.run(["osascript", "-e", 'tell application "System Events" to shut down']), 5)
    else:
        _later(lambda: subprocess.run(["systemctl", "poweroff"]), 5)
    return "Shutting down in 5 seconds."


@tool("restart", "Restart the computer. HIGH RISK: requires spoken confirmation.")
def restart() -> str:
    if config.IS_WINDOWS:
        _run(["shutdown", "/r", "/t", "15"])
        return "Restarting in 15 seconds. Run 'shutdown /a' to abort."
    if config.IS_MAC:
        _later(lambda: subprocess.run(["osascript", "-e", 'tell application "System Events" to restart']), 5)
    else:
        _later(lambda: subprocess.run(["systemctl", "reboot"]), 5)
    return "Restarting in 5 seconds."


# --------------------------------------------------------------------------- timers & reminders
_timers: dict[int, tuple[datetime, str, threading.Timer]] = {}
_timer_lock = threading.Lock()
_next_id = 1


def _schedule(due: datetime, message: str) -> int:
    global _next_id
    with _timer_lock:
        tid = _next_id
        _next_id += 1

    def fire():
        with _timer_lock:
            _timers.pop(tid, None)
        registry.notify(message)

    delay = max(0.0, (due - datetime.now()).total_seconds())
    t = threading.Timer(delay, fire)
    t.daemon = True
    with _timer_lock:
        _timers[tid] = (due, message, t)
    t.start()
    return tid


def _fmt_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = [f"{h} hour{'s' * (h != 1)}" if h else "", f"{m} minute{'s' * (m != 1)}" if m else "",
             f"{s} second{'s' * (s != 1)}" if s else ""]
    return ", ".join(p for p in parts if p) or "0 seconds"


@tool("set_timer", "Start a countdown timer. Jarvis announces it aloud when it finishes.",
      {"seconds": {"type": "integer", "minimum": 1, "description": "Duration in seconds"},
       "label": {"type": "string", "description": "Optional label, e.g. 'pasta'"}},
      ["seconds"])
def set_timer(seconds: int, label: str = "") -> str:
    seconds = int(seconds)
    due = datetime.now() + timedelta(seconds=seconds)
    what = f"Your {label} timer" if label else "Your timer"
    tid = _schedule(due, f"{config.USER_NAME.capitalize()}, {what[0].lower() + what[1:]} is done.")
    return f"Timer #{tid} set for {_fmt_duration(seconds)}{f' ({label})' if label else ''}, due at {due:%I:%M:%S %p}."


_UNITS = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600,
          "d": 86400, "day": 86400}


def parse_when(text: str, now: datetime | None = None) -> datetime:
    """Parse '5:30 pm', '17:30', 'in 10 minutes', 'tomorrow 9am', or an ISO datetime."""
    now = now or datetime.now()
    t = text.strip().lower().replace(".", "")
    try:
        return datetime.fromisoformat(text.strip())
    except ValueError:
        pass
    unit_re = r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d)\b"
    if re.fullmatch(rf"(in\s+)?({unit_re}[\s,]*(and\s+)?)+", t):
        total = 0.0
        for num, unit in re.findall(unit_re, t):
            u = unit if unit == "s" else unit.rstrip("s")
            total += float(num) * _UNITS[u]
        return now + timedelta(seconds=total)
    day_offset = 1 if "tomorrow" in t else 0
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", t)
    if not m:
        if "noon" in t:
            hour, minute = 12, 0
        elif "midnight" in t:
            hour, minute = 0, 0
        else:
            raise ValueError(f"Couldn't understand the time '{text}'.")
    else:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        ampm = m.group(3)
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        elif not ampm and ("evening" in t or "tonight" in t or "afternoon" in t) and hour < 12:
            hour += 12
    if hour > 23 or minute > 59:
        raise ValueError(f"Invalid time '{text}'.")
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=day_offset)
    if due <= now:
        due += timedelta(days=1)
    return due


@tool("set_reminder",
      "Set a reminder that Jarvis speaks aloud at a given time. 'time' can be like '5:30 pm', '17:30', "
      "'in 20 minutes', 'tomorrow 9am', or ISO 'YYYY-MM-DDTHH:MM'.",
      {"time": {"type": "string"}, "message": {"type": "string", "description": "What to remind about"}},
      ["time", "message"])
def set_reminder(time: str, message: str) -> str:
    due = parse_when(time)
    tid = _schedule(due, f"Reminder, {config.USER_NAME}: {message}")
    when = due.strftime("%I:%M %p").lstrip("0")
    day = "today" if due.date() == datetime.now().date() else due.strftime("%A %B %d")
    return f"Reminder #{tid} set for {when} {day}: {message}"


@tool("list_timers", "List pending timers and reminders.")
def list_timers() -> str:
    with _timer_lock:
        items = sorted(_timers.items(), key=lambda kv: kv[1][0])
    if not items:
        return "No timers or reminders pending."
    now = datetime.now()
    return "\n".join(f"#{tid}: {msg} — in {_fmt_duration((due - now).total_seconds())} ({due:%I:%M %p})"
                     for tid, (due, msg, _) in items)


@tool("cancel_timer", "Cancel a pending timer or reminder by its number.",
      {"id": {"type": "integer"}}, ["id"])
def cancel_timer(id: int) -> str:  # noqa: A002 - matches the schema
    with _timer_lock:
        item = _timers.pop(int(id), None)
    if not item:
        return f"No timer #{id}."
    item[2].cancel()
    return f"Cancelled #{id}."


# --------------------------------------------------------------------------- clipboard
@tool("get_clipboard", "Get the current text in the clipboard.")
def get_clipboard() -> str:
    import pyperclip
    text = pyperclip.paste()
    return text if text else "(clipboard is empty)"


@tool("set_clipboard", "Copy text to the clipboard.",
      {"text": {"type": "string"}}, ["text"])
def set_clipboard(text: str) -> str:
    import pyperclip
    pyperclip.copy(text)
    return f"Copied {len(text)} characters to the clipboard."
