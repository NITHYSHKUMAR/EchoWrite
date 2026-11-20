"""
Key probe: what does a key actually send to macOS?

    ./venv/bin/python tools/keyprobe.py [seconds]

For ~15 s, prints every key event from two levels while you press keys:
  [event] the normal keyboard events apps see (CGEventTap, needs Accessibility)
  [hid]   the raw USB/Bluetooth reports from each keyboard (IOHIDManager,
          needs Input Monitoring — macOS asks the first time)
Use it to see whether an external keyboard's fn key (e.g. Logitech) reaches
macOS at all, and if so how, so EchoWrite can use it. Read-only: nothing is
swallowed, changed, logged to disk or sent anywhere. Key *contents* of normal
typing are shown as key codes, so avoid typing passwords while it runs.
"""

from __future__ import annotations

import ctypes
import sys
import time

DURATION = float(sys.argv[1]) if len(sys.argv) > 1 else 15.0

cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
iokit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
vp = ctypes.c_void_p

cf.CFRunLoopGetCurrent.restype = vp
cf.CFRunLoopRunInMode.argtypes = [vp, ctypes.c_double, ctypes.c_bool]
cf.CFRunLoopAddSource.argtypes = [vp, vp, vp]
cf.CFMachPortCreateRunLoopSource.argtypes = [vp, vp, ctypes.c_long]
cf.CFMachPortCreateRunLoopSource.restype = vp
kDefaultMode = vp.in_dll(cf, "kCFRunLoopDefaultMode")
kCommonModes = vp.in_dll(cf, "kCFRunLoopCommonModes")

# --- level 1: CGEvent (what apps see) --------------------------------------
TAPCB = ctypes.CFUNCTYPE(vp, vp, ctypes.c_uint32, vp, vp)
cg.CGEventTapCreate.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint64, TAPCB, vp]
cg.CGEventTapCreate.restype = vp
cg.CGEventGetFlags.argtypes = [vp]
cg.CGEventGetFlags.restype = ctypes.c_uint64
cg.CGEventGetIntegerValueField.argtypes = [vp, ctypes.c_uint32]
cg.CGEventGetIntegerValueField.restype = ctypes.c_int64
cg.CGEventTapEnable.argtypes = [vp, ctypes.c_bool]
NAMES = {10: "keyDown", 11: "keyUp", 12: "flagsChanged", 14: "systemDefined"}
FLAGS = [(0x800000, "fn"), (0x100000, "cmd"), (0x80000, "opt"), (0x40000, "ctrl"), (0x20000, "shift")]


def on_event(_proxy, etype, event, _info):
    if etype in NAMES:
        code = cg.CGEventGetIntegerValueField(event, 9)
        flags = cg.CGEventGetFlags(event)
        names = "+".join(n for bit, n in FLAGS if flags & bit) or "-"
        print(f"  [event] {NAMES[etype]:13} keycode={code:<4} flags={names}", flush=True)
    return event


tap_cb = TAPCB(on_event)
mask = (1 << 10) | (1 << 11) | (1 << 12) | (1 << 14)
port = cg.CGEventTapCreate(1, 0, 1, mask, tap_cb, None)   # session, head, listen-only
loop = cf.CFRunLoopGetCurrent()
if port:
    cf.CFRunLoopAddSource(loop, cf.CFMachPortCreateRunLoopSource(None, port, 0), kCommonModes)
    cg.CGEventTapEnable(port, True)
else:
    print("  [event] unavailable — give your terminal Accessibility permission", flush=True)

# --- level 2: raw HID reports ---------------------------------------------
HIDCB = ctypes.CFUNCTYPE(None, vp, ctypes.c_int32, vp, vp)
iokit.IOHIDManagerCreate.argtypes = [vp, ctypes.c_uint32]
iokit.IOHIDManagerCreate.restype = vp
iokit.IOHIDManagerSetDeviceMatching.argtypes = [vp, vp]
iokit.IOHIDManagerRegisterInputValueCallback.argtypes = [vp, HIDCB, vp]
iokit.IOHIDManagerScheduleWithRunLoop.argtypes = [vp, vp, vp]
iokit.IOHIDManagerOpen.argtypes = [vp, ctypes.c_uint32]
iokit.IOHIDManagerOpen.restype = ctypes.c_int32
iokit.IOHIDValueGetElement.argtypes = [vp]
iokit.IOHIDValueGetElement.restype = vp
iokit.IOHIDValueGetIntegerValue.argtypes = [vp]
iokit.IOHIDValueGetIntegerValue.restype = ctypes.c_long
iokit.IOHIDElementGetUsagePage.argtypes = [vp]
iokit.IOHIDElementGetUsagePage.restype = ctypes.c_uint32
iokit.IOHIDElementGetUsage.argtypes = [vp]
iokit.IOHIDElementGetUsage.restype = ctypes.c_uint32
iokit.IOHIDElementGetDevice.argtypes = [vp]
iokit.IOHIDElementGetDevice.restype = vp
iokit.IOHIDDeviceGetProperty.argtypes = [vp, vp]
iokit.IOHIDDeviceGetProperty.restype = vp


def product(dev) -> str:
    try:
        import objc
        from Foundation import NSString
        key = NSString.stringWithString_("Product")
        ref = iokit.IOHIDDeviceGetProperty(dev, objc.pyobjc_id(key))
        return str(objc.objc_object(c_void_p=ref)) if ref else "?"
    except Exception:  # noqa: BLE001
        return "?"


_names: dict = {}
PAGES = {0x07: "keyboard", 0x0C: "consumer", 0xFF: "apple-vendor"}


def on_hid(_ctx, _res, _sender, value):
    el = iokit.IOHIDValueGetElement(value)
    page, usage = iokit.IOHIDElementGetUsagePage(el), iokit.IOHIDElementGetUsage(el)
    v = iokit.IOHIDValueGetIntegerValue(value)
    if page in (0x01, 0x09, 0x0D) or usage in (0xFFFFFFFF, 0x0) or (page == 0x07 and usage in (0x1, 0x3)):
        return                                    # pointer motion / buttons / array noise
    dev = iokit.IOHIDElementGetDevice(el)
    name = _names.get(dev) or _names.setdefault(dev, product(dev))
    kind = PAGES.get(page, "vendor" if page >= 0xFF00 else f"page {page:#x}")
    print(f"  [hid]   {name[:28]:28} {kind:12} usage={usage:#06x} value={v}", flush=True)


hid_cb = HIDCB(on_hid)
mgr = iokit.IOHIDManagerCreate(None, 0)
iokit.IOHIDManagerSetDeviceMatching(mgr, None)
iokit.IOHIDManagerRegisterInputValueCallback(mgr, hid_cb, None)
iokit.IOHIDManagerScheduleWithRunLoop(mgr, loop, kDefaultMode)
rc = iokit.IOHIDManagerOpen(mgr, 0)
if rc != 0:
    print(f"  [hid]   unavailable (IOReturn {rc & 0xFFFFFFFF:#x}) — allow your terminal in System Settings → "
          "Privacy & Security → Input Monitoring, then run again", flush=True)

print(f"Listening for {DURATION:.0f} s. Press, one at a time with a pause between:\n"
      "  1) the Logitech fn key (left), 2) the Logitech fn key (right), 3) Right Option\n", flush=True)
end = time.time() + DURATION
while time.time() < end:
    cf.CFRunLoopRunInMode(kDefaultMode, 0.25, False)
print("\nDone.")
