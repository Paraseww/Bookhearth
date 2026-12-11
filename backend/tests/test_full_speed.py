"""Windows slows windowless programs (EcoQoS): Echo asks for full speed for itself before speaking."""
import sys
import types

from app.services.kokoro import engine, full_speed


class FakeKernel32:
    def __init__(self, ok=1):
        self.ok, self.calls = ok, []

    def GetCurrentProcess(self):
        return 77

    def SetProcessInformation(self, handle, kind, ref, size):
        t = ref._obj
        self.calls.append((handle, kind, t.Version, t.ControlMask, t.StateMask, size))
        return self.ok


def test_opts_out_of_execution_speed_throttling():
    k = FakeKernel32()
    assert full_speed.ask_for_full_speed(k) is True
    # ProcessPowerThrottling = 4; version 1; control execution speed (1), state off (0).
    assert k.calls == [(77, 4, 1, 1, 0, 12)]


def test_refusal_or_old_windows_is_harmless():
    assert full_speed.ask_for_full_speed(FakeKernel32(ok=0)) is False
    assert full_speed.ask_for_full_speed(object()) is False


def test_nothing_to_do_off_windows(monkeypatch):
    monkeypatch.setattr(full_speed.os, "name", "posix")
    assert full_speed.ask_for_full_speed() is False


def test_engine_asks_before_loading_the_model(tmp_path, monkeypatch):
    order = []
    monkeypatch.setattr(engine, "ask_for_full_speed", lambda: order.append("speed"))
    fake = types.SimpleNamespace(InferenceSession=lambda *a, **k: order.append("load") or object())
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    e = object.__new__(engine.KokoroEngine)
    e.folder, e._session = tmp_path, None
    e._load()
    e._load()
    assert order == ["speed", "load"]
