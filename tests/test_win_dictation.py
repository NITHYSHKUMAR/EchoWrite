"""Windows dictation tests (stage 2): shortcut logic with Windows key codes,
the low-level keyboard hook, clipboard save / paste / restore.

    .\\venv\\Scripts\\python tests\\test_win_dictation.py
"""

from __future__ import annotations

import ctypes
import queue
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

import echowrite_dictate as d      # noqa: E402
import echowrite_win as w          # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL"), name, detail)


LCTRL, RCTRL, LALT, RALT, LSHIFT = 0xA2, 0xA3, 0xA4, 0xA5, 0xA0
V, C, SPACE, F5, A_KEY = 0x56, 0x43, 0x20, 0x74, 0x41

check("default shortcut is Right Ctrl", d.Shortcut.default().label() == "Right Ctrl", d.Shortcut.default().label())
check("labels", d.parse_shortcuts("163;164,32").__len__() == 2
      and [s.label() for s in d.parse_shortcuts("163;164,32")] == ["Right Ctrl", "Left Alt + Space"])
check("A alone rejected", d.Shortcut([], A_KEY).valid() is not None)
check("F5 alone allowed", d.Shortcut([], F5).valid() is None)


def run(spec, seq):
    q = queue.Queue()
    m = d.ShortcutMatcher(q, lambda: False, d.parse_shortcuts(spec))
    out = []
    for kind, code, down in seq:
        out.append(m.handle_modifier(code, down) if kind == "m" else m.handle_key(code, down, False))
    kinds = []
    while not q.empty():
        kinds.append(q.get()[0])
    return kinds, out


cases = [
    ("Right Ctrl hold", "163", [("m", RCTRL, True), ("m", RCTRL, False)], ["fn_down", "fn_up"], [False, False]),
    ("Right Ctrl + C stays a copy", "163", [("m", RCTRL, True), ("k", C, True), ("k", C, False), ("m", RCTRL, False)],
     ["fn_down", "fn_chord", "fn_up"], [False, False, False, False]),
    ("Right Ctrl + Space = hands-free", "163", [("m", RCTRL, True), ("k", SPACE, True), ("k", SPACE, False), ("m", RCTRL, False)],
     ["fn_down", "fn_space", "fn_up"], [False, True, True, False]),
    ("Left Alt + Space shortcut", "164,32", [("m", LALT, True), ("k", SPACE, True), ("k", SPACE, False), ("m", LALT, False)],
     ["fn_down", "fn_up"], [False, True, True, False]),
    ("F5 alone", "116", [("k", F5, True), ("k", F5, False)], ["fn_down", "fn_up"], [True, True]),
    ("Ctrl+Alt+V = paste last", "116", [("m", LCTRL, True), ("m", LALT, True), ("k", V, True), ("k", V, False)],
     ["paste_last"], [False, False, True, True]),
    ("Ctrl+Alt+Z = undo AI edit", "116", [("m", LCTRL, True), ("m", LALT, True), ("k", 0x5A, True), ("k", 0x5A, False)],
     ["undo_ai"], [False, False, True, True]),
    ("Left Ctrl doesn't trigger Right Ctrl", "163", [("m", LCTRL, True), ("m", LCTRL, False)], [], [False, False]),
]
for name, spec, seq, want_k, want_o in cases:
    kinds, outs = run(spec, seq)
    check("matcher: " + name, kinds == want_k and outs == want_o, f"{kinds} {outs}")

# --- keyboard hook: install, see a synthetic key, uninstall ------------------
q = queue.Queue()
hook = d.KeyTap(q, lambda: False, d.parse_shortcuts("135"))     # F24: nobody uses it
hook.start()
check("keyboard hook installs", hook.error is None, hook.error or "")
if hook.error is None:
    def send(vk, up, mark=0):
        arr = (w.INPUT * 1)()
        arr[0].type = w.INPUT_KEYBOARD
        arr[0].u.ki = w.KEYBDINPUT(vk, 0, w.KEYEVENTF_KEYUP if up else 0, 0, mark)
        return w.user32.SendInput(1, arr, ctypes.sizeof(w.INPUT))
    sent = send(0x87, False) + send(0x87, True)
    send(0x87, False, w.OUR_MARK) + send(0x87, True, w.OUR_MARK)   # ours: must be ignored
    end = time.time() + 2
    seen = []
    while time.time() < end and len(seen) < 2:
        try:
            seen.append(q.get(timeout=0.1)[0])
        except queue.Empty:
            pass
    time.sleep(0.3)
    while not q.empty():
        seen.append(q.get()[0])
    if sent == 0:
        print("SKIP keyboard hook sees keys — SendInput unavailable on this machine (no input desktop)")
    else:
        check("keyboard hook sees keys, ignores its own", seen == ["fn_down", "fn_up"], str(seen))
    hook.stop()

# --- clipboard ------------------------------------------------------------------
try:
    w.copy_text("before ✓")
    restore = w.paste_text("dictated text")          # also sends Ctrl+V (harmless here)
    time.sleep(0.2)
    now = [data for fmt, data in w._save_clipboard() if fmt == w.CF_UNICODETEXT]
    check("paste puts the text on the clipboard", now and now[0].decode("utf-16-le").rstrip("\0") == "dictated text")
    restore()
    back = [data for fmt, data in w._save_clipboard() if fmt == w.CF_UNICODETEXT]
    check("clipboard restored afterwards", back and back[0].decode("utf-16-le").rstrip("\0") == "before ✓")
except Exception as e:  # noqa: BLE001
    check("clipboard round trip", False, repr(e))

print("app:", w.frontmost_app())
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
