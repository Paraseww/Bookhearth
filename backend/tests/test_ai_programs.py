"""Echo gets the ChatGPT and Claude programs itself: one official file, checked before it ever runs."""
import hashlib
import io
import os
import tarfile
import threading
import time

import httpx
import pytest

from app.services.ai_programs import AiPrograms, Release

URL = "https://downloads.example.com/v1/tool.exe"
HOSTS = ("downloads.example.com", "files.example.net")
PROGRAM = b"#!/bin/sh\necho tool 1.0\n" + b"#" * 300_000


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _release(data=PROGRAM, **more):
    base = dict(version="1.0", url=URL, hosts=HOSTS, size=len(data), sha256=_sha(data), disk_size=len(data),
                program="tool.exe", signer="Tool Makers")
    return Release(**{**base, **more})


def _tar(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            t.addfile(info, io.BytesIO(data))
    return out.getvalue()


@pytest.fixture
def make(tmp_path):
    def build(answer, release=None, **more):
        opts = dict(transport=httpx.MockTransport(answer), check_signature=lambda path, signer: True, retry_wait_s=0.0)
        return AiPrograms(str(tmp_path / "programs"), {"chatgpt": release or _release()}, **{**opts, **more})

    return build


def _end(programs, ai="chatgpt"):
    for _ in range(500):
        state = programs.state(ai)
        if state["phase"] not in ("downloading", "checking"):
            return state
        time.sleep(0.01)
    raise AssertionError("the download never ended")


def _left(tmp_path):
    root = tmp_path / "programs"
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def _whole(request):
    return httpx.Response(200, content=PROGRAM)


def test_a_download_ends_with_a_program_that_starts(make, tmp_path):
    programs = make(_whole)
    assert programs.path("chatgpt") is None
    before = programs.state("chatgpt")
    assert before["can_download"] and before["phase"] == "idle" and before["total_bytes"] == len(PROGRAM)
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "ready"
    assert open(programs.path("chatgpt"), "rb").read() == PROGRAM
    assert _left(tmp_path) == ["chatgpt/1.0/tool.exe"]
    # Found again after a restart, without the internet.
    assert make(lambda r: httpx.Response(500)).path("chatgpt") == programs.path("chatgpt")


def test_an_archive_is_unpacked(make, tmp_path):
    data = _tar({"bin/tool.exe": PROGRAM, "extra/helper.txt": b"hi"})
    programs = make(lambda r: httpx.Response(200, content=data), _release(data, program="bin/tool.exe", archive=True))
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "ready"
    assert _left(tmp_path) == ["chatgpt/1.0/bin/tool.exe", "chatgpt/1.0/extra/helper.txt"]


def test_an_archive_cannot_write_outside_its_folder(make, tmp_path):
    data = _tar({"bin/tool.exe": PROGRAM, "../../../evil.txt": b"x"})
    programs = make(lambda r: httpx.Response(200, content=data), _release(data, program="bin/tool.exe", archive=True))
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "failed"
    assert not list(tmp_path.rglob("evil.txt")) and _left(tmp_path) == []


@pytest.mark.parametrize("content", [PROGRAM[:-1] + b"!", PROGRAM + b"more"])
def test_another_file_is_never_run(make, tmp_path, content):
    ran = []
    programs = make(lambda r: httpx.Response(200, content=content), run_once=lambda path: ran.append(path) or True)
    programs.start("chatgpt")
    state = _end(programs)
    assert state["phase"] == "failed" and "Try again" in state["message"]
    assert not ran and programs.path("chatgpt") is None and _left(tmp_path) == []


def test_a_wrong_signature_is_never_run(make, tmp_path):
    ran, asked = [], []
    programs = make(_whole, check_signature=lambda path, signer: asked.append(signer) or False,
                    run_once=lambda path: ran.append(path) or True)
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "failed"
    assert asked == ["Tool Makers"] and not ran and _left(tmp_path) == []


def test_a_program_that_does_not_start_is_not_kept(make, tmp_path):
    programs = make(_whole, run_once=lambda path: False)
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "failed" and _left(tmp_path) == []


def test_only_the_companys_own_addresses(make):
    asked = []

    def answer(request):
        asked.append(request.url.host)
        to = {"downloads.example.com": "https://files.example.net/tool", "files.example.net": "https://evil.example.org/tool"}
        return httpx.Response(302, headers={"location": to[request.url.host]})

    programs = make(answer)
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "failed"
    assert set(asked) == {"downloads.example.com", "files.example.net"}


def test_never_without_https(make):
    asked = []

    def answer(request):
        asked.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://files.example.net/tool"})

    programs = make(answer)
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "failed" and all(u.startswith("https://") for u in asked)


def test_a_broken_connection_goes_on_where_it_stopped(make):
    ranges = []

    class Broken(httpx.SyncByteStream):
        def __iter__(self):
            yield PROGRAM[:100_000]
            raise httpx.ReadError("gone")

    def answer(request):
        ranges.append(request.headers.get("range"))
        if len(ranges) == 1:
            return httpx.Response(200, stream=Broken())
        start = int(ranges[-1].removeprefix("bytes=").removesuffix("-"))
        return httpx.Response(206, content=PROGRAM[start:], headers={"content-range": f"bytes {start}-{len(PROGRAM) - 1}/{len(PROGRAM)}"})

    programs = make(answer)
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "ready"
    assert ranges[0] is None and ranges[1].startswith("bytes=")


def test_no_internet_is_said_plainly(make):
    def answer(request):
        raise httpx.ConnectError("no network")

    programs = make(answer)
    programs.start("chatgpt")
    state = _end(programs)
    assert state["phase"] == "failed" and "internet" in state["message"]


def test_too_little_space_is_said_before_downloading(make):
    asked = []
    programs = make(lambda r: asked.append(1) or _whole(r), free_bytes=lambda path: 1000)
    state = programs.start("chatgpt")
    assert state["phase"] == "failed" and "space" in state["message"] and not asked


def _slow(go, begun):
    class Slow(httpx.SyncByteStream):
        def __iter__(self):
            yield PROGRAM[:70_000]
            begun.set()
            go.wait(5)
            yield PROGRAM[70_000:]

    return lambda request: httpx.Response(200, stream=Slow())


def test_cancel_leaves_nothing_and_it_can_start_again(make, tmp_path):
    go, begun = threading.Event(), threading.Event()
    programs = make(_slow(go, begun))
    programs.start("chatgpt")
    assert begun.wait(5)
    assert programs.cancel("chatgpt")["phase"] == "idle"
    go.set()
    for _ in range(300):
        if not _left(tmp_path):
            break
        time.sleep(0.01)
    assert _left(tmp_path) == [] and programs.path("chatgpt") is None and programs.state("chatgpt")["phase"] == "idle"
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "ready"


def _held(monkeypatch, times):
    """Windows refuses to move the program while something, such as a virus scanner, has it open."""
    real, asked = os.rename, []

    def rename(a, b):
        asked.append(1)
        if len(asked) <= times:
            raise PermissionError(13, "Access is denied")
        real(a, b)

    monkeypatch.setattr("app.services.ai_programs.os.rename", rename)
    return asked


def test_a_program_another_one_still_reads_is_put_in_place_a_little_later(make, monkeypatch, tmp_path):
    asked = _held(monkeypatch, 3)
    programs = make(_whole)
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "ready" and len(asked) == 4
    assert _left(tmp_path) == ["chatgpt/1.0/tool.exe"]


def test_a_program_that_stays_held_ends_plainly(make, monkeypatch, tmp_path):
    asked = _held(monkeypatch, 10_000)
    programs = make(_whole)
    programs.start("chatgpt")
    state = _end(programs)
    assert state["phase"] == "failed" and "Try again" in state["message"] and 5 < len(asked) < 100
    assert _left(tmp_path) == []


def test_cancel_works_while_the_program_is_held(make, monkeypatch, tmp_path):
    asked = _held(monkeypatch, 10_000)
    programs = make(_whole, retry_wait_s=0.2)
    programs.start("chatgpt")
    for _ in range(300):
        if asked:
            break
        time.sleep(0.01)
    assert programs.cancel("chatgpt")["phase"] == "idle"
    for _ in range(300):
        if not _left(tmp_path):
            break
        time.sleep(0.01)
    assert _left(tmp_path) == [] and len(asked) < 5


def test_a_second_click_joins_the_same_download(make):
    go, begun, asked = threading.Event(), threading.Event(), []
    slow = _slow(go, begun)
    programs = make(lambda r: asked.append(1) or slow(r))
    programs.start("chatgpt")
    assert begun.wait(5)
    state = programs.start("chatgpt")
    assert state["phase"] == "downloading" and 0 < state["done_bytes"] < state["total_bytes"]
    go.set()
    assert _end(programs)["phase"] == "ready" and len(asked) == 1


def test_leftovers_of_a_closed_echo_are_removed(make, tmp_path):
    folder = tmp_path / "programs" / "chatgpt"
    (folder / ".new-abc").mkdir(parents=True)
    (folder / ".new-abc" / "tool.exe").write_bytes(b"half")
    programs = make(_whole)
    assert programs.path("chatgpt") is None
    assert _left(tmp_path) == []


def test_an_older_version_is_used_until_the_new_one_is_there(make, tmp_path):
    old = tmp_path / "programs" / "chatgpt" / "0.9" / "tool.exe"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old")
    programs = make(_whole)
    assert programs.path("chatgpt") == str(old)
    programs.start("chatgpt")
    assert _end(programs)["phase"] == "ready"
    assert programs.path("chatgpt").endswith(os.path.join("1.0", "tool.exe"))


def test_no_file_for_this_computer(tmp_path):
    programs = AiPrograms(str(tmp_path), {})
    assert programs.state("claude_code")["can_download"] is False
    assert programs.start("claude_code")["phase"] == "idle"


def test_the_real_releases_are_the_companies_own():
    from app.services.ai_programs import RELEASES

    for by_ai in RELEASES.values():
        assert set(by_ai) == {"claude_code", "chatgpt", "grok", "google"}
        for r in by_ai.values():
            assert r.url.startswith("https://") and httpx.URL(r.url).host == r.hosts[0]
            assert len(r.sha256) == 64 and r.version in r.url and r.size > 100_000_000
    windows = RELEASES[("win32", "AMD64")]
    assert windows["claude_code"].hosts == ("downloads.claude.ai",)
    assert windows["chatgpt"].url.startswith("https://github.com/openai/codex/releases/download/")
