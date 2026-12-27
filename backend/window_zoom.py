"""Zoom in Echo's window, as in a browser: Ctrl and +, - or 0. The size is kept for the next start.

Ctrl and the mouse wheel, and pinching, are the window's own (`zoomable` in desktop.py). Its browser's keys stay
switched off, because others of them would harm Echo (reload, print), so only the zoom keys are added here.
"""
import contextlib
import os

STEPS = (0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0)
NORMAL = 1.0

# Windows' numbers for the keys: the main keyboard's, then the number pad's.
IN_KEYS = (0xBB, 0x6B)
OUT_KEYS = (0xBD, 0x6D)
RESET_KEYS = (0x30, 0x60)


def zoom_after(key, now):
    """The size after Ctrl and this key; None when it is not a zoom key."""
    if key in RESET_KEYS:
        return NORMAL
    # A hair of room: the browser gives back 1.1 as 1.1000000000000001.
    if key in IN_KEYS:
        return next((step for step in STEPS if step > now + 0.005), max(now, STEPS[-1]))
    if key in OUT_KEYS:
        return next((step for step in reversed(STEPS) if step < now - 0.005), min(now, STEPS[0]))
    return None


def _file(folder):
    return os.path.join(folder, "zoom.txt")


def saved_zoom(folder):
    with contextlib.suppress(OSError, ValueError):
        with open(_file(folder), encoding="utf-8") as f:
            zoom = float(f.read())
        if STEPS[0] <= zoom <= STEPS[-1]:
            return zoom
    return NORMAL


def save_zoom(folder, zoom):
    with contextlib.suppress(OSError):  # a full disk must not stop the zoom itself
        with open(_file(folder), "w", encoding="utf-8") as f:
            f.write(f"{zoom:.4f}")


def add_zoom(view, folder):
    """`view` is the window's browser (a WebView2 control). Called while the window is being made."""

    def on_key(_sender, args):
        if not args.Control or args.Alt:  # Ctrl and Alt together write letters on many keyboards
            return
        zoom = zoom_after(int(args.KeyValue), view.ZoomFactor)
        if zoom is None:
            return
        args.Handled = True
        view.ZoomFactor = zoom
        save_zoom(folder, zoom)
        if zoom == NORMAL and view.CoreWebView2 is not None:
            # A pinch enlarges in its own way; "normal size" undoes that too.
            view.CoreWebView2.CallDevToolsProtocolMethodAsync("Emulation.resetPageScaleFactor", "{}")

    view.ZoomFactor = saved_zoom(folder)
    view.KeyDown += on_key
    # Reported for the mouse wheel only, not for a size set here.
    view.ZoomFactorChanged += lambda _sender, _args: save_zoom(folder, view.ZoomFactor)
