"""Windows dictation pill + app icon (stage 3b): the real layered window on
the real desktop. Screenshots of each state go to --out (CI artifact).

    .\\venv\\Scripts\\python tests\\test_win_pill.py --out pill-shots
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
if sys.platform != "win32":
    print("skipped: Windows only")
    sys.exit(0)
os.environ["ECHOWRITE_PILL_CAPTURABLE"] = "1"     # let ImageGrab see it

import echowrite_pill_win as pw            # noqa: E402
import echowrite_win as w                  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL"), name, detail, flush=True)


ap = argparse.ArgumentParser()
ap.add_argument("--out", default="pill-shots")
out = Path(ap.parse_args().out)
out.mkdir(parents=True, exist_ok=True)

from PIL import ImageGrab                  # noqa: E402

fg_before = w.user32.GetForegroundWindow()
pill = pw.WinPill()
check("pill window created", bool(pill.hwnd))
GWL_EXSTYLE = -20
w.user32.GetWindowLongW.restype = ctypes.c_long
ex = w.user32.GetWindowLongW(pill.hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
need = pw.WS_EX_LAYERED | pw.WS_EX_TOPMOST | pw.WS_EX_TRANSPARENT | pw.WS_EX_NOACTIVATE | pw.WS_EX_TOOLWINDOW
check("click-through, never activates, topmost, not in the taskbar", ex & need == need, hex(ex))
check("hidden until dictation starts", not pill.visible)


def grab(name: str) -> None:
    x, y = pill._pos
    ImageGrab.grab(bbox=(x - 20, y - 20, x + pill.renderer.W + 20, y + pill.renderer.H + 20),
                   all_screens=True).save(out / f"{name}.png")


pill.set_state("listening")
for i in range(40):
    pill.level(0.02 + 0.05 * abs(((i % 10) - 5) / 5))
    time.sleep(0.02)
check("listening: pill shown", pill.visible)
check("animating (~60 fps)", pill.frames > 20, f"{pill.frames} frames in 0.8 s")
check("didn't take focus", w.user32.GetForegroundWindow() == fg_before)
grab("1-listening")
pill.set_state("locked")
time.sleep(0.6)
grab("2-hands-free")
pill.set_state("transcribing")
time.sleep(0.6)
grab("3-transcribing")
pill.flash("\u2713  12 words \u00b7 0.7s", 0.9)
time.sleep(0.5)
grab("4-pasted")
pill.set_state("idle")
time.sleep(1.6)
check("hides again when idle", not pill.visible)

# app icon
ico = w.ensure_icon()
check("app icon (.ico) made from the Mac icon", os.path.getsize(ico) > 10_000, ico)
w.app_icon_image(256).save(out / "app-icon-256.png")
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
