"""Audio checks: python -m tests.test_audio  (plays sound; downloads models on first run)."""
import asyncio
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np


def synth(text, voice):
    import edge_tts
    import soundfile as sf
    from scipy.signal import resample_poly
    path = Path(tempfile.gettempdir()) / f"jarvis_sample_{voice}.mp3"
    for attempt in range(3):
        try:
            asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, voice).save(str(path)), 20))
            break
        except Exception as e:
            print(f"   (edge-tts retry: {type(e).__name__})")
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    data = data.mean(axis=1)
    from math import gcd
    g = gcd(16000, sr)
    return resample_poly(data, 16000 // g, sr // g).astype(np.float32)


print("1) TTS: speaking via edge-tts...")
from audio.tts import Speaker, play_chime
sp = Speaker()
if "--skip-tts" not in sys.argv:
    t0 = time.time()
    sp.say_and_wait("Good evening, sir. Audio systems check complete.")
    print(f"   spoke in {time.time() - t0:.1f}s")
    play_chime("listen")

print("2) STT: transcribing synthetic samples...")
from audio.stt import Transcriber
tr = Transcriber()
t0 = time.time(); tr.preload(); print(f"   model loaded in {time.time() - t0:.1f}s")
for text, voice in [("What's my battery level?", "en-US-GuyNeural"),
                    ("Buksan mo ang Chrome, please.", "fil-PH-AngeloNeural")]:
    audio = synth(text, voice)
    t0 = time.time()
    out, lang = tr.transcribe(audio)
    print(f"   [{lang}] {out!r}  (expected {text!r}, {time.time() - t0:.1f}s)")

print("3) Wake word: feeding a synthetic 'Hey Jarvis'...")
from audio.wakeword import WakeWordDetector
ww = WakeWordDetector()
audio = synth("Hey Jarvis!", "en-GB-RyanNeural")
pcm = (np.concatenate([np.zeros(16000), audio, np.zeros(16000)]) * 32767).astype(np.int16)
fired = any(ww.process(pcm[i:i + 480]) for i in range(0, len(pcm), 480))
ww.reset()
silence = np.zeros(16000 * 2, dtype=np.int16)
false = any(ww.process(silence[i:i + 480]) for i in range(0, len(silence), 480))
print(f"   detected={fired}, false positive on silence={false}")

print("4) Microphone: 1 second level check...")
from audio.stt import Microphone
try:
    mic = Microphone(); mic.start(); time.sleep(1.0)
    mic.stop()
    frames = []
    while (f := mic.read(0.1)) is not None:
        frames.append(f)
    a = np.concatenate(frames)
    print(f"   captured {len(a) / 16000:.2f}s, rms={np.sqrt(np.mean(a.astype(float) ** 2)):.0f}")
except Exception as e:
    print(f"   microphone unavailable: {e}")
print("done")
