"""The window's title bar in the colour of the page below it (user, 2026-12-28), not in the computer's accent colour.

The page tells its colour at each change of theme. It is kept, so the next start has the right bar at once. Only
Windows 11 can do this; Windows 10 says no and keeps its own bar.
"""
import contextlib
import os
import re

COLOUR = re.compile(r"[0-9a-fA-F]{6}")
LIGHT_INK, DARK_INK = "DDD7CE", "3A2E24"

# Windows' numbers for these parts of a window (DWMWINDOWATTRIBUTE).
DARK_MODE, BORDER, CAPTION, TEXT = 20, 34, 35, 36


def is_dark(colour):
    red, green, blue = bytes.fromhex(colour)
    return 0.299 * red + 0.587 * green + 0.114 * blue < 128


def bar_values(colour):
    """What Windows is told for a page of this colour (RRGGBB); it wants blue first and red last."""

    def number(rgb):
        return int.from_bytes(bytes.fromhex(rgb), "little")

    dark = is_dark(colour)
    ink = LIGHT_INK if dark else DARK_INK
    return {DARK_MODE: int(dark), BORDER: number(colour), CAPTION: number(colour), TEXT: number(ink)}


def _file(folder):
    return os.path.join(folder, "bar.txt")


def saved_bar(folder):
    with contextlib.suppress(OSError, ValueError):
        with open(_file(folder), encoding="utf-8") as f:
            colour = f.read().strip()
        if COLOUR.fullmatch(colour):
            return colour
    return None


def save_bar(folder, colour):
    with contextlib.suppress(OSError):  # a full disk must not stop the colour itself
        with open(_file(folder), "w", encoding="utf-8") as f:
            f.write(colour)


def paint_bar(window, colour):
    """Windows only."""
    import ctypes

    handle = ctypes.c_void_p(window.native.Handle.ToInt64())
    for part, value in bar_values(colour).items():
        number = ctypes.c_int(value)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, part, ctypes.byref(number), ctypes.sizeof(number))
