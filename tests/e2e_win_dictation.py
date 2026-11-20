"""Windows end-to-end dictation test: the real tray app, the real dictation
daemon and model, a real keyboard press through Windows, and a real text box.

  1. Windows text-to-speech writes a known sentence to a WAV file; the
     daemon plays it as the microphone (ECHOWRITE_TEST_MIC — no mic in CI).
  2. The tray app starts with Dictation on and launches the daemon.
  3. A text box gets focus; Right Ctrl is held down via SendInput for as
     long as the clip plays, then released.
  4. The transcript must arrive in the text box (Ctrl+V from the daemon).

    .\\venv\\Scripts\\python tests\\e2e_win_dictation.py

Needs the Parakeet ONNX model (install.ps1 downloads it). Your settings are
backed up and restored.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
if sys.platform != "win32":
    print("skipped: Windows only")
    sys.exit(0)

import tkinter as tk                       # noqa: E402

import echowrite_win as w                  # noqa: E402

SENTENCE = "Please send the quarterly report to the finance team by Friday afternoon."
PY = ROOT / "venv" / "Scripts" / "python.exe"
SETTINGS = ROOT / "echowrite_settings.json"
LOG = Path.home() / ".echowrite_menubar.log"
MODEL = Path.home() / ".cache" / "echowrite" / "models" / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
VK_RCONTROL, SCAN_CTRL, KEYEVENTF_EXTENDEDKEY = 0xA3, 0x1D, 0x1


def words(t: str) -> list[str]:
    return re.findall(r"[a-z]+", t.lower())


def right_ctrl(up: bool) -> None:
    """A physical-looking Right Ctrl event (no EchoWrite mark on it)."""
    arr = (w.INPUT * 1)()
    arr[0].type = w.INPUT_KEYBOARD
    arr[0].u.ki = w.KEYBDINPUT(VK_RCONTROL, SCAN_CTRL,
                               KEYEVENTF_EXTENDEDKEY | (w.KEYEVENTF_KEYUP if up else 0), 0, 0)
    sent = w.user32.SendInput(1, arr, ctypes.sizeof(w.INPUT))
    if sent != 1:
        raise OSError(f"SendInput failed ({ctypes.get_last_error()})")


def log_since(offset: int) -> str:
    try:
        with open(LOG, "rb") as f:
            f.seek(offset)
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def main() -> int:
    if not (MODEL / "encoder.int8.onnx").exists():
        print(f"FAIL dictation model missing: {MODEL} (run install.ps1)")
        return 1

    # 1. the "microphone": Windows TTS -> WAV
    wav = Path(tempfile.gettempdir()) / "echowrite_e2e.wav"
    ps = ("Add-Type -AssemblyName System.Speech; "
          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('{SENTENCE}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, timeout=60)
    import soundfile as sf
    info = sf.info(str(wav))
    clip_s = info.frames / info.samplerate
    print(f"speech clip: {clip_s:.1f} s at {info.samplerate} Hz")

    # 2. the app, with Dictation on
    backup = SETTINGS.read_bytes() if SETTINGS.exists() else None
    saved = json.loads(backup) if backup else {}
    saved.update({"dictation": True, "open_window_on_launch": False, "dictation_sounds": False})
    saved.pop("dictation_shortcuts", None)        # the default: Right Ctrl
    SETTINGS.write_text(json.dumps(saved, indent=2))
    offset = LOG.stat().st_size if LOG.exists() else 0
    env = dict(os.environ, ECHOWRITE_TEST_MIC=str(wav), PYTHONUTF8="1", ECHOWRITE_PILL_CAPTURABLE="1")
    out_path = Path(tempfile.gettempdir()) / "echowrite_e2e_app.txt"
    out = open(out_path, "wb")
    app = subprocess.Popen([str(PY), str(ROOT / "echowrite_menubar.py")], cwd=str(ROOT), env=env,
                           stdout=out, stderr=subprocess.STDOUT)
    root = None
    try:
        t_end = time.time() + 240
        while "dictation ready" not in log_since(offset):
            if app.poll() is not None:
                print(f"FAIL the app exited with code {app.returncode}")
                print(out_path.read_text("utf-8", "replace")[-3000:])
                return 1
            if time.time() > t_end:
                print("FAIL dictation never became ready (240 s)")
                return 1
            time.sleep(0.5)
        print("dictation ready")

        # 3. a focused text box, then hold Right Ctrl while the clip plays
        root = tk.Tk()
        root.title("EchoWrite e2e target")
        root.geometry("700x200+100+100")
        root.attributes("-topmost", True)
        box = tk.Text(root)
        box.pack(fill="both", expand=True)

        def pump(seconds: float) -> None:
            end = time.time() + seconds
            while time.time() < end:
                root.update()
                time.sleep(0.01)

        pump(0.5)
        hwnd = w.user32.GetParent(root.winfo_id()) or root.winfo_id()
        w.user32.SetForegroundWindow(hwnd)
        root.focus_force()
        box.focus_set()
        pump(0.5)
        print("frontmost:", w.frontmost_app())

        right_ctrl(up=False)
        pump(1.5)
        w.user32.FindWindowW.restype = ctypes.c_void_p
        pill = w.user32.FindWindowW("EchoWritePill", None)
        pill_up = bool(pill) and bool(w.user32.IsWindowVisible(ctypes.c_void_p(pill)))
        if pill_up:
            from PIL import ImageGrab
            import ctypes.wintypes as wt
            r = wt.RECT()
            w.user32.GetWindowRect(ctypes.c_void_p(pill), ctypes.byref(r))
            shots = ROOT / "ui-shots-windows"
            shots.mkdir(exist_ok=True)
            ImageGrab.grab(bbox=(r.left, r.top, r.right, r.bottom), all_screens=True).save(shots / "pill-in-app.png")
        pump(max(0.0, clip_s + 0.8 - 1.5))
        right_ctrl(up=True)
        print(("PASS" if pill_up else "FAIL"), "recording pill shown while Right Ctrl is held", flush=True)

        # 4. the transcript lands in the box
        got, t_end = "", time.time() + 45
        while time.time() < t_end:
            pump(0.2)
            got = box.get("1.0", "end").strip()
            if got:
                pump(1.0)
                got = box.get("1.0", "end").strip()
                break
        want = words(SENTENCE)
        hit = sum(1 for x in want if x in set(words(got)))
        print(f"typed: {got!r}")
        ok = hit >= 0.8 * len(want) and pill_up
        print(("PASS" if ok else "FAIL"), f"dictated text arrived ({hit}/{len(want)} words)")
        return 0 if ok else 1
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:  # noqa: BLE001
                pass
        subprocess.run(["taskkill", "/PID", str(app.pid), "/T", "/F"], capture_output=True)
        if backup is None:
            SETTINGS.unlink(missing_ok=True)
        else:
            SETTINGS.write_bytes(backup)
        out.close()
        print("--- app console ---")
        print(out_path.read_text("utf-8", "replace")[-2000:])
        print("--- app log ---")
        print("\n".join(log_since(offset).splitlines()[-120:]))


if __name__ == "__main__":
    sys.exit(main())
