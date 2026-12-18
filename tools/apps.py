"""Open and close applications."""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
from pathlib import Path

import psutil

import config
from safety.guard import PROTECTED_PROCESSES
from tools.registry import tool

# Common names -> launch target, per OS.
WINDOWS_APPS = {
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge",
    "firefox": "firefox", "brave": "brave",
    "vs code": "code", "vscode": "code", "visual studio code": "code", "code": "code",
    "spotify": "spotify:", "file explorer": "explorer", "explorer": "explorer", "files": "explorer",
    "notepad": "notepad", "calculator": "calc", "calc": "calc", "paint": "mspaint",
    "terminal": "wt", "windows terminal": "wt", "command prompt": "cmd", "cmd": "cmd",
    "powershell": "powershell", "task manager": "taskmgr", "settings": "ms-settings:",
    "control panel": "control", "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
    "outlook": "outlook", "teams": "msteams:", "discord": "discord:", "camera": "microsoft.windows.camera:",
    "photos": "ms-photos:", "store": "ms-windows-store:", "microsoft store": "ms-windows-store:",
    "snipping tool": "snippingtool", "clock": "ms-clock:", "mail": "outlookmail:",
}
MAC_APPS = {
    "chrome": "Google Chrome", "google chrome": "Google Chrome", "safari": "Safari",
    "firefox": "Firefox", "edge": "Microsoft Edge", "brave": "Brave Browser",
    "vs code": "Visual Studio Code", "vscode": "Visual Studio Code", "code": "Visual Studio Code",
    "spotify": "Spotify", "file explorer": "Finder", "finder": "Finder", "files": "Finder",
    "terminal": "Terminal", "calculator": "Calculator", "notes": "Notes", "mail": "Mail",
    "settings": "System Settings", "system settings": "System Settings", "music": "Music",
    "messages": "Messages", "calendar": "Calendar", "photos": "Photos", "word": "Microsoft Word",
    "excel": "Microsoft Excel", "powerpoint": "Microsoft PowerPoint", "discord": "Discord",
    "slack": "Slack", "zoom": "zoom.us", "textedit": "TextEdit", "activity monitor": "Activity Monitor",
}
LINUX_APPS = {
    "chrome": ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"],
    "google chrome": ["google-chrome", "google-chrome-stable", "chromium"],
    "firefox": ["firefox"], "brave": ["brave-browser", "brave"],
    "vs code": ["code", "codium"], "vscode": ["code", "codium"], "code": ["code", "codium"],
    "spotify": ["spotify"], "file explorer": ["nautilus", "dolphin", "thunar", "nemo", "pcmanfm", "xdg-open ~"],
    "files": ["nautilus", "dolphin", "thunar", "nemo"], "terminal": ["gnome-terminal", "konsole", "xfce4-terminal", "x-terminal-emulator"],
    "calculator": ["gnome-calculator", "kcalc", "galculator"], "settings": ["gnome-control-center", "systemsettings"],
    "text editor": ["gedit", "gnome-text-editor", "kate", "mousepad"], "discord": ["discord"], "slack": ["slack"],
}

# Common names -> process names (for closing).
PROCESS_ALIASES = {
    "chrome": ["chrome", "google chrome", "chromium"], "google chrome": ["chrome", "google chrome"],
    "edge": ["msedge", "microsoft edge"], "firefox": ["firefox"], "brave": ["brave"],
    "vs code": ["code", "visual studio code"], "vscode": ["code", "visual studio code"],
    "code": ["code", "visual studio code"], "spotify": ["spotify"], "notepad": ["notepad"],
    "calculator": ["calculatorapp", "calculator", "gnome-calculator"], "discord": ["discord"],
    "word": ["winword", "microsoft word"], "excel": ["excel", "microsoft excel"],
    "powerpoint": ["powerpnt", "microsoft powerpoint"], "teams": ["ms-teams", "teams"],
    "outlook": ["outlook", "olk"], "slack": ["slack"], "zoom": ["zoom"], "terminal": ["windowsterminal", "terminal"],
}


def _popen(args, **kw) -> None:
    kw.setdefault("stdout", subprocess.DEVNULL)
    kw.setdefault("stderr", subprocess.DEVNULL)
    if config.IS_WINDOWS:
        kw.setdefault("creationflags", subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008)  # DETACHED_PROCESS
    else:
        kw.setdefault("start_new_session", True)
    subprocess.Popen(args, **kw)


def _windows_start(target: str) -> bool:
    try:
        os.startfile(target)  # type: ignore[attr-defined]
        return True
    except OSError:
        pass
    # `start` resolves App Paths registrations (chrome, winword, ...).
    r = subprocess.run(["cmd", "/c", "start", "", target], capture_output=True, text=True, timeout=10)
    return r.returncode == 0 and not r.stderr.strip()


def _windows_search(name: str) -> str | None:
    """Look through the Start Menu and installed Store apps."""
    want = name.lower()
    dirs = [os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs")]
    best = None
    for d in dirs:
        for lnk in glob.glob(os.path.join(d, "**", "*.lnk"), recursive=True):
            stem = Path(lnk).stem.lower()
            if stem == want:
                os.startfile(lnk)  # type: ignore[attr-defined]
                return Path(lnk).stem
            if want in stem and "uninstall" not in stem and (best is None or len(stem) < len(Path(best).stem)):
                best = lnk
    if best:
        os.startfile(best)  # type: ignore[attr-defined]
        return Path(best).stem
    # Store / UWP apps
    ps = ("Get-StartApps | Where-Object { $_.Name -like '*" + name.replace("'", "''") +
          "*' } | Select-Object -First 1 | ForEach-Object { $_.Name + '|' + $_.AppID }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=20)
    line = r.stdout.strip()
    if "|" in line:
        app_name, app_id = line.split("|", 1)
        _popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
        return app_name
    return None


@tool("open_app",
      "Open an application by its common name, e.g. 'chrome', 'vs code', 'spotify', 'file explorer', "
      "'notepad', 'calculator'. Falls back to searching installed apps.",
      {"name": {"type": "string", "description": "Common name of the app"}}, ["name"])
def open_app(name: str) -> str:
    key = name.lower().strip()
    if config.IS_WINDOWS:
        target = WINDOWS_APPS.get(key)
        if target and _windows_start(target):
            return f"Opened {name}."
        found = _windows_search(name)
        if found:
            return f"Opened {found}."
        if _windows_start(key):
            return f"Opened {name}."
        return f"Could not find an app called '{name}'."
    if config.IS_MAC:
        target = MAC_APPS.get(key, name)
        r = subprocess.run(["open", "-a", target], capture_output=True, text=True)
        if r.returncode == 0:
            return f"Opened {target}."
        r = subprocess.run(["open", "-a", name.title()], capture_output=True, text=True)
        if r.returncode == 0:
            return f"Opened {name.title()}."
        return f"Could not find an app called '{name}': {r.stderr.strip()}"
    # Linux
    for cand in LINUX_APPS.get(key, []) + [key, key.replace(" ", "-"), key.replace(" ", "")]:
        parts = cand.split()
        if shutil.which(parts[0]):
            _popen([os.path.expanduser(p) for p in parts])
            return f"Opened {name}."
    if shutil.which("gtk-launch"):
        for desktop_dir in ["/usr/share/applications", os.path.expanduser("~/.local/share/applications")]:
            for f in glob.glob(os.path.join(desktop_dir, "*.desktop")):
                if key.replace(" ", "") in Path(f).stem.lower().replace("-", "").replace(" ", ""):
                    _popen(["gtk-launch", Path(f).stem])
                    return f"Opened {Path(f).stem}."
    return f"Could not find an app called '{name}'."


@tool("close_app",
      "Close a running application by name (e.g. 'chrome', 'spotify'). Closes gracefully; set force=true to kill.",
      {"name": {"type": "string", "description": "Common app or process name"},
       "force": {"type": "boolean", "description": "Kill instead of asking it to close", "default": False}},
      ["name"])
def close_app(name: str, force: bool = False) -> str:
    key = name.lower().strip().removesuffix(".exe")
    targets = PROCESS_ALIASES.get(key, [key])
    protected = {p.removesuffix(".exe") for p in PROTECTED_PROCESSES}
    matched: list[psutil.Process] = []
    for proc in psutil.process_iter(["name", "pid"]):
        pname = (proc.info.get("name") or "").lower().removesuffix(".exe")
        if not pname or proc.pid == os.getpid():
            continue
        if any(pname == t or pname.startswith(t) for t in targets):
            if pname in protected and key not in protected:
                continue
            matched.append(proc)
    if not matched:
        return f"No running process matching '{name}'."
    for p in matched:
        try:
            p.kill() if force else p.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    gone, alive = psutil.wait_procs(matched, timeout=3)
    msg = f"Closed {name} ({len(gone)} process{'es' if len(gone) != 1 else ''})."
    if alive:
        msg += f" {len(alive)} process(es) did not exit; use force to kill them."
    return msg
