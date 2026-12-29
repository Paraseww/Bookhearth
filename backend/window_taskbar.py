"""Echo's own place in the taskbar. Without it, a right click on Echo's button shows Python's name and icon.

Windows also needs to know how to start Echo again, for "Pin to taskbar". A starter may have chosen the books folder
(ECHO_STORAGE_DIR); the pinned button has no starter, so its command names the folder. Without it, an empty shelf would
open.
"""
import contextlib
import json
import os
import subprocess
import sys

APP_NAME = "Bookhearth.Desktop"
BOOKS = "--books="
CHOICES_FILE = "starter.json"

# Windows' numbers for what a window says about its program (System.AppUserModel.*).
COMMAND, ICON, NAME, APP = 2, 3, 4, 5


def save_choices(folder, environ):
    """Kept with the books: Windows allows a pinned button only about 255 letters."""
    choices = {name: value for name, value in environ.items() if name.startswith("ECHO_") and value}
    with contextlib.suppress(OSError):
        with open(os.path.join(folder, CHOICES_FILE), "w", encoding="utf-8") as f:
            json.dump(choices, f)


def take_choices(arguments, environ):
    """A pinned button names its books folder; the starter's other choices are read from there."""
    folder = next((a[len(BOOKS):] for a in arguments if a.startswith(BOOKS)), None)
    if not folder:
        return
    with contextlib.suppress(OSError, ValueError, AttributeError):
        with open(os.path.join(folder, CHOICES_FILE), encoding="utf-8") as f:
            for name, value in json.load(f).items():
                if name.startswith("ECHO_") and isinstance(value, str):
                    environ.setdefault(name, value)
    environ["ECHO_STORAGE_DIR"] = folder


def start_command(program, script, folder):
    return subprocess.list2cmdline([program, script, BOOKS + folder])


def use_own_place():
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)


def describe_window(window, title, icon, command):
    """Echo's own name comes last: Windows reads the others when it arrives."""
    _write(window, [(COMMAND, command), (NAME, title), (ICON, f"{icon},0"), (APP, APP_NAME)])


def forget_window(window):
    """Windows asks for these to be taken back before the window closes."""
    _write(window, [(COMMAND, None), (NAME, None), (ICON, None), (APP, None)])


def _write(window, values):
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class Guid(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    class Key(ctypes.Structure):
        _fields_ = [("group", Guid), ("number", wintypes.DWORD)]

    class Value(ctypes.Structure):
        _fields_ = [("kind", wintypes.WORD), ("unused", wintypes.WORD * 3), ("text", ctypes.c_wchar_p),
                    ("rest", ctypes.c_void_p)]

    def guid(text):
        made = Guid()
        ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(made))
        return made

    def method(place, *kinds):
        table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *kinds)(table[place])

    store = ctypes.c_void_p()
    store_kind = guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
    ctypes.oledll.shell32.SHGetPropertyStoreForWindow(
        ctypes.c_void_p(window.native.Handle.ToInt64()), ctypes.byref(store_kind), ctypes.byref(store))
    try:
        group = guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}")
        set_value = method(6, ctypes.POINTER(Key), ctypes.POINTER(Value))
        for number, text in values:
            value = Value(kind=31 if text else 0, text=text)  # 31: text, 0: nothing
            set_value(store, ctypes.byref(Key(group, number)), ctypes.byref(value))
        method(7)(store)  # Commit
    finally:
        method(2)(store)  # Release


def quietly(action, *args):
    """A wrong name in a menu must never stop Echo from opening or closing."""
    with contextlib.suppress(OSError):
        action(*args)
