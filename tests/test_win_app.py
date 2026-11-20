"""Windows app shell tests (stage 3): the real app controller built on the
Windows shell (pystray / pywebview stand-ins), driven without opening any
windows or tray icons.

    .\\venv\\Scripts\\python tests\\test_win_app.py
"""

from __future__ import annotations

import json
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

import echowrite_shell_win as shell        # noqa: E402
import echowrite_menubar as mb             # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL"), name, detail)


app = mb.EchoWriteApp()
app._launch_timer.stop()                   # don't open the window in CI
check("controller builds on the Windows shell", isinstance(app, shell.App))
check("defaults: Whisper engine, Right Ctrl shortcut",
      app.settings["engine"] == "whisper" and app._shortcuts()[0]["label"] == "Right Ctrl",
      f"{app.settings['engine']} / {app._shortcuts()}")
check("system audio = Windows loopback", mb.SYSTEM_TAP_NAME == "Windows system audio")

cfg = shell.call_sync(app.handle_ui, "ready", {})
check("UI 'ready' answers on the app thread", "config" in cfg and "rec" in cfg,
      f"devices: {len(cfg['config']['devices']['mic'])} mics")
check("UI config is JSON-serialisable", bool(json.dumps(cfg)))
check("no Parakeet-MLX models offered", "parakeet" not in cfg["config"]["models"])
items = shell.call_sync(app.handle_ui, "list", {})
check("library lists recordings", isinstance(items, list), f"{len(items)} items")
stats = shell.call_sync(app.handle_ui, "dictationStats", {})
check("dictation stats", isinstance(stats, dict))
try:
    shell.call_sync(app.handle_ui, "setSetting", {"key": "dictation_enhance", "value": True})
    check("Enhance refused on Windows", False)
except ValueError:
    check("Enhance refused on Windows", True)

# menu model the tray renders
spec = shell._menu_spec(app.menu)
check("tray menu builds", len(spec) > 5, f"{len(spec)} entries")

# the dictation daemon starts the way the app starts it (piped, no console,
# the app's arguments) and reaches "ready" — model loading stubbed out, CI has none
import subprocess                                                    # noqa: E402
stub = ("import sys, echowrite_dictate as d; d.Dictation.load_model = lambda self: None; "
        "sys.argv = ['echowrite_dictate.py'] + sys.argv[1:]; d.main()")
proc = subprocess.Popen([str(mb.PYTHON), "-c", stub, *app._dictation_args()],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        cwd=str(mb.HERE), env=mb._child_env(PYTHONUNBUFFERED="1"),
                        creationflags=0x08000000)
lines, t_end = [], time.time() + 60
for raw in iter(proc.stdout.readline, b""):
    lines.append(raw.decode("utf-8", "replace").rstrip())
    if "dictation ready" in lines[-1] or time.time() > t_end:
        break
check("dictation daemon reaches 'ready' as the app runs it",
      any("dictation ready" in x for x in lines), " | ".join(lines[-6:]))
try:
    proc.stdin.write(b"q\n"); proc.stdin.flush()
    proc.wait(timeout=10)
except Exception:  # noqa: BLE001
    proc.kill()

# a timer fires on the app thread
fired = []
t = shell.Timer(lambda _t: fired.append(__import__("threading").current_thread().name), 0.05)
t.start()
time.sleep(0.4)
t.stop()
check("timers run on the app thread", fired and all(n == "echowrite-app" for n in fired), str(fired[:3]))

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
