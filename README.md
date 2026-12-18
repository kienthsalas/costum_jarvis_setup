# JARVIS — voice-controlled AI assistant for your laptop

Say **"Hey Jarvis"** (or press **Ctrl+Alt+J**), speak a command, and Jarvis answers aloud and acts on your
computer: it opens apps, searches files, sets timers, controls volume, takes screenshots and more.
Claude (through the Anthropic API) decides what to do and which tools to use. Speech-to-text runs locally
with faster-whisper.

Runs on Windows, macOS and Linux (it detects the OS at runtime). Needs Python 3.10 or newer.

```
Hey Jarvis ─► chime ─► record until 1.5 s of silence ─► Whisper (en / tl)
   ─► Claude + tools (safety guard asks before risky actions) ─► spoken reply (edge-tts)
```

---

## 1. Installation

### What you need first
| Requirement | How to check | Where to get it |
|---|---|---|
| **Git** | `git --version` | <https://git-scm.com/downloads> |
| **Python 3.10 or newer** (tested on 3.14) | `python --version` | <https://www.python.org/downloads/>. On Windows, tick **"Add python.exe to PATH"** in the installer |
| **An Anthropic API key** | | See [Getting an API key](#getting-an-api-key) below |
| A microphone and speakers | | Only for voice mode. Text mode works without them |

On **Linux**, also install the audio libraries first:
```bash
sudo apt install portaudio19-dev libsndfile1 python3-venv python3-tk
```

### Step 1: Clone the repository
```bash
git clone https://github.com/kienthsalas/costum_jarvis_setup.git
cd costum_jarvis_setup
```

### Step 2: Create a virtual environment and install the packages

**Windows (PowerShell or Command Prompt)**
```powershell
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```
If PowerShell says "running scripts is disabled", run this once and then activate again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

**macOS / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

To install the exact package versions this project was tested with, use
`pip install -r requirements.lock.txt` instead of `requirements.txt`.

### Step 3: Create your `.env` file and add your API key
The repository does **not** contain any API key. You add your own in a local `.env` file:

```bash
copy .env.example .env        # Windows
cp .env.example .env          # macOS / Linux
```

Open `.env` and change this line:
```
ANTHROPIC_API_KEY=put your api key here
```
to your real key, for example `ANTHROPIC_API_KEY=sk-ant-...`. Jarvis will not start until a key is set.

> **Keep your key secret.** `.env` is listed in `.gitignore`, so git never uploads it. Never put a key
> in the code or in `.env.example`, and never commit `.env`.

### Step 4: Check the install (optional)
```bash
python -m tests.test_modules      # offline tests, should end with "ALL PASSED"
python main.py --text             # type a command such as: what time is it?
```

### Step 5: Run Jarvis
```bash
python main.py                    # voice mode: say "Hey Jarvis" or press Ctrl+Alt+J
```
On Windows you can also double-click `run_jarvis.bat`. It uses `.venv` automatically and restarts Jarvis if it crashes.
Remember to activate the virtual environment (Step 2) every time you open a new terminal.

### Updating to the latest version
```bash
git pull
pip install -r requirements.txt
```
Your `.env` is not touched by `git pull`. If `.env.example` gains new settings, copy them into your `.env`.

On the first run Jarvis downloads the Whisper model (about 145 MB for `base`) and the wake-word models
(a few MB). Later runs start offline, except for the Claude API calls and the edge-tts voice.

### Optional: use Claude Code instead
This is off by default. If the Claude Code CLI (`claude`) is installed and signed in, set `JARVIS_BACKEND=claude_code`. Jarvis then
runs `claude -p` with your Claude Code login, and usage counts against your Claude plan. Claude Code gets only
Jarvis's tools (through `mcp_server.py`), so the safety checks and spoken confirmations still apply. Replies
take about 5–8 seconds. To force a backend, set `JARVIS_BACKEND=claude_code` or `JARVIS_BACKEND=api`.

### Getting an API key
1. Sign in at <https://console.anthropic.com> (a Claude Console account; it is separate from a claude.ai subscription).
2. Add billing credit under **Plans & Billing**.
3. Under **API Keys**, choose **Create Key**, then copy it into `.env`.


## 2. Run

```bash
python main.py            # voice mode: "Hey Jarvis" or Ctrl+Alt+J
python main.py --text     # type commands instead (no microphone needed)
python main.py --text --quiet   # text mode without speaking aloud
python main.py -v         # verbose: shows each tool call
python main.py --no-ui    # voice mode without the overlay or tray icon
```

To quit, say **"Jarvis, go to sleep"**, press **Ctrl+C**, or choose **Quit** from the tray icon or the overlay's right-click menu.

**Interrupting:** while Jarvis is talking, say "Hey Jarvis" again or press the hotkey. He stops and listens.

**Overlay:** a small orb in the bottom-right corner. Dim blue means idle, pulsing cyan means listening, a
spinning ring means thinking, and a glow means speaking. Drag it to move it. Right-click it to pause
listening, open settings or logs, or quit. The tray icon has the same menu.

### Auto-start on login (optional)
```bash
python setup_autostart.py          # asks first, then installs
python setup_autostart.py --remove
```
On Windows this adds a hidden launcher to your Startup folder, on macOS a LaunchAgent, and on Linux an `~/.config/autostart` entry.

## 3. Example commands

| Say | What happens |
|---|---|
| "What's my battery?" / "What time is it?" | reads battery, CPU, RAM, disk, Wi-Fi, time and date |
| "Open Chrome" / "Open VS Code" / "Open file explorer" | launches the app (falls back to searching installed apps) |
| "Close Spotify" | closes the app |
| "Search YouTube for lo-fi music" / "Go to github.com" | opens a browser |
| "Find my resume" / "Find PDFs in Downloads" | searches files under your home folder |
| "Open the first one" | opens a file from the previous answer |
| "Create a file on my desktop called notes.txt saying buy milk" | writes the file |
| "Take a screenshot" | saves it to `~/Pictures/Jarvis` |
| "Set volume to 30" / "Mute" / "Brightness 70" | audio and screen controls |
| "Pause the music" / "Next song" | media keys |
| "Set a timer for 5 minutes" / "Remind me at 6 pm to call Mom" | speaks aloud when it's due |
| "Type hello world" / "Press control shift escape" | keyboard control |
| "Copy 'meeting at 3' to the clipboard" / "What's on my clipboard?" | clipboard |
| "Lock the screen" / "Put the computer to sleep" | power |
| "Shut down" / "Delete old_report.docx" | **asks for spoken confirmation first** |
| "Anong oras na?" / "Buksan mo ang Spotify" | Filipino works too, and he replies in kind |

## 4. Safety

- **High-risk actions** need a spoken "yes", "confirm" or "go ahead" (or "oo", "opo", "sige") within 10 seconds. Anything else, or silence, cancels. These are deleting or moving files, shutdown, restart, destructive shell commands (`rm`, `del`, `format`, `rmdir`, `reg`, `sudo`, `mkfs`, `chmod -R`, `taskkill`, `Remove-Item`, and so on), killing system processes, and force-killing apps.
- **System folders are off-limits** for writing, moving and deleting: `C:\Windows`, `C:\Program Files`, `C:\ProgramData`, `/System`, `/etc`, `/usr`, and others. These requests are refused outright, with no confirmation prompt. Paths are resolved first, so `..` tricks don't get around this.
- Deleted files go to the **Recycle Bin or Trash** when possible.
- `SAFE_MODE=true` in `.env` turns off `run_shell_command` completely.
- Every tool call is logged to `logs/actions.log` as one JSON line: timestamp, tool, args, risk, confirmed, result.
  General logs are in `logs/jarvis.log`.

## 5. Settings (`.env`)

| Key | Default | Notes |
|---|---|---|
| `ANTHROPIC_API_KEY` | `put your api key here` | required: your Anthropic API key (Jarvis won't start without it) |
| `JARVIS_BACKEND` | `api` | `api` uses the key above; `claude_code` uses your Claude Code login instead; `auto` picks the key if set |
| `CLAUDE_MODEL` | `claude-sonnet-5-5` | any Claude model ID |
| `JARVIS_EFFORT` | `low` | `low` gives the fastest replies; `medium` or `high` think more |
| `WHISPER_MODEL` | `base` | `small` is noticeably better for Filipino and Taglish but slower |
| `WHISPER_LANGUAGE` | `auto` | `auto` detects English or Filipino; `en` or `tl` forces one |
| `WHISPER_DEVICE` | `auto` | uses the GPU (CUDA) if available, otherwise the CPU |
| `TTS_VOICE` | `en-GB-RyanNeural` | list voices with `edge-tts --list-voices` |
| `WAKE_WORD_THRESHOLD` | `0.3` | raise it (0.6–0.7) if Jarvis wakes by accident; lower it if he misses you |
| `HOTKEY` | `ctrl+alt+j` | push-to-talk |
| `FOLLOW_UP_SECONDS` | `8` | after answering, Jarvis listens this long for a reply without the wake word (0 = off) |
| `SAFE_MODE` | `false` | blocks shell commands |
| `SHOW_OVERLAY` / `SHOW_TRAY` | `true` | UI toggles |
| `USER_NAME` | `sir` | how Jarvis addresses you |
| `SILENCE_SECONDS` | `1.5` | how much silence ends a command |

Server-side refusal fallback is on by default. Set `JARVIS_FALLBACKS=false` if your account rejects it.

## 6. Troubleshooting

**Nothing happens when I speak**
- Check the microphone: run `python -m tests.test_audio`. Step 4 should show an `rms` above about 100 while you talk.
- Windows: Settings → Privacy & security → Microphone → allow desktop apps to use the microphone.
- macOS: System Settings → Privacy & Security → Microphone → enable your terminal (or Python).
- Use the hotkey to check whether the problem is the wake word or the microphone. If only the wake word fails, lower `WAKE_WORD_THRESHOLD`.

**PyAudio won't install on Windows.** Jarvis doesn't use PyAudio. It uses `sounddevice`, which ships prebuilt wheels. If some other tool needs PyAudio, `pip install pipwin && pipwin install pyaudio` or a wheel from the PyAudio releases usually works.

**`pygame` fails to build.** This project uses `pygame-ce`, a drop-in replacement with wheels for new Python versions. If you installed plain `pygame` by hand, uninstall it.

**macOS: typing, keys or screenshots do nothing.** Grant your terminal or IDE these permissions:
System Settings → Privacy & Security → **Accessibility** (for pyautogui and the hotkey), **Input Monitoring** (for the hotkey) and **Screen Recording** (for screenshots).

**Linux.** The global hotkey needs an X11 session (pynput). On Wayland, use the wake word instead. Volume needs `pactl` or `amixer`, and media keys work best with `playerctl`. Install `libportaudio2` if `sounddevice` can't find PortAudio.

**Wi-Fi network name shows as hidden (Windows 11).** Windows only reveals the SSID to apps when Location services are on (Settings → Privacy & security → Location).

**"No API key: open .env and replace 'put your api key here'..."** You haven't added your key yet, or `.env` is missing. Do Step 3 of the installation.

**`git clone` fails with "mismatched algorithms" or "object format".** This repository uses Git's SHA-256 format. Update Git to 2.42 or newer (`git --version`), then clone again.

**"I'm having trouble reaching my servers."** Check your internet connection and API key, then look in `logs/jarvis.log` for the exact error. Jarvis keeps running.

**No voice, or a robotic voice.** edge-tts needs internet. When offline, Jarvis falls back to the system voice (pyttsx3).

**Slow transcription.** Keep `WHISPER_MODEL=base` on CPU, or install the CUDA libraries for an NVIDIA GPU.

## 7. Adding a new tool

1. Write a function in any `tools/*.py` module and decorate it:

```python
from tools.registry import tool

@tool("get_weather", "Get the current weather for a city.",
      {"city": {"type": "string", "description": "City name"}}, ["city"])
def get_weather(city: str) -> str:
    ...
    return f"It's 31 degrees and sunny in {city}."
```

2. If it's a new module, import it in `_load_all()` in `tools/registry.py`.
3. If it's risky, add its name to `ALWAYS_HIGH` in `safety/guard.py`. If it writes files, add it to `WRITE_TOOLS`.

That's all. Claude sees the description and schema and decides when to call the tool. Return a short string; anything over 3000 characters is truncated.

## 8. Project layout

```
main.py              entry point: voice loop, text mode, greeting, shutdown
config.py            settings from .env
audio/               wakeword.py (openWakeWord + hotkey), stt.py (mic, VAD, faster-whisper), tts.py (edge-tts / pyttsx3)
brain/               claude_client.py (API tool-use loop), claude_code_client.py (optional Claude Code backend), memory.py (last 20 exchanges), personality.py (system prompt)
tools/               registry.py (schemas + dispatcher), bridge.py (local bridge for Claude Code) and the tool modules
mcp_server.py        exposes Jarvis's tools to Claude Code (only for JARVIS_BACKEND=claude_code)
run_jarvis.bat       Windows launcher (uses .venv, restarts after a crash)
.env.example         settings template; copy it to .env and add your key
safety/guard.py      risk rules, confirmation, actions.log
ui/                  overlay.py (orb + tray), state.py (status bus)
setup_autostart.py   optional start-on-login
tests/               test_modules (offline), test_audio, test_wire, e2e_mock
```

## 9. Tests

```bash
python -m tests.test_modules   # safety rules, tools, dispatcher, parsers (offline, no sound)
python -m tests.test_audio     # speaks, transcribes samples, checks wake word and microphone
python -m tests.test_wire      # checks the real SDK request format against a local fake server
python -m tests.e2e_mock       # full text-mode run with a scripted Claude stand-in (type commands)
```
