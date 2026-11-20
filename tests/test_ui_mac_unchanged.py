"""macOS UI regression guard: renders every view with ui/app.js from a base
revision and from the working tree (tests/ui_harness.py, same controller and
data) and fails if the macOS rendering differs anywhere.

Use it when a change is meant for Windows only (platform wording, hidden
controls): the Mac UI must come out byte-for-byte the same.

    python tests/test_ui_mac_unchanged.py [BASE]     # default BASE: origin/main or HEAD~1

Skipped off macOS. Needs Google Chrome and `pip install playwright`.
"""

from __future__ import annotations

import difflib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if sys.platform != "darwin":
    print("skipped: macOS only")
    sys.exit(0)


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else None
    if base is None:
        base = "HEAD~1"
        if git("diff", "--quiet", "HEAD", "--", "ui/app.js").returncode:
            base = "HEAD"                   # uncommitted app.js changes: compare with the last commit
    old = git("show", f"{base}:ui/app.js")
    if old.returncode:
        print(f"FAIL can't read ui/app.js at {base}: {old.stderr.strip()}")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="echowrite_uicmp_"))
    (tmp / "app_base.js").write_text(old.stdout, encoding="utf-8")
    runs = {}
    for name, extra in (("base", ["--app-js", str(tmp / "app_base.js")]), ("now", [])):
        r = subprocess.run([sys.executable, str(REPO / "tests" / "ui_harness.py"), "--out", str(tmp / name), *extra],
                           capture_output=True, text=True)
        print(f"{name}: {r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-500:]}")
        if r.returncode:
            print(r.stdout[-2000:], r.stderr[-2000:])
            return 1
        runs[name] = json.loads((tmp / name / "snapshots.json").read_text(encoding="utf-8"))
    diffs = 0
    for view, parts in runs["base"].items():
        for part, html in parts.items():
            now = runs["now"].get(view, {}).get(part)
            if html != now:
                diffs += 1
                print(f"DIFF {view} / {part}")
                split = lambda h: (h or "").replace("><", ">\n<").split("\n")   # noqa: E731
                for line in list(difflib.unified_diff(split(html), split(now), lineterm="", n=0))[2:14]:
                    print("    " + line[:200])
    print(f"base = {base}: " + ("PASS macOS UI unchanged" if not diffs else f"FAIL {diffs} differences"))
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
