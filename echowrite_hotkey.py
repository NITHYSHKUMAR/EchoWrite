"""
System-wide hotkeys via Carbon's RegisterEventHotKey, called through ctypes.

Carbon hotkeys need no Accessibility / Input Monitoring permission (unlike
NSEvent global monitors) and are delivered on the main run loop, so the
callbacks run on the same thread as rumps/AppKit — safe to touch UI from.
"""

from __future__ import annotations

import ctypes

_carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p,
                            ctypes.c_void_p)

_carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
_carbon.InstallEventHandler.argtypes = [
    ctypes.c_void_p, _HANDLER, ctypes.c_uint32,
    ctypes.POINTER(_EventTypeSpec), ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
_carbon.InstallEventHandler.restype = ctypes.c_int32
_carbon.RegisterEventHotKey.argtypes = [
    ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID, ctypes.c_void_p,
    ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
]
_carbon.RegisterEventHotKey.restype = ctypes.c_int32
_carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
_carbon.GetEventParameter.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
    ctypes.POINTER(ctypes.c_uint32), ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p,
]
_carbon.GetEventParameter.restype = ctypes.c_int32


def _fourcc(s: str) -> int:
    return int.from_bytes(s.encode("ascii"), "big")


_SIGNATURE = _fourcc("mtcp")
_K_EVENT_CLASS_KEYBOARD = _fourcc("keyb")
_K_EVENT_HOTKEY_PRESSED = 5
_K_EVENT_PARAM_DIRECT_OBJECT = _fourcc("----")
_TYPE_EVENT_HOTKEY_ID = _fourcc("hkid")

CMD, SHIFT, OPTION, CONTROL = 1 << 8, 1 << 9, 1 << 11, 1 << 12

# kVK_ANSI_* virtual key codes (layout-independent physical keys).
KEYCODES = {
    "A": 0, "S": 1, "D": 2, "F": 3, "H": 4, "G": 5, "Z": 6, "X": 7, "C": 8,
    "V": 9, "B": 11, "Q": 12, "W": 13, "E": 14, "R": 15, "Y": 16, "T": 17,
    "O": 31, "U": 32, "I": 34, "P": 35, "L": 37, "J": 38, "K": 40, "N": 45,
    "M": 46,
}


def describe(mods: int, key: str) -> str:
    s = ""
    if mods & CONTROL:
        s += "⌃"
    if mods & OPTION:
        s += "⌥"
    if mods & SHIFT:
        s += "⇧"
    if mods & CMD:
        s += "⌘"
    return s + key


class HotkeyManager:
    """Register (mods, key) -> callback. Keep the instance alive for as long
    as the hotkeys should work: it owns the ctypes callback trampoline."""

    def __init__(self) -> None:
        self._callbacks: dict[int, callable] = {}
        self._refs: list[ctypes.c_void_p] = []
        self._next_id = 1
        self._handler = _HANDLER(self._on_event)
        spec = _EventTypeSpec(_K_EVENT_CLASS_KEYBOARD, _K_EVENT_HOTKEY_PRESSED)
        self._handler_ref = ctypes.c_void_p()
        err = _carbon.InstallEventHandler(
            _carbon.GetApplicationEventTarget(), self._handler, 1,
            ctypes.byref(spec), None, ctypes.byref(self._handler_ref),
        )
        if err != 0:
            raise OSError(f"InstallEventHandler failed: {err}")

    def register(self, mods: int, key: str, callback) -> bool:
        hk_id = self._next_id
        self._next_id += 1
        ref = ctypes.c_void_p()
        err = _carbon.RegisterEventHotKey(
            KEYCODES[key.upper()], mods, _EventHotKeyID(_SIGNATURE, hk_id),
            _carbon.GetApplicationEventTarget(), 0, ctypes.byref(ref),
        )
        if err != 0:
            return False  # usually: combo already taken by another app
        self._callbacks[hk_id] = callback
        self._refs.append(ref)
        return True

    def unregister_all(self) -> None:
        for ref in self._refs:
            _carbon.UnregisterEventHotKey(ref)
        self._refs.clear()
        self._callbacks.clear()

    def _on_event(self, _next_handler, event, _user_data) -> int:
        hk = _EventHotKeyID()
        err = _carbon.GetEventParameter(
            event, _K_EVENT_PARAM_DIRECT_OBJECT, _TYPE_EVENT_HOTKEY_ID, None,
            ctypes.sizeof(hk), None, ctypes.byref(hk),
        )
        if err == 0 and hk.signature == _SIGNATURE:
            cb = self._callbacks.get(hk.id)
            if cb is not None:
                try:
                    cb()
                except Exception as e:  # noqa: BLE001 — never unwind into Carbon
                    print(f"hotkey callback failed: {e}")
        return 0
