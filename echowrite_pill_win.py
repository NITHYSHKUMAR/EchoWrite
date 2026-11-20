"""
Windows dictation pill: the same recording indicator as the macOS one
(echowrite_dictation.DictationPill) — a small dark capsule at the bottom of
the screen with the mouse. Listening = waveform bars that follow your voice;
hands-free adds a pulsing red dot; transcribing = a wave of dots; hints and
results show as text.

How it's drawn: a layered, topmost, tool window that never activates and is
click-through (the paste must land in the app you're typing in), excluded
from screen capture (like the Mac panel's NSWindowSharingNone). Each frame is
rendered with Pillow (supersampled for smooth edges) and handed to
UpdateLayeredWindow with per-pixel alpha. One thread owns the window and
animates at ~60 fps only while it's visible.

The animation model mirrors EchoWritePillView.tick_ / drawRect_ on macOS so
both platforms look and move the same. Same API as DictationPill:
set_state(), level(), flash(), close() — callable from any thread.
"""

from __future__ import annotations

import ctypes
import math
import os
import random
import threading
import time
from ctypes import wintypes

BARS = 13
ENV = [math.exp(-((i - (BARS - 1) / 2) / 3.6) ** 2) for i in range(BARS)]   # taller in the middle
WIDTH, HEIGHT, MARGIN = 420.0, 62.0, 26.0       # panel, in 96-dpi pixels (as on the Mac, in points)
W_LISTEN, W_LOCKED, W_BUSY = 116.0, 134.0, 80.0
SS = 3                                          # supersampling for the capsule layer
CAPSULE_RGB = (18, 18, 20)                      # 0.07, 0.07, 0.08
RED = (255, 69, 59)                             # 1.0, 0.27, 0.23

_SYMBOL_FONTS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguisym.ttf"),
                 "/System/Library/Fonts/Apple Symbols.ttf"]
_FONT_PATHS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", f)
               for f in ("seguisb.ttf", "segoeui.ttf", "arial.ttf")] + [
    "/System/Library/Fonts/Supplemental/Arial.ttf"]        # previews rendered on a Mac (tests)


class PillModel:
    """Animation state (no drawing, no OS calls) — EchoWritePillView's model."""

    def __init__(self) -> None:
        self.mode = "hidden"            # hidden | listening | locked | transcribing | text
        self.text = ""
        self.alpha = 0.0
        self.alpha_target = 0.0
        self.scale = 0.86
        self.cur_w = 64.0
        self.target_w = 64.0
        self.level = 0.0
        self.level_target = 0.0
        self.bars = [0.0] * BARS
        self.jit = [random.uniform(0.85, 1.15) for _ in range(BARS)]
        self.t0 = time.monotonic()

    def tick(self) -> None:
        t = time.monotonic() - self.t0
        self.alpha += (self.alpha_target - self.alpha) * 0.28
        self.scale += ((1.0 if self.alpha_target else 0.9) - self.scale) * 0.25
        self.cur_w += (self.target_w - self.cur_w) * 0.24
        rise = self.level_target > self.level
        self.level += (self.level_target - self.level) * (0.5 if rise else 0.12)
        self.level_target *= 0.93
        for i in range(BARS):
            if self.mode in ("listening", "locked"):
                wave = 0.55 + 0.45 * math.sin(t * 7.5 + i * 0.85) * math.sin(t * 2.3 + i * 0.4)
                idle = 0.10 + 0.05 * math.sin(t * 3.0 + i * 0.6)
                target = max(idle, min(1.0, self.level * ENV[i] * self.jit[i] * (0.5 + 0.5 * wave) * 1.15))
            else:
                target = 0.0
            k = 0.45 if target > self.bars[i] else 0.18
            self.bars[i] += (target - self.bars[i]) * k
        if self.alpha_target == 0.0 and self.alpha < 0.02:
            self.alpha = 0.0


class Renderer:
    """PillModel -> RGBA image of the whole panel at `dpi_scale`."""

    def __init__(self, dpi_scale: float = 1.0) -> None:
        from PIL import ImageFont
        self.s = dpi_scale
        self.W, self.H = int(round(WIDTH * dpi_scale)), int(round(HEIGHT * dpi_scale))
        path = next((p for p in _FONT_PATHS if os.path.exists(p)), None)
        size = 12.5 * dpi_scale
        self.font = ImageFont.truetype(path, size) if path else ImageFont.load_default()
        self.font_ss = ImageFont.truetype(path, size * SS) if path else self.font
        sym = next((p for p in _SYMBOL_FONTS if os.path.exists(p)), None)
        self.sym_ss = ImageFont.truetype(sym, size * SS) if sym else self.font_ss
        self._shadow_cache: dict = {}

    def text_width(self, text: str) -> float:
        """In 96-dpi units, like NSAttributedString.size().width in points."""
        return self.font.getlength(text) / self.s

    def _shadow(self, w: int, h: int):
        from PIL import Image, ImageDraw, ImageFilter
        key = (w, h)
        if key not in self._shadow_cache:
            pad = int(14 * self.s)
            m = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
            ImageDraw.Draw(m).rounded_rectangle((pad, pad, pad + w - 1, pad + h - 1), radius=h / 2, fill=255)
            self._shadow_cache[key] = (m.filter(ImageFilter.GaussianBlur(6 * self.s)), pad)
            if len(self._shadow_cache) > 64:
                self._shadow_cache.pop(next(iter(self._shadow_cache)))
        return self._shadow_cache[key]

    def render(self, m: PillModel):
        from PIL import Image, ImageDraw
        s = self.s
        img = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        if m.alpha <= 0.0:
            return img
        a = max(0.0, min(1.0, m.alpha))
        h = 34.0 * m.scale
        w = max(h, m.cur_w * m.scale)
        x = (WIDTH - w) / 2
        y = HEIGHT - 14.0 - (34.0 - h) / 2 - h            # top edge, y-down (macOS: 14 pt from the bottom)
        X, Y, Wp, Hp = int(round(x * s)), int(round(y * s)), max(2, int(round(w * s))), max(2, int(round(h * s)))

        # soft shadow, 3 pt below
        sh, pad = self._shadow(Wp, Hp)
        black = Image.new("RGBA", sh.size, (0, 0, 0, 255))
        black.putalpha(sh.point(lambda v: int(v * 0.35 * a)))
        img.alpha_composite(black, (X - pad, Y - pad + int(round(3 * s))))

        # capsule + content, supersampled
        L = Image.new("RGBA", (Wp * SS, Hp * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(L)
        k = s * SS                                   # 96-dpi unit -> layer pixels
        r = Hp * SS / 2
        d.rounded_rectangle((0, 0, Wp * SS - 1, Hp * SS - 1), radius=r,
                            fill=CAPSULE_RGB + (int(255 * 0.92 * a),),
                            outline=(255, 255, 255, int(255 * 0.13 * a)), width=max(1, int(round(1 * k))))
        cy = Hp * SS / 2
        t = time.monotonic() - m.t0
        if m.mode in ("listening", "locked"):
            if m.mode == "locked":                   # hands-free: pulsing red dot
                left = 16 * m.scale * k
                rr = 3.6 * m.scale * k
                da = (0.85 + 0.15 * math.sin(t * 4.0)) * a
                d.ellipse((left - rr, cy - rr, left + rr, cy + rr), fill=RED + (int(255 * da),))
            bw, gap = 3.0 * m.scale * k, 3.0 * m.scale * k
            total = BARS * bw + (BARS - 1) * gap
            bx = (Wp * SS - total) / 2 + (8 * m.scale * k if m.mode == "locked" else 0)
            col = (255, 255, 255, int(255 * 0.95 * a))
            for i in range(BARS):
                bh = max(bw, (3.0 + 17.0 * m.bars[i]) * m.scale * k)
                x0 = bx + i * (bw + gap)
                d.rounded_rectangle((x0, cy - bh / 2, x0 + bw, cy + bh / 2), radius=bw / 2, fill=col)
        elif m.mode == "transcribing":               # thinking: a wave across 5 dots
            n, dd, gap = 5, 4.6 * m.scale * k, 5.0 * m.scale * k
            total = n * dd + (n - 1) * gap
            bx = (Wp * SS - total) / 2
            for i in range(n):
                ph = 0.5 + 0.5 * math.sin(t * 6.0 - i * 0.9)
                dy = -3.5 * m.scale * k * ph         # rises (y-down)
                x0 = bx + i * (dd + gap)
                y0 = cy - dd / 2 + dy + 1.5 * k
                d.ellipse((x0, y0, x0 + dd, y0 + dd), fill=(255, 255, 255, int(255 * (0.35 + 0.6 * ph) * a)))
        elif m.mode == "text" and m.text and m.cur_w > m.target_w * 0.8:
            # runs of symbol characters (the ✓) use the symbol font
            runs, cur, cur_sym = [], "", None
            for ch in m.text:
                is_sym = ord(ch) >= 0x2190
                if cur and is_sym != cur_sym:
                    runs.append((cur, cur_sym))
                    cur = ""
                cur, cur_sym = cur + ch, is_sym
            if cur:
                runs.append((cur, cur_sym))
            widths = [(self.sym_ss if sy else self.font_ss).getlength(tx) for tx, sy in runs]
            tw = sum(widths)
            if tw < (w - 20) * k:
                tx0 = (Wp * SS - tw) / 2
                for (tx, sy), wd in zip(runs, widths):
                    d.text((tx0, cy), tx, font=self.sym_ss if sy else self.font_ss, anchor="lm",
                           fill=(255, 255, 255, int(255 * 0.92 * a)))
                    tx0 += wd
        img.alpha_composite(L.resize((Wp, Hp), Image.LANCZOS), (X, Y))
        return img


# ---------------------------------------------------------------------------
# Win32 plumbing
# ---------------------------------------------------------------------------

if os.name == "nt":                             # the window part; the renderer works anywhere
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WS_POPUP = 0x80000000
    WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_LAYERED = 0x8, 0x80, 0x80000
    WS_EX_TRANSPARENT, WS_EX_NOACTIVATE = 0x20, 0x08000000
    SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
    HWND_TOPMOST = wintypes.HWND(-1)
    SWP_NOSIZE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x10, 0x40
    ULW_ALPHA, AC_SRC_OVER, AC_SRC_ALPHA = 0x2, 0x0, 0x1
    WDA_EXCLUDEFROMCAPTURE = 0x11
    PM_REMOVE = 0x1
    MONITOR_DEFAULTTONEAREST = 0x2
    CLASS_NAME = "EchoWritePill"

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]


    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]


    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                           ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                           wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
                                    wintypes.UINT]
    user32.GetDC.restype = wintypes.HDC
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                       ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]


    @WNDPROC
    def _wndproc(hwnd, msg, wparam, lparam):
        WM_MOUSEACTIVATE, MA_NOACTIVATE = 0x21, 3
        if msg == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def _dpi_scale() -> float:
    try:
        return max(1.0, user32.GetDpiForSystem() / 96.0)
    except Exception:  # noqa: BLE001 — older Windows
        return 1.0


def to_bgra_premultiplied(img) -> bytes:
    """PIL RGBA -> premultiplied BGRA bytes, top-down (what UpdateLayeredWindow wants)."""
    import numpy as np
    a = np.asarray(img, dtype=np.uint16)
    out = np.empty(a.shape, np.uint8)
    alpha = a[..., 3]
    out[..., 0] = (a[..., 2] * alpha + 127) // 255
    out[..., 1] = (a[..., 1] * alpha + 127) // 255
    out[..., 2] = (a[..., 0] * alpha + 127) // 255
    out[..., 3] = alpha
    return out.tobytes()


class WinPill:
    """DictationPill for Windows. Thread-safe: the app thread calls the API,
    the pill thread owns the window and draws."""

    def __init__(self) -> None:
        self.state = "idle"
        self.model = PillModel()
        self.renderer = Renderer(_dpi_scale())
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._hide_at = 0.0
        self._flash_until = 0.0
        self._visible = False
        self._quit = False
        self.hwnd = None
        self.frames = 0
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="echowrite-pill", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    # -- API (any thread) --
    def set_state(self, state: str) -> None:
        with self._lock:
            if state in ("listening", "locked", "transcribing"):
                self._flash_until = 0.0
            self.state = state
            self._hide_at = 0.0
            if state == "listening":
                self._show("listening", W_LISTEN)
            elif state == "locked":
                self._show("locked", W_LOCKED)
            elif state == "transcribing":
                self.model.level_target = 0.0
                self._show("transcribing", W_BUSY)
            elif state == "idle":
                self._hide_at = time.monotonic() + max(0.12, self._flash_until - time.monotonic())
        self._wake.set()

    def level(self, rms: float) -> None:
        if self.state in ("listening", "locked"):
            with self._lock:
                self.model.level_target = max(self.model.level_target,
                                              min(1.0, (max(rms, 0.0) / 0.09) ** 0.6))

    def flash(self, text: str, seconds: float = 2.2) -> None:
        with self._lock:
            self._flash_until = time.monotonic() + seconds
            self._show("text", min(WIDTH - 24, self.renderer.text_width(text) + 36), text)
            self._hide_at = time.monotonic() + seconds
        self._wake.set()

    def close(self) -> None:
        with self._lock:
            self.model.alpha_target = 0.0
            self._hide_at = 0.0
        self._wake.set()

    def shutdown(self) -> None:
        self._quit = True
        self._wake.set()

    # -- internals (lock held) --
    def _show(self, mode: str, width: float, text: str = "") -> None:
        m = self.model
        if not self._visible or m.alpha_target == 0.0:
            if not self._visible:
                m.cur_w, m.scale = width * 0.6, 0.86       # grow in
            m.alpha = max(m.alpha, 0.05)
            self._want_place = True
        m.mode, m.text, m.target_w, m.alpha_target = mode, text, width, 1.0

    # -- pill thread --
    def _run(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = _wndproc
        wc.hInstance = hinst
        wc.lpszClassName = CLASS_NAME
        user32.RegisterClassW(ctypes.byref(wc))        # fails harmlessly if already registered
        ex = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
        self.hwnd = user32.CreateWindowExW(ex, CLASS_NAME, "EchoWrite dictation", WS_POPUP,
                                           0, 0, self.renderer.W, self.renderer.H, None, None, hinst, None)
        if not os.environ.get("ECHOWRITE_PILL_CAPTURABLE"):     # tests screenshot it
            try:
                user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE)   # not in screen shares
            except Exception:  # noqa: BLE001
                pass
        self._want_place = False
        self._ready.set()
        msg = wintypes.MSG()
        while not self._quit:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            with self._lock:
                if self._hide_at and time.monotonic() >= self._hide_at:
                    self._hide_at = 0.0
                    self.model.alpha_target = 0.0
                active = self.model.alpha_target > 0.0 or self.model.alpha > 0.0
                if active:
                    if self._want_place or not self._visible:
                        self._place()
                        self._want_place = False
                    self.model.tick()
                    img = self.renderer.render(self.model)
                    done = self.model.alpha == 0.0 and self.model.alpha_target == 0.0
            if active:
                self._present(img)
                self.frames += 1
                if not self._visible:
                    user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
                    user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                        SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW | 0x2)  # SWP_NOMOVE
                    self._visible = True
                if done:
                    user32.ShowWindow(self.hwnd, SW_HIDE)
                    self._visible = False
                    self.model.mode = "hidden"
                time.sleep(1 / 60)
            else:
                self._wake.wait(0.25)
                self._wake.clear()
        user32.DestroyWindow(self.hwnd)

    def _place(self) -> None:
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST), ctypes.byref(mi))
        work = mi.rcWork
        self._pos = (work.left + (work.right - work.left - self.renderer.W) // 2,
                     work.bottom - int(MARGIN * self.renderer.s) - self.renderer.H)

    def _present(self, img) -> None:
        w, h = img.size
        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth, bmi.biHeight = w, -h            # top-down
        bmi.biPlanes, bmi.biBitCount = 1, 32
        bits = ctypes.c_void_p()
        dib = gdi32.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        try:
            data = to_bgra_premultiplied(img)
            ctypes.memmove(bits, data, len(data))
            old = gdi32.SelectObject(mem, dib)
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            pos = wintypes.POINT(*self._pos)
            size = wintypes.SIZE(w, h)
            src = wintypes.POINT(0, 0)
            user32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(pos), ctypes.byref(size), mem,
                                       ctypes.byref(src), 0, ctypes.byref(blend), ULW_ALPHA)
            gdi32.SelectObject(mem, old)
        finally:
            gdi32.DeleteObject(dib)
            gdi32.DeleteDC(mem)
            user32.ReleaseDC(None, screen)

    @property
    def visible(self) -> bool:
        return bool(self.hwnd and user32.IsWindowVisible(self.hwnd))
