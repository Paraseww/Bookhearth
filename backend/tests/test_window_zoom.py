"""Ctrl and +, - or 0 in Echo's window (window_zoom.py)."""
from types import SimpleNamespace

import pytest

import window_zoom as z

PLUS, MINUS, ZERO = 0xBB, 0xBD, 0x30


class Hook(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self


class View:
    """Stands in for the window's browser, which only exists on Windows."""

    def __init__(self):
        self._zoom, self.KeyDown, self.ZoomFactorChanged, self.asked = 1.0, Hook(), Hook(), []
        self.CoreWebView2 = SimpleNamespace(CallDevToolsProtocolMethodAsync=lambda *a: self.asked.append(a[0]))

    @property
    def ZoomFactor(self):
        return self._zoom

    @ZoomFactor.setter
    def ZoomFactor(self, zoom):
        self._zoom = zoom  # like the real one, tells nobody

    def wheel(self, zoom):
        self._zoom = zoom
        for handler in self.ZoomFactorChanged:
            handler(self, None)

    def press(self, key, ctrl=True, alt=False):
        args = SimpleNamespace(Control=ctrl, Alt=alt, KeyValue=key, Handled=False)
        for handler in self.KeyDown:
            handler(self, args)
        return args.Handled


@pytest.fixture
def view(tmp_path):
    v = View()
    z.add_zoom(v, str(tmp_path))
    return v


def test_plus_minus_and_zero(view):
    assert view.press(PLUS) and view.ZoomFactor == 1.1
    assert view.press(0x6B) and view.ZoomFactor == 1.25
    assert view.press(MINUS) and view.ZoomFactor == 1.1
    assert view.press(ZERO) and view.ZoomFactor == 1.0
    assert view.press(0x6D) and view.ZoomFactor == 0.9
    assert view.press(0x60) and view.ZoomFactor == 1.0
    assert view.asked == ["Emulation.resetPageScaleFactor"] * 2


def test_it_stops_at_the_ends(view):
    for _ in range(30):
        view.press(PLUS)
    assert view.ZoomFactor == 2.0
    for _ in range(30):
        view.press(MINUS)
    assert view.ZoomFactor == 0.5


def test_other_keys_are_left_alone(view):
    assert not view.press(PLUS, ctrl=False)
    assert not view.press(PLUS, alt=True)
    for key in (0x74, 0x50, 0x52, 0x43):  # F5, P, R, C
        assert not view.press(key)
    assert view.ZoomFactor == 1.0


def test_a_size_between_the_steps_goes_to_the_next_one():
    assert z.zoom_after(PLUS, 1.1000000000000001) == 1.25
    assert z.zoom_after(MINUS, 1.2) == 1.1
    assert z.zoom_after(PLUS, 3.0) == 3.0
    assert z.zoom_after(MINUS, 3.0) == 2.0


def test_the_size_is_kept_for_the_next_start(tmp_path, view):
    view.press(PLUS)
    view.press(PLUS)
    again = View()
    z.add_zoom(again, str(tmp_path))
    assert again.ZoomFactor == 1.25
    again.wheel(0.8)
    assert z.saved_zoom(str(tmp_path)) == 0.8


@pytest.mark.parametrize("saved", ["", "big", "nan", "0", "25"])
def test_a_damaged_size_opens_at_normal(tmp_path, saved):
    (tmp_path / "zoom.txt").write_text(saved)
    assert z.saved_zoom(str(tmp_path)) == 1.0


def test_echos_window_is_made_to_zoom(tmp_path, monkeypatch):
    """The wheel and pinching are refused by the window unless it is made `zoomable`."""
    import os
    import sys

    import desktop

    view, made = View(), {}
    window = SimpleNamespace(native=SimpleNamespace(webview=view), events=SimpleNamespace(before_show=Hook(), closing=Hook()))

    def start(**options):
        made.update(options)
        for handler in window.events.before_show:
            handler()

    fake = SimpleNamespace(create_window=lambda *_, **options: made.update(options) or window, start=start)
    monkeypatch.setitem(sys.modules, "webview", fake)
    for name in ("ECHO_LOAD_DOTENV", "ECHO_STORAGE_DIR", "ECHO_PORT"):  # put back what run_window sets
        monkeypatch.setenv(name, os.environ.get(name, ""))
    monkeypatch.setattr(desktop, "check_reader", lambda: None)
    monkeypatch.setattr(desktop, "start_server", lambda *_: SimpleNamespace(port=1, stop=lambda: None))
    desktop.run_window(str(tmp_path))
    assert made["zoomable"] is True
    with open(made["icon"], "rb") as icon:
        assert icon.read(4) == b"\0\0\1\0"  # a Windows icon
    assert view.press(PLUS) and view.ZoomFactor == 1.1
