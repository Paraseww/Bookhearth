"""espeak-ng runs as a separate program for words Kokoro's dictionaries don't know (GPL stays outside Echo)."""
import logging
import subprocess
import sys
from types import SimpleNamespace

from app.services.kokoro.espeak import EspeakProgram, to_misaki


class FakeRun:
    def __init__(self, stdout="ˈpʌdəlbi\n", returncode=0, error=None):
        self.calls = []
        self.stdout, self.returncode, self.error = stdout, returncode, error

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if self.error:
            raise self.error
        return subprocess.CompletedProcess(args, self.returncode, stdout=self.stdout, stderr="")


def tok(text):
    return SimpleNamespace(text=text)


def test_ipa_converted_to_misaki():
    ps = to_misaki("d^ʒˈɚr")
    assert "^" not in ps
    assert "ʤ" in ps and "əɹ" in ps and "r" not in ps


def test_called_as_separate_program():
    run = FakeRun()
    program = EspeakProgram("/opt/espeak-ng", run=run)
    phonemes, rating = program(tok("Puddleby"))
    assert phonemes and rating == 2
    args, kwargs = run.calls[0]
    assert args == ["/opt/espeak-ng", "-q", "--ipa", "--tie=^", "-v", "en-us", "--", "Puddleby"]
    assert kwargs.get("shell", False) is False
    assert kwargs["timeout"] == 5


def test_cached_per_word():
    run = FakeRun()
    program = EspeakProgram("/opt/espeak-ng", run=run)
    program(tok("Puddleby"))
    program(tok("Puddleby"))
    assert len(run.calls) == 1


def test_byte_order_mark_stripped():
    run = FakeRun()
    EspeakProgram("/opt/espeak-ng", run=run)(tok("﻿Dolittle"))
    assert run.calls[0][0][-1] == "Dolittle"


def test_missing_program_spells_word(caplog):
    program = EspeakProgram(None)
    with caplog.at_level(logging.WARNING):
        first, rating = program(tok("Dolittle"))
        program(tok("Puddleby"))
    assert first and rating == 1
    assert len([r for r in caplog.records if "espeak" in r.getMessage().lower()]) == 1


def test_failing_program_spells_word():
    program = EspeakProgram("/opt/espeak-ng", run=FakeRun(error=subprocess.TimeoutExpired("espeak-ng", 5)))
    phonemes, _ = program(tok("Theodosia"))
    assert phonemes


def test_empty_output_spells_word():
    phonemes, _ = EspeakProgram("/opt/espeak-ng", run=FakeRun(stdout="\n"))(tok("Zx"))
    assert phonemes


def test_no_gpl_modules():
    import app.services.kokoro.espeak  # noqa: F401

    for name in ("phonemizer", "espeakng_loader", "misaki.espeak"):
        assert name not in sys.modules


def test_espeak_path_order(tmp_path, monkeypatch):
    from app import config

    monkeypatch.setenv("ECHO_ESPEAK", "/custom/espeak-ng")
    assert config.espeak_path(str(tmp_path)) == "/custom/espeak-ng"
    monkeypatch.delenv("ECHO_ESPEAK")
    exe = tmp_path / "espeak-ng" / "espeak-ng.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"x")
    assert config.espeak_path(str(tmp_path)) == str(exe)
    exe.unlink()
    monkeypatch.setattr(config.shutil, "which", lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None)
    assert config.espeak_path(str(tmp_path)) == "/usr/bin/espeak-ng"
