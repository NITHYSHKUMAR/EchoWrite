# AGENTS.md

Instructions for AI coding agents working in this repository (developer guide: [CONTRIBUTING.md](CONTRIBUTING.md)).

## Installing EchoWrite on this computer (for AI agents and people)

When asked to install, set up, or update EchoWrite (after `git clone` or `git pull`),
detect the OS and run the matching installer from the repo root. Both are safe to
re-run; they skip what's already done.

| OS | Command | What it does |
|---|---|---|
| macOS (Apple Silicon or Intel) | `./install.sh` | Homebrew Python 3.12 + ffmpeg, `./venv`, Parakeet model, builds `EchoWrite.app` into `/Applications` (`--relaunch` starts it) |
| Windows 10 / 11 | `install.cmd` (or `powershell -ExecutionPolicy Bypass -File .\install.ps1`) | Python 3.12 (winget), `.\venv`, Parakeet ONNX + Whisper models, Start-menu + desktop shortcut **EchoWrite**, starts the tray app |

Detect the OS with `uname` (prints `Darwin` on a Mac; fails or prints `MINGW`/`MSYS` in Git Bash on
Windows) or `$env:OS` in PowerShell (`Windows_NT`). Don't run `install.sh` on Windows or `install.ps1`
on a Mac. Useful options: `./install.sh --no-models` / `install.cmd -NoModels` (skip downloads),
`install.cmd -Model small` (smaller Whisper model), `install.cmd -Uninstall` (remove shortcuts; keeps data).

After installing, tell the user the one-time steps the installer prints:
- **macOS:** allow the Microphone prompt; System Settings → Privacy & Security → Accessibility →
  turn on EchoWrite (again after every rebuild); first recording asks for System Audio Recording.
- **Windows:** allow microphone access for desktop apps; EchoWrite lives in the system tray.

The installer closes a running EchoWrite first and refuses while a recording is in progress.
Verify: macOS `./venv/bin/python tests/test_dictation.py`, Windows
`.\venv\Scripts\python tests\test_win_app.py` — both end with `ALL OK`.
