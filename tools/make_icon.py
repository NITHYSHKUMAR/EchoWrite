"""
Render the EchoWrite app icon with AppKit (no image assets checked in).

    ./venv/bin/python tools/make_icon.py

Writes assets/echowrite.png (1024 px, used for the Dock icon when running from
the venv) and assets/echowrite.icns (used by setup_app.py for the .app bundle).
"""

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from AppKit import (
    NSBezierPath,
    NSBitmapImageRep,
    NSColor,
    NSCompositingOperationSourceOver,
    NSGradient,
    NSGraphicsContext,
    NSImage,
    NSMakeRect,
    NSPNGFileType,
    NSShadow,
)
from Foundation import NSMakeSize

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets"


def rgb(r, g, b, a=1.0):
    return NSColor.colorWithCalibratedRed_green_blue_alpha_(r / 255, g / 255, b / 255, a)


def draw(size: int) -> NSBitmapImageRep:
    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, size, size, 8, 4, True, False, "NSCalibratedRGBColorSpace", 0, 0)
    ctx = NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.setCurrentContext_(ctx)
    s = size / 1024.0

    # macOS icon grid: 824 px rounded square centred in 1024, radius ~185.
    inset = 100 * s
    body = NSMakeRect(inset, inset, size - 2 * inset, size - 2 * inset)
    radius = 185 * s

    shadow = NSShadow.alloc().init()
    shadow.setShadowColor_(rgb(20, 20, 60, 0.35))
    shadow.setShadowBlurRadius_(28 * s)
    shadow.setShadowOffset_(NSMakeSize(0, -12 * s))
    NSGraphicsContext.saveGraphicsState()
    shadow.set()
    path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(body, radius, radius)
    rgb(80, 80, 220).set()
    path.fill()
    NSGraphicsContext.restoreGraphicsState()

    grad = NSGradient.alloc().initWithColors_([rgb(52, 106, 240), rgb(106, 79, 240), rgb(139, 70, 232)])
    grad.drawInBezierPath_angle_(path, -55)

    # soft top highlight
    hl = NSGradient.alloc().initWithStartingColor_endingColor_(rgb(255, 255, 255, 0.22), rgb(255, 255, 255, 0.0))
    NSGraphicsContext.saveGraphicsState()
    path.addClip()
    hl.drawInRect_angle_(NSMakeRect(inset, size / 2, size - 2 * inset, size / 2 - inset), -90)
    NSGraphicsContext.restoreGraphicsState()

    # waveform bars: left half blue-white (you), right half warm (others)
    heights = [0.20, 0.38, 0.62, 0.86, 0.55, 0.72, 0.40, 0.24]
    n = len(heights)
    bar_w = 58 * s
    gap = 30 * s
    total = n * bar_w + (n - 1) * gap
    x0 = (size - total) / 2
    cy = size / 2
    max_h = 520 * s
    for i, h in enumerate(heights):
        bh = max_h * h
        r = NSMakeRect(x0 + i * (bar_w + gap), cy - bh / 2, bar_w, bh)
        bar = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(r, bar_w / 2, bar_w / 2)
        (rgb(255, 255, 255, 0.97) if i < n / 2 else rgb(255, 205, 140, 0.97)).set()
        bar.fill()

    NSGraphicsContext.restoreGraphicsState()
    return rep


def save_png(rep, path: Path):
    data = rep.representationUsingType_properties_(NSPNGFileType, {})
    data.writeToFile_atomically_(str(path), True)


def main():
    OUT.mkdir(exist_ok=True)
    save_png(draw(1024), OUT / "echowrite.png")
    with tempfile.TemporaryDirectory() as td:
        iconset = Path(td) / "echowrite.iconset"
        iconset.mkdir()
        for base in (16, 32, 128, 256, 512):
            save_png(draw(base), iconset / f"icon_{base}x{base}.png")
            save_png(draw(base * 2), iconset / f"icon_{base}x{base}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(OUT / "echowrite.icns")], check=True)
    print(f"wrote {OUT / 'echowrite.png'} and {OUT / 'echowrite.icns'}")


if __name__ == "__main__":
    main()
