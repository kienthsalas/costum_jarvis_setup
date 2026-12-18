"""File search, open, create, read, delete and move."""
from __future__ import annotations

import fnmatch
import os
import shutil
import subprocess
import time
from pathlib import Path

import config
from tools.registry import tool

SKIP_DIRS = {
    "node_modules", ".git", "__pycache__", ".venv", "venv", "AppData", "Library", ".cache",
    ".gradle", ".m2", ".nuget", ".npm", ".cargo", ".rustup", "site-packages", "$Recycle.Bin",
    ".Trash", ".local", "Application Data", "proc", ".android", ".vscode", ".cursor",
}
SEARCH_TIME_LIMIT = 12.0


def _expand(path: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(path.strip().strip('"')))).resolve()


def open_path(path: str | Path) -> None:
    p = str(path)
    if config.IS_WINDOWS:
        os.startfile(p)  # type: ignore[attr-defined]
    elif config.IS_MAC:
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@tool("search_files",
      "Find files or folders by name (case-insensitive, partial match or * wildcards) under the home "
      "directory or a given folder. Returns up to 20 matches, most recently modified first.",
      {"query": {"type": "string", "description": "Part of the file name, e.g. 'resume' or '*.pdf'"},
       "folder": {"type": "string", "description": "Optional folder to search in (default: home directory)"}},
      ["query"])
def search_files(query: str, folder: str | None = None) -> str:
    root = _expand(folder) if folder else Path.home()
    if not root.exists():
        return f"Folder not found: {root}"
    q = query.lower().strip()
    pattern = q if any(c in q for c in "*?[") else None
    matches: list[tuple[float, str]] = []
    start = time.time()
    timed_out = False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in dirnames + filenames:
            n = name.lower()
            if (pattern and fnmatch.fnmatch(n, pattern)) or (not pattern and q in n):
                full = os.path.join(dirpath, name)
                try:
                    matches.append((os.path.getmtime(full), full))
                except OSError:
                    pass
        if time.time() - start > SEARCH_TIME_LIMIT:
            timed_out = True
            break
    if not matches:
        return f"No files matching '{query}' under {root}." + (" (search timed out)" if timed_out else "")
    matches.sort(reverse=True)
    lines = [m[1] for m in matches[:20]]
    extra = f"\n({len(matches)} matches total, showing 20)" if len(matches) > 20 else ""
    if timed_out:
        extra += "\n(search stopped early after the time limit)"
    return "\n".join(lines) + extra


@tool("open_file", "Open a file or folder with its default application.",
      {"path": {"type": "string", "description": "Full path to the file or folder"}}, ["path"])
def open_file(path: str) -> str:
    p = _expand(path)
    if not p.exists():
        return f"Not found: {p}"
    open_path(p)
    return f"Opened {p}."


@tool("create_file",
      "Create (or overwrite) a text file with the given content. Relative paths go to the Desktop.",
      {"path": {"type": "string", "description": "File path, e.g. ~/Desktop/notes.txt"},
       "content": {"type": "string", "description": "Text content to write"}},
      ["path", "content"])
def create_file(path: str, content: str) -> str:
    p = Path(os.path.expandvars(os.path.expanduser(path.strip().strip('"'))))
    if not p.is_absolute():
        p = Path.home() / "Desktop" / p
    p = p.resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    existed = p.exists()
    p.write_text(content, encoding="utf-8")
    return f"{'Overwrote' if existed else 'Created'} {p} ({len(content)} characters)."


@tool("read_file", "Read a text file and return its contents (truncated if long).",
      {"path": {"type": "string", "description": "Full path to the file"}}, ["path"])
def read_file(path: str) -> str:
    p = _expand(path)
    if not p.is_file():
        return f"Not a file: {p}"
    if p.stat().st_size > 5_000_000:
        return f"{p} is too large to read ({p.stat().st_size // 1_000_000} MB)."
    return p.read_text(encoding="utf-8", errors="replace")


@tool("delete_path",
      "Delete a file or folder (moves it to the Recycle Bin/Trash when possible). HIGH RISK: the user "
      "is asked to confirm by voice.",
      {"path": {"type": "string", "description": "Full path to delete"}}, ["path"])
def delete_path(path: str) -> str:
    p = _expand(path)
    if not p.exists():
        return f"Not found: {p}"
    try:
        from send2trash import send2trash
        send2trash(str(p))
        return f"Moved {p} to the trash."
    except ImportError:
        pass
    if p.is_dir():
        shutil.rmtree(p)
    else:
        p.unlink()
    return f"Deleted {p}."


@tool("move_path", "Move or rename a file or folder. HIGH RISK: the user is asked to confirm by voice.",
      {"source": {"type": "string", "description": "Existing path"},
       "destination": {"type": "string", "description": "New path or target folder"}},
      ["source", "destination"])
def move_path(source: str, destination: str) -> str:
    s, d = _expand(source), _expand(destination)
    if not s.exists():
        return f"Not found: {s}"
    result = shutil.move(str(s), str(d))
    return f"Moved {s} to {result}."
