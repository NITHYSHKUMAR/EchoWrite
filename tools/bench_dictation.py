"""
Dictation speed benchmark — the same fixed test on any Mac, so numbers are
comparable across machines.

    ./venv/bin/python tools/bench_dictation.py

Generates a ~6 s sentence with macOS `say` (identical input everywhere), loads
Parakeet + Enhance exactly like the dictation daemon, and times speech-to-text
and Enhance over several runs. Also prints what tends to explain differences:
chip/GPU cores, macOS and package versions, power source, other heavy
processes, and per-dictation numbers from your own dictation_stats.jsonl
(counts only — never text). Nothing is sent anywhere.
"""

from __future__ import annotations

import json
import os
import platform
import statistics as st
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
SENTENCE = ("um so I wanted to check if we can move the design review to Friday at three, "
            "no actually four, and send the notes to the team")
RUNS = 6


def sh(cmd: str) -> str:
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:  # noqa: BLE001
        return "?"


def system_info() -> None:
    import importlib.metadata as md
    print("== This Mac")
    print("  chip      :", sh("sysctl -n machdep.cpu.brand_string"),
          "|", sh("system_profiler SPDisplaysDataType | grep -m1 'Total Number of Cores' | sed 's/.*: //'"), "GPU cores")
    print("  memory    :", int(sh("sysctl -n hw.memsize") or 0) // 2**30, "GB |",
          sh("memory_pressure | tail -1 | sed 's/^ *//'"))
    print("  macOS     :", platform.mac_ver()[0], "| Python", platform.python_version(),
          "|", sys.executable)
    print("  packages  :", ", ".join(f"{p} {md.version(p)}" for p in
                                    ("mlx", "mlx-lm", "parakeet-mlx", "transformers")))
    print("  power     :", sh("pmset -g batt | head -1 | sed \"s/Now drawing from //\""),
          "| low power:", sh("pmset -g | awk '/lowpowermode/ {print $2}'") or "?")
    print("  thermal   :", sh("pmset -g therm | grep -i 'CPU_Speed_Limit\\|warning' | head -2 | tr '\\n' ' '") or "no throttling reported")
    top = sh("ps -Aceo pcpu,comm -r | sed -n '2,6p'")
    print("  busiest   :", " | ".join(" ".join(l.split()) for l in top.splitlines()))
    print("  other dictation apps running:", sh("pgrep -lx 'Wispr Flow'") or "none")
    print("  EchoWrite dictation daemon running:", "yes (it shares the GPU while this runs)"
          if sh("pgrep -f echowrite_dictate.py") else "no")


def benchmark() -> None:
    import echowrite_dictate as d
    import soundfile as sf
    print("\n== Fixed test (same audio on every Mac)")
    tmp = Path(tempfile.mkdtemp()) / "bench.aiff"
    subprocess.run(["/usr/bin/say", "-o", str(tmp), SENTENCE], check=True)
    x, sr = sf.read(str(tmp), dtype="float32", always_2d=True)
    x16 = d.to_16k(x.mean(axis=1), sr)
    print(f"  audio     : {len(x16) / 16000:.1f} s, {len(SENTENCE.split())} words spoken")

    class A:
        model = d.PARAKEET_MODEL
        mic = None
        sounds = False
        mute_audio = False
        press_enter = False
        trailing_space = True

    t = time.perf_counter()
    eng = d.Dictation(A())
    eng.load_model()
    print(f"  load      : Parakeet {time.perf_counter() - t:.1f} s", end="")
    dic = d.load_dictionary()
    terms = d.enhance_terms(dic)
    enh = None
    try:
        t = time.perf_counter()
        enh = d.Enhancer(terms=terms)
        print(f", Enhance {time.perf_counter() - t:.1f} s")
    except Exception as e:  # noqa: BLE001
        print(f"\n  Enhance unavailable: {e}")
    asr, llm = [], []
    for _ in range(RUNS):
        t = time.perf_counter()
        raw = eng.transcribe(x16)
        asr.append((time.perf_counter() - t) * 1000)
        text, _ = d.clean_text(raw, dic)
        if enh:
            t = time.perf_counter()
            out = enh.enhance(text, terms)
            llm.append((time.perf_counter() - t) * 1000)
    print(f"  speech-to-text : median {st.median(asr):5.0f} ms  (runs: {', '.join(f'{v:.0f}' for v in asr)})")
    if llm:
        print(f"  Enhance        : median {st.median(llm):5.0f} ms  (runs: {', '.join(f'{v:.0f}' for v in llm)})")
        print(f"  text           : {out!r}")
    print("  reference, M1 Pro 16-core GPU / 32 GB / macOS 26.7 (2026-11-09): speech-to-text ~180 ms, Enhance ~450 ms")


def own_stats() -> None:
    path = ROOT / "dictation_stats.jsonl"
    if not path.exists():
        return
    rows = []
    for line in path.read_text().splitlines():
        try:
            e = json.loads(line)
            rows.append(e)
        except ValueError:
            continue
    rows = sorted((e for e in rows if e.get("latency_ms") and e.get("words")), key=lambda e: e["t"])
    if not rows:
        return
    print(f"\n== Your dictations on this Mac ({len(rows)})")
    med = lambda xs: st.median(xs) if xs else 0  # noqa: E731
    print(f"  median total {med([e['latency_ms'] for e in rows]):.0f} ms for "
          f"{med([e['speech_s'] for e in rows]):.1f} s / {med([e['words'] for e in rows]):.0f} words")
    gaps = [(rows[i]["t"] - rows[i - 1]["t"], rows[i]) for i in range(1, len(rows))]
    for lo, hi, label in ((0, 60, "< 1 min since previous"), (60, 900, "1-15 min"), (900, 1e12, "> 15 min")):
        g = [e for gap, e in gaps if lo <= gap < hi and e.get("enhance") and e.get("llm_ms")]
        if g:
            print(f"  {label:24} n={len(g):3} | Enhance {med([e['llm_ms'] / e['words'] for e in g]):5.1f} ms/word"
                  f" | speech-to-text+paste {med([(e['latency_ms'] - e['llm_ms']) / max(e['speech_s'], 1) for e in g]):5.1f} ms per s")


if __name__ == "__main__":
    system_info()
    benchmark()
    own_stats()
