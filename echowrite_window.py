"""
Main app window for EchoWrite: a native NSWindow hosting the local web UI in
ui/ (WKWebView), with a translucent sidebar material behind it.

The UI talks to Python through one WKScriptMessageHandler ("echowrite"):
  JS  -> Python : postMessage(JSON {id, cmd, args})
  Python -> JS  : echowrite._reply(id, ok, payload) / echowrite._event(name, data)
All callbacks arrive on the main thread, so handlers may touch AppKit.

Nothing here loads remote content: the page is a file:// URL and the web
view is only granted read access to the project directory (UI + recordings,
so <audio> can play WAVs directly).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import objc
from AppKit import (
    NSApp,
    NSApplicationActivationPolicyAccessory,
    NSApplicationActivationPolicyRegular,
    NSBackingStoreBuffered,
    NSImage,
    NSMakeRect,
    NSMenu,
    NSMenuItem,
    NSScreen,
    NSView,
    NSVisualEffectView,
    NSWindow,
    NSWindowStyleMaskClosable,
    NSWindowStyleMaskFullSizeContentView,
    NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskResizable,
    NSWindowStyleMaskTitled,
)
from Foundation import NSURL, NSObject
from WebKit import WKWebView, WKWebViewConfiguration

_NS_WINDOW_TITLE_HIDDEN = 1
_NS_VISUAL_EFFECT_MATERIAL_SIDEBAR = 7
_NS_VISUAL_EFFECT_BLENDING_BEHIND_WINDOW = 0
_NS_VISUAL_EFFECT_STATE_FOLLOWS_WINDOW = 0
_AUTORESIZE_WIDTH_HEIGHT = 0x12
_AUTORESIZE_WIDTH = 0x02
_AUTORESIZE_MIN_Y_MARGIN = 0x08   # keep pinned to the top edge on resize
# Height of the draggable title-bar strip. ui/styles.css keeps the top 30px
# free of controls (topbar padding-top) so nothing clickable sits under it.
_DRAG_STRIP_H = 28.0

# Objective-C class names are process-global and can only be registered once
# (see the same pattern in echowrite_menubar._live_window_delegate_class).
_CLASSES = None


def _classes():
    global _CLASSES
    if _CLASSES is None:
        class EchoWriteBridgeHandler(
            NSObject, protocols=[objc.protocolNamed("WKScriptMessageHandler")]
        ):
            def userContentController_didReceiveScriptMessage_(  # noqa: N802
                self, _controller, message
            ):
                outer = getattr(self, "outer", None)
                if outer is not None:
                    outer._on_message(message.body())

        class EchoWriteWindowDelegate(NSObject):
            def windowWillClose_(self, _notification):  # noqa: N802
                outer = getattr(self, "outer", None)
                if outer is not None:
                    outer._on_close()

        class EchoWriteMenuTarget(NSObject):
            def fire_(self, sender):
                cb = getattr(self, "callbacks", {}).get(sender.tag())
                if cb is not None:
                    cb()

        # The web view fills the window under the transparent title bar and
        # swallows mouse-downs there, so the window couldn't be dragged. This
        # strip sits on top of the web view and drags/zooms the window like
        # a real title bar.
        class EchoWriteDragStrip(NSView):
            def mouseDownCanMoveWindow(self):  # noqa: N802
                return True

            def acceptsFirstMouse_(self, _event):  # noqa: N802
                return True

            def mouseDown_(self, event):  # noqa: N802
                win = self.window()
                if event.clickCount() >= 2:
                    win.performZoom_(None)
                else:
                    win.performWindowDragWithEvent_(event)

        _CLASSES = (EchoWriteBridgeHandler, EchoWriteWindowDelegate,
                    EchoWriteMenuTarget, EchoWriteDragStrip)
    return _CLASSES


class MainWindow:
    def __init__(self, ui_dir: Path, read_root: Path, handler, *,
                 on_quit=None, icon_path: Path | None = None) -> None:
        """handler(cmd: str, args: dict) -> JSON-serialisable result."""
        self._handler = handler
        self._on_quit = on_quit
        self._ready = False
        self._queued: list[str] = []
        self.visible = False

        bridge_cls, delegate_cls, target_cls, strip_cls = _classes()

        cfg = WKWebViewConfiguration.alloc().init()
        self._bridge = bridge_cls.alloc().init()
        self._bridge.outer = self
        cfg.userContentController().addScriptMessageHandler_name_(
            self._bridge, "echowrite"
        )
        if os.environ.get("ECHOWRITE_DEBUG"):
            cfg.preferences().setValue_forKey_(True, "developerExtrasEnabled")

        screen = NSScreen.mainScreen().visibleFrame()
        w, h = 1180.0, 780.0
        rect = NSMakeRect(
            screen.origin.x + (screen.size.width - w) / 2,
            screen.origin.y + (screen.size.height - h) / 2, w, h,
        )
        style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                 | NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable
                 | NSWindowStyleMaskFullSizeContentView)
        win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, style, NSBackingStoreBuffered, False
        )
        win.setTitle_("EchoWrite")
        win.setTitlebarAppearsTransparent_(True)
        win.setTitleVisibility_(_NS_WINDOW_TITLE_HIDDEN)
        win.setMinSize_((920.0, 600.0))
        win.setReleasedWhenClosed_(False)
        win.setFrameAutosaveName_("echowriteMainWindow")
        self.window = win

        # Translucent material behind the whole window; the web page paints
        # an opaque main pane and leaves the sidebar transparent over it.
        effect = NSVisualEffectView.alloc().initWithFrame_(
            win.contentView().bounds()
        )
        effect.setMaterial_(_NS_VISUAL_EFFECT_MATERIAL_SIDEBAR)
        effect.setBlendingMode_(_NS_VISUAL_EFFECT_BLENDING_BEHIND_WINDOW)
        effect.setState_(_NS_VISUAL_EFFECT_STATE_FOLLOWS_WINDOW)
        effect.setAutoresizingMask_(_AUTORESIZE_WIDTH_HEIGHT)
        win.setContentView_(effect)

        web = WKWebView.alloc().initWithFrame_configuration_(
            effect.bounds(), cfg
        )
        web.setAutoresizingMask_(_AUTORESIZE_WIDTH_HEIGHT)
        web.setValue_forKey_(False, "drawsBackground")
        effect.addSubview_(web)
        self.web = web

        bounds = effect.bounds()
        strip = strip_cls.alloc().initWithFrame_(NSMakeRect(
            0, bounds.size.height - _DRAG_STRIP_H, bounds.size.width, _DRAG_STRIP_H
        ))
        strip.setAutoresizingMask_(_AUTORESIZE_WIDTH | _AUTORESIZE_MIN_Y_MARGIN)
        effect.addSubview_(strip)   # added last = above the web view

        self._delegate = delegate_cls.alloc().init()
        self._delegate.outer = self
        win.setDelegate_(self._delegate)

        self._menu_target = target_cls.alloc().init()
        self._menu_target.callbacks = {}
        self._icon = (NSImage.alloc().initWithContentsOfFile_(str(icon_path))
                      if icon_path and icon_path.exists() else None)

        page = NSURL.fileURLWithPath_(str(ui_dir / "index.html"))
        root = NSURL.fileURLWithPath_isDirectory_(str(read_root), True)
        web.loadFileURL_allowingReadAccessToURL_(page, root)

    # ---------- visibility ----------

    def show(self) -> None:
        # Regular policy while the window is up: Dock icon, Cmd-Tab, and a
        # real main menu (so Cmd-C / Cmd-W / Cmd-Q work inside the web view).
        NSApp.setActivationPolicy_(NSApplicationActivationPolicyRegular)
        if self._icon is not None:
            NSApp.setApplicationIconImage_(self._icon)
        self._install_main_menu()
        self.window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)
        self.visible = True

    def _on_close(self) -> None:
        self.visible = False
        # Back to a menu-bar-only app.
        NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)

    # ---------- main menu ----------

    def _item(self, title, action=None, key="", cb=None):
        if cb is not None:
            tag = len(self._menu_target.callbacks) + 1
            self._menu_target.callbacks[tag] = cb
            it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                title, "fire:", key)
            it.setTarget_(self._menu_target)
            it.setTag_(tag)
            return it
        return NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            title, action, key)

    def _install_main_menu(self) -> None:
        if getattr(self, "_menu_installed", False):
            return
        self._menu_installed = True
        self._menu_target.callbacks = {}
        bar = NSMenu.alloc().init()

        def submenu(title, items):
            top = NSMenuItem.alloc().init()
            m = NSMenu.alloc().initWithTitle_(title)
            for it in items:
                m.addItem_(it if it is not None else NSMenuItem.separatorItem())
            top.setSubmenu_(m)
            bar.addItem_(top)

        submenu("EchoWrite", [
            self._item("Settings…", key=",",
                       cb=lambda: self.push("navigate", {"view": "settings"})),
            None,
            self._item("Hide EchoWrite", "hide:", "h"),
            None,
            self._item("Quit EchoWrite", key="q", cb=self._quit),
        ])
        submenu("Edit", [
            self._item("Undo", "undo:", "z"),
            self._item("Redo", "redo:", "Z"),
            None,
            self._item("Cut", "cut:", "x"),
            self._item("Copy", "copy:", "c"),
            self._item("Paste", "paste:", "v"),
            self._item("Select All", "selectAll:", "a"),
            None,
            self._item("Find…", key="f",
                       cb=lambda: self.push("focusSearch", {})),
        ])
        submenu("Window", [
            self._item("Minimize", "performMiniaturize:", "m"),
            self._item("Close", "performClose:", "w"),
        ])
        NSApp.setMainMenu_(bar)

    def _quit(self) -> None:
        if self._on_quit is not None:
            self._on_quit()

    # ---------- bridge ----------

    def _eval(self, js: str) -> None:
        if not self._ready:
            self._queued.append(js)
            return
        self.web.evaluateJavaScript_completionHandler_(js, None)

    def push(self, event: str, payload) -> None:
        self._eval(f"window.echowrite&&echowrite._event({json.dumps(event)},"
                   f"{json.dumps(payload)})")

    def _on_message(self, body) -> None:
        try:
            msg = json.loads(str(body))
            mid, cmd, args = msg.get("id"), msg.get("cmd"), msg.get("args") or {}
        except (ValueError, AttributeError):
            return
        if cmd == "ready":
            self._ready = True
            queued, self._queued = self._queued, []
            for js in queued:
                self.web.evaluateJavaScript_completionHandler_(js, None)
        try:
            result, ok = self._handler(cmd, args), True
        except Exception as e:  # noqa: BLE001 — surface errors to the UI
            result, ok = str(e) or e.__class__.__name__, False
            print(f"ui command {cmd!r} failed: {e!r}", file=sys.stderr)
        try:
            payload = json.dumps(result)
        except (TypeError, ValueError) as e:   # a handler returned a Path / numpy value
            payload, ok = json.dumps(f"internal error: {e}"), False
            print(f"ui command {cmd!r} returned unserialisable data: {e!r}", file=sys.stderr)
        self._eval(f"window.echowrite&&echowrite._reply({json.dumps(mid)},"
                   f"{json.dumps(ok)},{payload})")
