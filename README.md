# EchoWrite

Developed by Kamal.

Local meeting recorder **and hotkey dictation** for macOS and Windows. Captures **your headset mic + system audio together** and transcribes both channels (Parakeet-TDT v2 via MLX by default, faster-whisper as fallback), and lets you hold **fn** in any app to dictate text where your cursor is. Everything runs offline.

## Quick install (Mac)

```bash
git clone https://github.com/kamalGoku/EchoWrite.git ~/Desktop/EchoWrite
cd ~/Desktop/EchoWrite
./install.sh                 # add --with-enhance to also fetch the Enhance model (~4.3 GB)
```

`install.sh` installs Homebrew's python@3.12 and ffmpeg, creates `./venv` from `requirements.txt`, downloads the Parakeet model (~600 MB), builds `EchoWrite.app` and copies it to `/Applications`. It's safe to re-run (e.g. after `git pull`). Then follow the one-time macOS steps it prints (microphone, Accessibility for dictation, Globe key → Do Nothing, System Audio Recording for meetings). There's **no audio driver or device to set up**: EchoWrite records what your Mac plays directly (macOS 14.2 or later). Options: `./install.sh --help`.

Check the install: `./venv/bin/python tests/test_dictation.py` → `ALL OK`.

**Updating** (any Mac): menu bar → **Check for Updates…** (or Settings → General → Updates). It shows what's new on GitHub and, on **Update now**, pulls it — if only the recorder / dictation / window UI changed it applies in seconds without restarting the app; if the app itself changed it rebuilds, reinstalls and relaunches EchoWrite (about a minute), after which you re-toggle EchoWrite under Accessibility. It won't update during a recording, a dictation, or with local edits in the checkout. By hand: `git pull && ./install.sh`.

**Moving to another Mac.** Code, settings defaults and the installer come from git; your personal data does not (it's gitignored on purpose). To bring it along, copy these from the old checkout into the new one before opening the app:

| File / folder | What it is |
|---|---|
| `recordings/` | your meetings (WAV + transcripts + notes) |
| `echowrite_voices.json` | voiceprints of people you named |
| `echowrite_dictionary.json` | dictation words, replacements + snippets |
| `echowrite_settings.json`, `meeting_config.json` | app settings, device names |
| `dictation_stats.jsonl` | Stats → Dictation history (counts only) |

Models aren't copied — `install.sh` downloads them (Parakeet ~600 MB, plus the same model as ONNX ~640 MB for dictation word hints; `--with-enhance` adds Qwen2.5 7B ~4.3 GB; the voice model ~100 MB is a button in Settings → Voices).

The built app isn't committed to git on purpose: it's a ~40 MB thin shell that points at *this* checkout's `venv` (path baked in at build time), so a copy built on one Mac doesn't run from another path — `install.sh` builds it in about a minute.

Comes with a native macOS app: a menu-bar item for one-click recording plus a main window to browse, search, read, and play back every recording, with live level meters, an optional live transcript, stats, and settings. Global hotkeys work from anywhere.

Summarization is deliberately **not** built in — pipe `meeting_<ts>.transcript.txt` into whatever summarizer you prefer (Ollama, Claude, ChatGPT, a script of your own).

The problem it solves: a single-mic recorder (Voice Memos, QuickTime mic input) only captures *you* when you're wearing a headset — the other person's voice goes straight to your headphones and never reaches the mic. EchoWrite also records what your Mac *plays* (the call app's audio) on a separate stereo channel. It does that natively — a Core Audio tap on macOS 14.2+, WASAPI loopback on Windows — so your headset stays your normal output and volume keys keep working. Nothing to install or route.

```
Zoom/Meet --> headset (you hear it) ......... macOS system audio tap --> right channel (OTHERS)
your headset mic ................................................... --> left channel  (ME)
                                                                         |
                                                       recordings/meeting_<ts>.wav + .transcript.txt
```

## Quick install (Windows 10 / 11)

```powershell
git clone https://github.com/kamalGoku/EchoWrite.git
cd EchoWrite
install.cmd                  # or double-click install.cmd in File Explorer; -Model small for a ~0.5 GB Whisper model
```

`install.cmd` runs `install.ps1`: it installs Python 3.12 with winget if needed, creates `.\venv`, downloads the dictation model (Parakeet ONNX, ~640 MB) and the meeting model (Whisper large-v3-turbo, ~1.6 GB), adds **EchoWrite** to the Start menu and the desktop, and starts it. EchoWrite lives in the **system tray** (bottom right, maybe under the ^ arrow) with the same window as on the Mac. It records your mic and what the PC plays (WASAPI loopback — **no virtual audio driver**); dictation is **hold Right Ctrl**, speak, let go. Windows asks once to let desktop apps use the microphone — allow it.

Safe to re-run after `git pull` (it closes EchoWrite first and starts it again; it won't run during a recording). **Updating:** Settings → General → Updates in the app. **Uninstall:** `install.cmd -Uninstall` removes the shortcuts and login item and keeps your recordings. Enhance (the local LLM cleanup) is Mac-only for now. Details: [Windows port](docs/windows-port.md).

**Using an AI coding agent?** Ask it to "install EchoWrite" — [AGENTS.md](AGENTS.md) tells it to detect the OS and run `install.sh` (Mac) or `install.cmd` (Windows).

## Output

For each recording you get two files in `recordings/`:

- **`meeting_<timestamp>.wav`** — stereo, 48 kHz, 16-bit (~0.7 GB per hour). Left = your mic, Right = system audio.
- **`meeting_<timestamp>.transcript.txt`** — transcript with a `# YYYY-MM-DD HH:MM:SS` header line and each line tagged `ME:` or `OTHERS:` (or `NOTE:` for notes you typed) and stamped `[HH:MM:SS / MM:SS]` (wall-clock + elapsed offset). With voice recognition on, others' lines carry the person: `OTHERS(Alex):`, or `OTHERS(Speaker 1):` for a voice you haven't named yet.
- **`meeting_<timestamp>.notes.txt`** — only if you added notes; same line format.
- **`meeting_<timestamp>.speakers.json`** — the voices heard on the Others channel (voiceprint, speech time, a sample clip), used to name them.

## Requirements

- macOS (tested on Apple Silicon, macOS 15+)
- **Apple Silicon required for the default Parakeet engine** (MLX). Use `--engine whisper` on Intel Macs.
- Python 3.12 (installed by `install.sh` via Homebrew)
- [Homebrew](https://brew.sh/)
- About 1–2 GB of free disk for ASR models (Parakeet ~600 MB, Whisper `large-v3-turbo` ~1.5 GB), +4.3 GB for dictation Enhance
- Dictation: ~1 GB RAM (Parakeet), ~4 GB with Enhance

- macOS 14.2 or later (to record the other side of a call)

`install.sh` does steps 1–2 below for you; the rest is reference for doing it by hand. System audio needs no setup: allow the System Audio Recording prompt on the first recording.

## One-time setup

### 1. Install ffmpeg

Parakeet uses it to decode audio for recordings longer than 10 minutes:

```bash
brew install ffmpeg
```

### 2. Install Python dependencies

```bash
cd EchoWrite/
/opt/homebrew/bin/python3.12 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
```

The first time you run `record_meeting.py`, the default engine downloads Parakeet-TDT v2 (~600 MB). It's cached after that. Pass `--engine whisper` to use faster-whisper instead (~1.5 GB for `large-v3-turbo`, the Whisper default), or `--engine whisper --model small` for a smaller download.

### 3. Pick your mic

```bash
./venv/bin/python record_meeting.py
```

The first run lists audio devices and asks for your **mic** — your headset's microphone (look for the headset name with `(in=1)` or `(in=2)`). System audio is always what this computer plays; there's nothing to pick.

The choice is saved to `meeting_config.json` by name, so reboots that reorder devices won't break it. Press Ctrl+C after configuring if you don't want to record yet.

## Recording a meeting

You have two ways to run a recording: the **app** (recommended for daily use) or the **CLI**. Both produce identical output.

### The app

```bash
./venv/bin/python echowrite_menubar.py      # or build EchoWrite.app, see below
```

A 🎙 item appears in the menu bar and the main window opens (turn that off in Settings to start quietly). The window has four sections:

- **Recordings** — every recording grouped by day, with title, duration, transcript status, and a *talk-share* bar (how much of the conversation was you). Search across titles **and full transcript text** (⌘F); results show matching lines. Recordings you renamed by hand (e.g. `Client_Interview.txt`) are matched back to their WAV through the transcript's timestamp header, and the file name becomes the title.
  - Open one to read it as a conversation (You / Others), **play the audio** (click any line to jump there; Space plays/pauses; 1×–2× speed; "Follow" keeps the spoken line in view), find within it, rename it (click the title), copy it, re-transcribe it, or move it to the Trash.
  - **Delete several at once**: click **Select** (or ⌘-click a row), ⇧-click for a range, ⌘A for all, then **Move to Trash** (or ⌫). Every file of each recording — audio, transcript, notes, renamed copies — goes to the macOS Trash, so it's restorable.
  - Recordings without a transcript get a **Transcribe** button (runs `--transcribe-only` in the background).
- **Notes while you record** — type in the Notes box on the Record view (or press ⌃⌥⌘N from any app to jump there) and press Enter. Each note is stamped with the current recording time and lands in the transcript at that moment, between what was said:
  ```
  [15:12:40 / 12:31] OTHERS: we can probably get it out by end of week
  [15:12:44 / 12:35] NOTE: Decision: ship Friday. I own the release checklist.
  [15:12:51 / 12:42] ME: okay, I'll take the checklist
  ```
  Notes are also saved as you go in `meeting_<ts>.notes.txt`, and they survive re-transcribing. In the CLI, type `n your note` + Enter.
  - **Fix a typo** with the ✎ pencil next to any note — in the Notes list while recording, or on the note card in the transcript afterwards. The fix is written into the actual `.transcript.txt` (and the notes file, so it survives re-transcribing). Clear the text to delete the note. CLI: `e 2 corrected text` fixes note 2, `e 2` deletes it.
- **Voices: who said what among the others** — after transcription, EchoWrite tells the people on the Others channel apart by voice. A new voice shows up as *Speaker 1*; the recording's **Voices** card lets you play a sample, type the name once, and Save. That relabels the transcript (`OTHERS(Alex): …`) and saves the voiceprint, so the next meeting with that person is labelled automatically — no naming needed. With the live preview on, people you've already named are labelled live too (`ALEX` instead of `OTHERS`) as soon as they've said a sentence. Someone new, or labelled wrong? Click their chip on a live line and type the name — the rest of the call uses it, and their voice is saved when the meeting ends. Wrong person? **Rename** fixes it. Searching a person's name finds their meetings. Manage saved voices in Settings → Voices (Forget removes one). Needs the voice model (TitaNet-large, ~100 MB), a one-time download in Settings. Your own mic channel is always `ME`; recognition only splits the Others channel.
- **Record** — a pre-flight checklist (mic connected? system audio available?), then a big timer, **live input level meters** for You and Others (with a warning if a channel stays silent), and the live transcript when enabled.
- **Stats** — recordings, hours, words, your talk share, hours per week, and storage used.
- **Settings** — mic, system-audio-only, live preview, auto-stop, engine + model (with one-click download for models not yet on disk), voice recognition + saved voices, shortcuts, open at login.

**Global shortcuts** (work in any app, no Accessibility permission needed):

| Shortcut | Action |
|---|---|
| ⌃⌥⌘R | Start / stop recording |
| ⌃⌥⌘P | Pause / resume |
| ⌃⌥⌘M | Open the EchoWrite window |
| ⌃⌥⌘N | Add a note (jumps to the Notes box) |

**Auto-stop after silence** (default 15 min, set in Settings): if no audio is heard on any channel for that long, the recording stops and saves by itself, and the silent tail is trimmed from the WAV. Handy when you forget to hit Stop after a call.

The menu-bar menu still has everything for quick use: Start / Pause / Stop (title shows `● MM:SS` / `⏸ MM:SS`), mic picker, system-audio-only and live-preview toggles, recent recordings (opens them in the window), and Quit. Paused audio is *dropped*, not muted: the WAV omits paused intervals entirely and timestamps stay accurate. Quit sends Stop, then detaches the recording subprocess so transcription finishes after the app exits.

### CLI

1. Run:
   ```bash
   ./venv/bin/python record_meeting.py
   ```
2. Press Enter to start. Have your meeting.
3. Type `p` then Enter at any time to pause; `p` then Enter again to resume. Paused audio is dropped, not muted — the WAV omits paused intervals.
4. Press Enter on its own to stop.
5. Wait ~10–60 seconds for transcription.

The WAV and the transcript are written to `recordings/`. Pipe the transcript into your summarizer of choice — EchoWrite doesn't include one.

### Back-to-back meetings

Stop saves the recording in about a second and EchoWrite is ready for the next one right away — the transcript is made in the background (the library shows it as *Transcribing…*, and you get a "Transcript ready" notification). Several can transcribe at once; each uses its own copy of the speech model (~1–2 GB of memory). A recording can't be deleted or re-transcribed until its transcript is done.

## Dictation (hold fn, type anywhere)

EchoWrite can also type for you in any app — fully offline. Turn it on in **Settings → Dictation** (or the menu-bar item **Dictation (hold fn)**).

| Gesture | Does |
|---|---|
| Hold **fn**, speak, release | Push-to-talk: text is pasted where your cursor is |
| Double-tap **fn** (or **fn Space**) | Hands-free; tap **fn** again to finish |
| **Esc** | Cancel |
| **⌃⌘V** / **⌃⌘C** | Paste / copy the last dictation again |
| Triple-tap **fn** | Start / stop a meeting recording |

**Your own shortcuts, several at once:** Settings → Dictation → **Shortcuts → Add shortcut**, then press the key(s) — any of them starts dictation, so add one per keyboard (fn on the MacBook, Left ⌥ on a Logitech). Use — a modifier on either side (Left ⌃, Right ⌥…), a combination (Left ⌃ + Left ⌥), a modifier + key (⌥ Space) or an F-key (F5). All gestures work with it. On a Logitech or other external keyboard fn usually can't be seen by macOS, so pick another key.

- One-time: allow EchoWrite in **System Settings → Privacy & Security → Accessibility** (needed to see fn and to paste). Set **System Settings → Keyboard → "Press 🌐 key to" → Do Nothing** so the emoji picker doesn't pop up.
- Quit other fn-based dictation apps — both would type.
- Dictation is ready a few seconds after EchoWrite starts (~7 s with Enhance; ~15–20 s the very first time after an install while the models are compiled for your Mac). Settings → Dictation shows "On — hold fn to dictate" when it is.
- Transcribed by Parakeet on your Mac (~0.15 s for a 5 s phrase on an M1 Pro). Filler words are removed; "new line" / "new paragraph" insert breaks; your **dictionary** (Settings → Dictation) fixes words the model mishears and expands snippets. Names and terms you list under **Words** (Zoya, Siobhan, iOS) steer the speech model itself: a second, hinted Parakeet pass (ONNX, CPU, in parallel — no extra wait) proposes them, and they replace a similar-looking misheard word ("Zoia" → "Zoya") but never a real English word.
- **Enhance** (Settings → Dictation, off by default): a local AI model (Qwen2.5 7B, ~4.3 GB one-time download) also fixes self-corrections ("Friday at 3, no actually 4" → "Friday at 4"), stutters and punctuation. Adds ~0.15–0.5 s per dictation. Still 100% on your Mac.
- While you dictate, a small dark pill at the bottom of the screen shows a live waveform of your voice (a red dot = hands-free), then a wave of dots while transcribing, then "✓ N words · 0.3s". It never takes focus and is hidden from screen sharing.
- Your clipboard is restored after each paste (a password manager's copied password is left cleared). Nothing is stored except the last dictation, in memory.
- **Stats → Dictation**: words dictated, words per minute, daily/weekly streaks, time saved vs typing, a 12-week activity heatmap, the apps you dictate into, peak hours and latency. Only counts are kept (`dictation_stats.jsonl`) — never what you said. Settings → Dictation → Keep stats turns it off; Stats → Reset stats clears it.

## Common flags

```bash
# Re-pick mic / system devices (e.g. after switching headsets)
./venv/bin/python record_meeting.py --reconfigure

# Live preview transcript (rough) while recording, every 2s.
# Reuses the main engine (Parakeet) by default; with --engine whisper, loads `whisper small`.
# The final transcript on disk is still the more accurate post-hoc pass with --model.
./venv/bin/python record_meeting.py --live

# Just transcribe an existing WAV (e.g. one from a different tool)
./venv/bin/python record_meeting.py --transcribe-only path/to/file.wav

# Use the Whisper engine instead of the Parakeet default
./venv/bin/python record_meeting.py --engine whisper                    # large-v3-turbo, the Whisper default
./venv/bin/python record_meeting.py --engine whisper --model large-v3   # most accurate, slowest
./venv/bin/python record_meeting.py --engine whisper --model small      # smaller download (~500 MB), CPU-friendly
./venv/bin/python record_meeting.py --engine whisper --model tiny       # very fast, less accurate

# Record only system audio, no mic (for podcasts, lectures, webinars)
./venv/bin/python record_meeting.py --system-only

# Stop and save automatically after 15 minutes of silence on all channels
./venv/bin/python record_meeting.py --auto-stop-minutes 15

# Multilingual Parakeet (25 European languages)
./venv/bin/python record_meeting.py --model mlx-community/parakeet-tdt-0.6b-v3

# Plain OTHERS: lines, no voice recognition
./venv/bin/python record_meeting.py --no-voices
```

Engine notes:
- **Parakeet-TDT v2** (default): `mlx-community/parakeet-tdt-0.6b-v2`, ~600 MB, runs on Apple Silicon GPU/Neural Engine via MLX. ~5× faster than Whisper on M-series. English-only.
- **Parakeet-TDT v3**: `mlx-community/parakeet-tdt-0.6b-v3`, same speed, 25 languages. Download it once from Settings (or run with `HF_HUB_OFFLINE=0` the first time).
- **Whisper sizes** (faster-whisper, CPU int8): `tiny` (~75 MB) · `base` (~150 MB) · `small` (~500 MB) · `medium` (~1.5 GB) · `large-v3-turbo` (~1.5 GB, Whisper default) · `large-v3` (~3 GB). Multilingual, slower than Parakeet.

Both engines transcribe each channel separately, then merge by start time so `ME:` and `OTHERS:` lines interleave in the order they were spoken.

## Troubleshooting

**Right channel is silent / transcript only has `ME:` lines**
Was anything playing? On a Mac, EchoWrite also needs System Audio Recording permission — System Settings → Privacy & Security → **Screen & System Audio Recording** → *System Audio Recording Only* → turn on **EchoWrite**, then record again. (macOS older than 14.2 can't record system audio at all.) On Windows, check that the call plays on your default output device.

**Left channel is silent**
Wrong mic was picked, or your headset's mic is muted at the OS level. Check System Settings → Sound → Input, then run `--reconfigure`.

**"Transcription failed" with `FFmpeg is not installed or not in your PATH`**
Recordings over 10 minutes need ffmpeg (`brew install ffmpeg`). The recorder adds `/opt/homebrew/bin` and `/usr/local/bin` to its PATH itself, because apps launched from the Dock don't inherit your shell's PATH. The WAV is kept, so re-transcribe it from the app or with `--transcribe-only`.

**Dictation: holding fn does nothing**
EchoWrite needs Accessibility permission. System Settings → Privacy & Security → Accessibility → turn on **EchoWrite**, then Settings → Dictation → **Retry**. **After every rebuild** (`./install.sh`, `setup_app.py`) macOS silently drops it because the app's ad-hoc signature changes — switch EchoWrite off and on again. When running `echowrite_dictate.py` from a terminal, the terminal app needs the permission instead.

**Dictation: the emoji picker / input-source switcher pops up**
System Settings → Keyboard → "Press 🌐 key to" → **Do Nothing**.

**Dictation with a Bluetooth headset: a beep, then a delay before it listens**
Normal for every Bluetooth headset: dictating opens its mic, which switches it from music to call mode (~1–2 s, often with a beep). EchoWrite only shows *Listening* once the mic is really live. For instant dictation, set Settings → Dictation → Microphone → **MacBook Pro Microphone** — the headset stays in music mode (no beep, full-quality audio) and meetings can keep using the headset mic.

**Dictation types everything twice**
Another fn-dictation app is running. Quit it or change its shortcut.

**Dictation: fn does nothing on a Logitech / external keyboard**
Most third-party keyboards (Logitech, Keychron, …) handle fn inside the keyboard and never send it to macOS, so no app can see it. Settings → Dictation → **Shortcuts → Add shortcut** and press another key or combination (e.g. Left ⌥, or Left ⌃ + Left ⌥). Keep fn too: both work. Every gesture works the same with that key: hold, double-tap or key+Space for hands-free, triple-tap for a meeting. fn on the MacBook keyboard keeps working. To check what a key sends, run `./venv/bin/python tools/keyprobe.py 20` from a terminal and press it (the raw level needs Input Monitoring for the terminal) — on a Logitech MX keyboard fn shows nothing at all.

**Enhance is on but nothing changes**
Short phrases (under 3 words) skip Enhance, and the model only changes what needs it. If Settings → Dictation shows a **Download** button next to Enhance, the model isn't on this Mac yet. Check `~/.echowrite_menubar.log` for `[dictation]` lines.

**Dictation is slower on one Mac than another**
Run the same fixed benchmark on both and compare: `./venv/bin/python tools/bench_dictation.py`. It prints the chip, GPU cores, macOS/package versions, power source, busy processes, timings for an identical test sentence, and your own dictations split by how long the Mac was idle before (counts only). Reference on an M1 Pro (16-core GPU): speech-to-text ~180 ms, Enhance ~450 ms. If only Enhance is slow, turn it off on that Mac.

**Bluetooth headset: recording takes a moment to start**
When you press Record, a Bluetooth headset switches from music mode to call mode so its mic can work — about 1–2 s. EchoWrite waits for real mic audio before the timer starts (the app shows "● headset…"), so the recording begins with your voice. Music sounds lower quality while the mic is in use; that's Bluetooth, not EchoWrite.

**Recording ended with "padded with silence" / one side missing**
A device stopped mid-call (headset unplugged). EchoWrite keeps the other channel and pads the missing one with silence instead of discarding it.

**Mic clipping (peaks at 1.0)**
Lower input gain in System Settings → Sound → Input. Doesn't break transcription but you'll get cleaner audio.

## Building `EchoWrite.app`

To launch EchoWrite from Spotlight/Dock without keeping a terminal open (and get reliable macOS notifications), bundle it with py2app:

```bash
./install.sh            # builds and installs to /Applications (or: --build-only)
# by hand:
./venv/bin/python setup_app.py py2app && open dist/EchoWrite.app
```

`install.sh` copies it into `/Applications`; by hand, drag `dist/EchoWrite.app` there. **After every rebuild, macOS drops the Accessibility permission** (the ad-hoc signature changes): System Settings → Privacy & Security → Accessibility → switch EchoWrite off and on, then Settings → Dictation → Retry. The icon is generated by `tools/make_icon.py` (output in `assets/`).

The bundle is a thin shell (~40 MB) — it ships the app code (`rumps`, pyobjc + WebKit, sounddevice). The window UI is loaded from the project's `ui/` folder, and recording still runs as a subprocess of your project's `venv/bin/python record_meeting.py`. Bundling parakeet-mlx + numba + faster-whisper would push the `.app` past 1 GB; this way it stays small and the recording engine reuses what already works.

The project path is baked into the bundle via `LSEnvironment.ECHOWRITE_PROJECT_DIR`. **If you move the project folder, rebuild.**

First-launch caveats:
- **Gatekeeper warning**: right-click the `.app` → **Open** the first time (the bundle isn't code-signed).
- **Mic permission prompt**: macOS asks for microphone access on first record from the bundled app. Grant it.
- **Dock icon only while the window is open**: it starts as a menu-bar app (`LSUIElement=true`); opening the window adds the Dock icon, Cmd-Tab entry, and menus, closing it removes them again.

## Privacy note

Everything is local. The audio file and transcript never leave your machine. Dictation runs on this Mac too: the mic opens only while you hold fn (or hands-free is on), the text goes straight into your app via the clipboard (your previous clipboard is restored), and EchoWrite stores no dictated text — the log and `dictation_stats.jsonl` hold counts only. Enhance's LLM (Qwen2.5 7B) runs locally via MLX. No cloud APIs are called. The app window is a local page (`ui/`) whose content-security policy blocks all network access. The only network calls EchoWrite ever makes are ones you ask for: Check for Updates (GitHub) and model downloads — `install.sh`, or a **Download** button for a model you don't have yet (transcription and Enhance models from Hugging Face, the voice model from the sherpa-onnx GitHub releases). Voiceprints of people you name are stored only in `echowrite_voices.json` on this Mac (gitignored); Settings → Voices → Forget deletes one. The `recordings/` folder and config files are gitignored — meetings are personal data, don't accidentally commit them. (If you wire up an external summarizer that calls a cloud LLM, the summarizer's privacy is on you, not on EchoWrite.)

## File layout

```
EchoWrite/
├── record_meeting.py        # CLI: recording + transcription (the engine)
├── echowrite_menubar.py       # app controller: menu bar, recording subprocess, jobs, UI commands
├── echowrite_window.py        # main window: NSWindow + WKWebView + JS bridge
├── echowrite_library.py       # recordings index: pairing, transcript parsing, search, stats
├── echowrite_hotkey.py        # global hotkeys (Carbon RegisterEventHotKey)
├── echowrite_voices.py        # saved voices: name a voice, relabel transcript, voiceprints
├── echowrite_dictate.py       # dictation daemon: fn gestures, mic, Parakeet, cleanup, Enhance, paste
├── echowrite_dictation.py     # app side of dictation: process service, recording pill, stats
├── echowrite_update.py        # Check for Updates (git fetch / pull from GitHub)
├── install.sh               # one-command setup / update on any Mac
├── tests/test_dictation.py  # gestures, cleanup, stats, Enhance guard (no models needed)
├── tools/bench_dictation.py # same-input speed benchmark to compare Macs
├── tools/keyprobe.py        # shows what a key sends to macOS (is an external fn visible?)
├── docs/windows-port.md     # Windows port: status and macOS → Windows mapping
├── ui/                      # window UI (index.html, styles.css, app.js) — local only
│   └── fonts/               # Google Sans Flex (SIL OFL 1.1, from google/fonts)
├── assets/                  # generated app icon (tools/make_icon.py)
├── setup_app.py             # py2app config for building EchoWrite.app
├── requirements.txt
├── README.md                # this file
├── CONTRIBUTING.md          # developer guide (architecture, protocols, rules)
├── AGENTS.md                # install instructions for AI coding agents
├── LICENSE                  # MIT
├── .gitignore
├── meeting_config.json      # device names, auto-generated (gitignored)
├── echowrite_settings.json    # app settings (gitignored)
├── echowrite_voices.json      # voiceprints of people you named (gitignored)
├── echowrite_dictionary.json  # dictation words, replacements + snippets (gitignored)
├── dictation_stats.jsonl    # per-dictation counts for Stats (gitignored)
├── dist/                    # py2app output, gitignored
│   └── EchoWrite.app
└── recordings/              # output (gitignored)
    ├── meeting_<ts>.wav
    ├── meeting_<ts>.transcript.txt
    └── meeting_<ts>.speakers.json   # voices on the Others channel
```

## Licence & credits

EchoWrite's code is released under the [MIT licence](LICENSE).

Bundled in this repository:

| What | Licence |
|---|---|
| Google Sans Flex font (`ui/fonts/`, from [google/fonts](https://github.com/google/fonts)) | SIL Open Font License 1.1 — [`ui/fonts/OFL.txt`](ui/fonts/OFL.txt) |
| SCOWL English word list (`data/words_en.txt.gz`, size 70) | SCOWL licence — [`data/SCOWL-LICENSE.txt`](data/SCOWL-LICENSE.txt) |

Downloaded on your machine by the installer or a Settings → Download button (not part of this repository; each keeps its own licence):

| Model / library | Used for | Licence |
|---|---|---|
| [NVIDIA Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) (MLX conversion by mlx-community; int8 ONNX by sherpa-onnx) | speech-to-text (meetings + dictation) | CC BY 4.0 |
| [OpenAI Whisper](https://github.com/openai/whisper) via [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | speech-to-text fallback | MIT |
| [Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct) (4-bit MLX) | dictation Enhance (optional) | Apache-2.0 |
| [Llama 3.2 3B Instruct](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct) (4-bit MLX) | older Enhance model, used only until Qwen is downloaded | Llama 3.2 Community License |
| NVIDIA TitaNet-large via [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | voice recognition (optional) | CC BY 4.0 (model), Apache-2.0 (sherpa-onnx) |
| [parakeet-mlx](https://github.com/senstella/parakeet-mlx), [MLX](https://github.com/ml-explore/mlx), [mlx-lm](https://github.com/ml-explore/mlx-lm) | running the models on Apple Silicon | Apache-2.0 / MIT |
