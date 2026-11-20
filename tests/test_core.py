"""Cross-platform tests (macOS + Windows): the recorder's helpers, the
library, voiceprints, and — with ECHOWRITE_E2E=1 — a real transcription of a
generated recording with Whisper tiny (downloads ~75 MB once).

    ./venv/bin/python tests/test_core.py            (macOS)
    .\\venv\\Scripts\\python tests\\test_core.py        (Windows)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for stream in (sys.stdout, sys.stderr):             # Windows consoles: print "→" safely
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

import numpy as np                                    # noqa: E402
import soundfile as sf                                # noqa: E402

import record_meeting as rm                           # noqa: E402
import echowrite_library as lib                       # noqa: E402
import echowrite_voices as voices                     # noqa: E402

ok = True


def check(name: str, cond: bool, detail: str = "") -> None:
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL"), name, detail)


print(f"platform: {sys.platform} | default engine: {rm.DEFAULT_ENGINE}")

# --- recorder helpers --------------------------------------------------------
start = datetime(2026, 11, 13, 10, 0, 0)
check("timestamp < 1h", rm._fmt_stamp(start, 75) == "10:01:15 / 01:15", rm._fmt_stamp(start, 75))
check("timestamp > 1h", rm._fmt_stamp(start, 3725) == "11:02:05 / 1:02:05", rm._fmt_stamp(start, 3725))
check("platform engine", rm.DEFAULT_ENGINE == ("parakeet" if (sys.platform == "darwin" and
                                                               __import__("platform").machine() == "arm64") else "whisper"))
check("system sentinels", rm.is_system_sentinel("macOS system audio") and rm.is_system_sentinel("Windows system audio")
      and not rm.is_system_sentinel("USB Audio Device")
      and rm.NATIVE_SYSTEM_NAME == ("Windows system audio" if sys.platform == "win32" else "macOS system audio"))

d = Path(tempfile.mkdtemp())
wav = d / "Standup.v1.wav"
check("sidecars keep dotted stems", rm.notes_path_for(wav).name == "Standup.v1.notes.txt")
rm.write_text_atomic(d / "t.txt", "héllo → ok")
check("atomic utf-8 write", (d / "t.txt").read_text(encoding="utf-8") == "héllo → ok")

(d / "recordings").mkdir()
(d / "meetcap_settings.json").write_text("{}")
(d / "echowrite_voices.json").write_text('{"keep": 1}')
(d / "meetcap_voices.json").write_text("{}")
moved = rm.migrate_from_meetcap(d)
check("meetcap migration", (d / "echowrite_settings.json").exists() and "meetcap_settings.json" in moved
      and (d / "echowrite_voices.json").read_text() == '{"keep": 1}')

# --- library + voices (stdlib side of the app) -------------------------------
rec = d / "recs"
rec.mkdir()
sf.write(str(rec / "meeting_20261113_100000.wav"), np.zeros((48000 * 2, 2), np.float32), 48000, subtype="PCM_16")
(rec / "meeting_20261113_100000.transcript.txt").write_text(
    "# 2026-11-13 10:00:00\n[10:00:00 / 00:00] ME: hello\n[10:00:01 / 00:01] OTHERS(Nadia): hi there\n", encoding="utf-8")
items = lib.Library(rec).scan()
check("library pairs wav + transcript", len(items) == 1 and items[0]["transcriptPath"] and abs((items[0]["duration"] or 0) - 2.0) < 0.01,
      f"{len(items)} item(s), {items[0]['duration'] if items else None}s")
(rec / "broken.wav").write_bytes(b"RIFF\x00\x00\x00\x00WAVEfmt ")
check("damaged wav doesn't break the library", len(lib.Library(rec).scan()) >= 1)
v = voices.Voices(d / "v.json")
v.add("Nadia", [1.0, 0.0], 20, "m1")
v.add("Nadia", [0.0, 1.0], 20, "m2")
v.remove_source("Nadia", "m2")
check("voiceprint remove_source", json.loads((d / "v.json").read_text())["voices"]["Nadia"]["meetings"] == 1)
try:
    voices.check_name("Speaker 2")
    check("reserved voice names rejected", False)
except ValueError:
    check("reserved voice names rejected", True)

# --- Windows loopback reader -------------------------------------------------
if sys.platform == "win32":
    got = []
    s = rm.WindowsLoopbackStream(lambda data, n, t, st: got.append(n))
    with s:
        time.sleep(1.5)
    # CI machines have no speakers: an error is fine, a hang or crash isn't.
    check("WASAPI loopback reader starts and stops cleanly",
          s._thread is not None and not s._thread.is_alive(),
          f"frames={sum(got)} error={s.error!r}")

# --- end to end: transcribe a generated recording ----------------------------
if os.environ.get("ECHOWRITE_E2E") == "1":
    w = d / "meeting_20261113_101500.wav"
    t = np.arange(48000 * 3) / 48000
    stereo = np.stack([0.1 * np.sin(2 * np.pi * 220 * t), 0.1 * np.sin(2 * np.pi * 330 * t)], axis=1).astype(np.float32)
    sf.write(str(w), stereo, 48000, subtype="PCM_16")
    r = subprocess.run([sys.executable, str(ROOT / "record_meeting.py"), "--transcribe-only", str(w),
                        "--engine", "whisper", "--model", "tiny", "--no-voices"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                       env=dict(os.environ, PYTHONUTF8="1"))
    out = w.with_name(w.stem + ".transcript.txt")
    head = out.read_text(encoding="utf-8").splitlines()[:1] if out.exists() else []
    check("transcribe-only end to end (whisper tiny)", r.returncode == 0 and head == ["# 2026-11-13 10:15:00"],
          f"rc={r.returncode} head={head} {r.stderr[-400:] if r.returncode else ''}")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
