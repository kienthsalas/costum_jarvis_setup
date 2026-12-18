"""Optionally start Jarvis automatically when you log in.

    python setup_autostart.py           # asks before installing
    python setup_autostart.py --remove  # uninstall
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
MAIN = BASE / "main.py"


def venv_python(windowed: bool = False) -> Path:
    if os.name == "nt":
        exe = BASE / ".venv" / "Scripts" / ("pythonw.exe" if windowed else "python.exe")
    else:
        exe = BASE / ".venv" / "bin" / "python"
    return exe if exe.exists() else Path(sys.executable)


def target_path() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Jarvis.vbs"
    if sys.platform == "darwin":
        return Path.home() / "Library/LaunchAgents/com.jarvis.assistant.plist"
    return Path.home() / ".config/autostart/jarvis.desktop"


def install() -> Path:
    path = target_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        # A .vbs launcher starts pythonw without a console window.
        path.write_text(
            'Set sh = CreateObject("WScript.Shell")\r\n'
            f'sh.CurrentDirectory = "{BASE}"\r\n'
            f'sh.Run """{venv_python(True)}"" ""{MAIN}""", 0, False\r\n',
            encoding="utf-8",
        )
    elif sys.platform == "darwin":
        path.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jarvis.assistant</string>
  <key>ProgramArguments</key><array><string>{venv_python()}</string><string>{MAIN}</string></array>
  <key>WorkingDirectory</key><string>{BASE}</string>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>{BASE}/logs/autostart.log</string>
  <key>StandardErrorPath</key><string>{BASE}/logs/autostart.log</string>
</dict></plist>
""", encoding="utf-8")
        subprocess.run(["launchctl", "load", str(path)], check=False)
    else:
        path.write_text(f"""[Desktop Entry]
Type=Application
Name=Jarvis
Exec={venv_python()} {MAIN}
Path={BASE}
X-GNOME-Autostart-enabled=true
""", encoding="utf-8")
    return path


def remove() -> None:
    path = target_path()
    if sys.platform == "darwin" and path.exists():
        subprocess.run(["launchctl", "unload", str(path)], check=False)
    if path.exists():
        path.unlink()
        print(f"Removed {path}")
    else:
        print("Auto-start is not installed.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--yes", action="store_true", help="install without asking")
    args = ap.parse_args()
    if args.remove:
        remove()
        return
    if not args.yes:
        answer = input(f"Start Jarvis automatically when you log in? This writes {target_path()} [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("Not installed.")
            return
    print(f"Installed: {install()}")


if __name__ == "__main__":
    main()
