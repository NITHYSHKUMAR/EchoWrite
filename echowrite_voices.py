"""
Saved voices for EchoWrite's "who's who" on the OTHERS channel.

record_meeting.identify_voices() labels OTHERS lines "OTHERS(Name)" for a
voice it recognises, or "OTHERS(Speaker N)" for a new one, and writes the
recording's voices to <stem>.speakers.json (centroid embedding, speech time,
a sample clip). Naming a voice here rewrites those labels in the transcript
and saves the embedding to echowrite_voices.json, so the next meeting with that
person labels them automatically.

Stdlib only (the py2app bundle has no numpy); embeddings are 192 floats.
File names and the model path mirror record_meeting.py — keep them in sync.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path

VOICES_FILE = "echowrite_voices.json"      # record_meeting.VOICES_PATH
SPEAKERS_SUFFIX = ".speakers.json"       # record_meeting.SPEAKERS_SUFFIX
LIVE_NAMES_SUFFIX = ".livenames.json"    # record_meeting.LIVE_NAMES_SUFFIX
SAVE_MIN_SPREAD = 0.55                   # record_meeting.VOICE_SAVE_MIN_SPREAD
VOICE_MODEL_PATH = (Path.home() / ".cache" / "echowrite" / "models"
                    / "nemo_en_titanet_large.onnx")   # record_meeting.VOICE_MODEL_PATH
VOICE_MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/"
                   "speaker-recongition-models/nemo_en_titanet_large.onnx")
NEW_VOICE = re.compile(r"^Speaker \d+$")  # placeholder labels for unnamed voices

# "[wall / elapsed] OTHERS(label): text" — the label is captured.
_OTHERS_LINE = re.compile(r"^(\[[^\]]+\] OTHERS\()([^)]*)(\): )")


def clean_name(name: str) -> str:
    """A name safe inside "OTHERS(…): " — no parens/colons, one line."""
    name = re.sub(r"[():\[\]]", "", " ".join(name.split()))
    return name[:40].strip()


_RESERVED = {"me", "others", "note"}


def check_name(name: str) -> str:
    """clean_name, and refuse names that would collide with transcript labels
    or the "Speaker N" placeholders (naming Speaker 1 "Speaker 2" merged them)."""
    name = clean_name(name)
    if not name:
        raise ValueError("Type a name")
    if NEW_VOICE.match(name) or name.lower() in _RESERVED:
        raise ValueError(f"“{name}” is reserved — use the person's name")
    return name


def speakers_path_for(wav_path: Path) -> Path:
    # with_name, not with_suffix: "Standup.v1.wav" must not become "Standup.speakers.json"
    return wav_path.with_name(wav_path.stem + SPEAKERS_SUFFIX)


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _write_json(path: Path, data: dict) -> None:
    import os
    import tempfile
    # Unique temp name: the CLI and the app may both write the voices file.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def read_speakers(path: Path | None) -> list[dict]:
    if not path:
        return []
    try:
        return json.loads(path.read_text()).get("speakers", [])
    except (OSError, ValueError):
        return []


class Voices:
    """The saved voiceprints: {name: {embedding, seconds, meetings, updated}}."""

    def __init__(self, path: Path):
        self.path = path

    def _load(self, strict: bool = True) -> dict:
        """strict: a file that exists but can't be parsed raises instead of
        reading as empty — the next save would otherwise wipe every voice."""
        try:
            data = json.loads(self.path.read_text())
        except OSError:
            data = {}
        except ValueError:
            if strict:
                raise ValueError(f"{self.path.name} is damaged — fix or remove it before saving voices")
            data = {}
        if not isinstance(data, dict) or not isinstance(data.get("voices", {}), dict):
            if strict:
                raise ValueError(f"{self.path.name} has an unexpected format")
            data = {}
        data.setdefault("voices", {})
        return data

    def list(self) -> list[dict]:
        return sorted(
            ({"name": n, "seconds": v.get("seconds", 0),
              "meetings": v.get("meetings", 0), "updated": v.get("updated")}
             for n, v in self._load(strict=False)["voices"].items()),
            key=lambda v: v["name"].lower())

    def add(self, name: str, embedding: list[float], seconds: float,
            source: str) -> None:
        """Save recording `source`'s voice for `name`. A voiceprint keeps one
        entry per recording and is their speech-weighted mean (so one long
        meeting outweighs a few short replies, and naming the same recording
        again replaces its entry rather than counting it twice). Same format
        as record_meeting._save_voiceprint — keep in sync."""
        data = self._load()
        cur = data["voices"].get(name) or {}
        sources = dict(cur.get("sources") or {})
        if cur and not sources and cur.get("embedding"):   # saved before sources
            sources["legacy"] = {"embedding": cur["embedding"],
                                 "seconds": cur.get("seconds", 0)}
        sources[source] = {"embedding": [round(x, 5) for x in _unit(embedding)],
                           "seconds": round(float(seconds), 1)}
        dim = len(sources[source]["embedding"])
        mean = [0.0] * dim
        for v in sources.values():
            w = max(float(v["seconds"]), 1.0)
            for i, x in enumerate(v["embedding"][:dim]):
                mean[i] += x * w
        data["voices"][name] = {
            "embedding": [round(x, 5) for x in _unit(mean)],
            "seconds": round(sum(float(v["seconds"]) for v in sources.values()), 1),
            "meetings": len(sources),
            "updated": datetime.now().isoformat(timespec="seconds"),
            "sources": sources,
        }
        data["model"] = VOICE_MODEL_PATH.stem
        _write_json(self.path, data)

    def remove_source(self, name: str, source: str) -> None:
        """Drop one recording from `name`'s voiceprint (it was the wrong
        person) and recompute the mean; forget the voice if nothing is left."""
        data = self._load()
        cur = data["voices"].get(name)
        if not cur or source not in (cur.get("sources") or {}):
            return
        sources = dict(cur["sources"])
        del sources[source]
        if not sources:
            del data["voices"][name]
        else:
            dim = len(next(iter(sources.values()))["embedding"])
            mean = [0.0] * dim
            for v in sources.values():
                w = max(float(v["seconds"]), 1.0)
                for i, x in enumerate(v["embedding"][:dim]):
                    mean[i] += x * w
            cur.update(embedding=[round(x, 5) for x in _unit(mean)],
                       seconds=round(sum(float(v["seconds"]) for v in sources.values()), 1),
                       meetings=len(sources), sources=sources,
                       updated=datetime.now().isoformat(timespec="seconds"))
        _write_json(self.path, data)

    def forget(self, name: str) -> bool:
        data = self._load()
        if data["voices"].pop(name, None) is None:
            return False
        _write_json(self.path, data)
        return True


def _relabel_transcript(path: Path, old: str, new: str) -> int:
    try:
        lines = path.read_text(encoding="utf-8").split("\n")
    except OSError:
        return 0
    n = 0
    for i, ln in enumerate(lines):
        m = _OTHERS_LINE.match(ln)
        if m and m.group(2) == old:
            lines[i] = m.group(1) + new + m.group(3) + ln[m.end():]
            n += 1
    if n:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text("\n".join(lines), encoding="utf-8")
        tmp.replace(path)
    return n


def name_speaker(voices: Voices, speakers_path: Path, transcript_path: Path | None,
                 label: str, name: str) -> dict:
    """Name one voice of a recording: relabel its transcript lines, mark it
    known in the sidecar (merging with a voice already called `name`), and
    save its embedding as `name`'s voiceprint — unless its lines don't sound
    like one person (low "spread"), which would teach EchoWrite a blend of
    voices. Returns {"lines": relabelled, "saved": voiceprint saved}."""
    name = check_name(name)
    try:
        data = json.loads(speakers_path.read_text())
    except (OSError, ValueError) as e:
        raise ValueError("This recording has no voice data — re-transcribe it") from e
    spk = data.get("speakers", [])
    cur = next((s for s in spk if s["label"] == label), None)
    if cur is None:
        raise ValueError(f"No voice called {label!r} in this recording")
    source = speakers_path.name[: -len(SPEAKERS_SUFFIX)]
    if cur.get("known") and label != name:
        # Renaming a voice that was already named: this recording was the
        # *wrong* person, so take it back out of the old name's voiceprint.
        voices.remove_source(label, source)
    saved = cur.get("spread", 1.0) >= SAVE_MIN_SPREAD
    if saved:
        voices.add(name, cur["embedding"], cur.get("seconds", 0), source)
    n = _relabel_transcript(transcript_path, label, name) if transcript_path else 0
    other = next((s for s in spk if s["label"] == name and s is not cur), None)
    if other:   # same person showed up as two voices — merge them
        w0, w1 = other.get("seconds", 0) or 1.0, cur.get("seconds", 0) or 1.0
        other["embedding"] = [round(x, 5) for x in _unit(
            [a * w0 + b * w1 for a, b in zip(other["embedding"], cur["embedding"])])]
        other["seconds"] = round(other.get("seconds", 0) + cur.get("seconds", 0), 1)
        other["lines"] = other.get("lines", 0) + cur.get("lines", 0)
        other["known"] = True
        spk.remove(cur)
    else:
        cur.update(label=name, known=True)
    _write_json(speakers_path, data)
    return {"lines": n, "saved": saved}
