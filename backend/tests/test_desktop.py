"""The desktop launcher: only Echo's window gets in, one Echo per bookshelf, one local reader."""
import http.client
import json
import os
import subprocess
import sys

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

import desktop

KEY = "k" * 43


def _plain_app():
    app = FastAPI()

    @app.get("/")
    def home():
        return {"page": "shelf"}

    return app


def _client(shown=None):
    gate = desktop.WindowOnly(_plain_app(), KEY, on_show=lambda: shown.append(1) if shown is not None else None)
    return TestClient(gate, base_url="http://127.0.0.1")


def _get(port, path, headers=None):
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        con.request("GET", path, headers=headers or {})
        res = con.getresponse()
        return res.status, res.read()
    finally:
        con.close()


# --- only the window gets in ---------------------------------------------------------------------


def test_a_browser_without_the_key_is_refused():
    res = _client().get("/")
    assert res.status_code == 403
    assert "shelf" not in res.text


def test_a_wrong_key_opens_nothing():
    client = _client()
    res = client.get("/echo-window/open?key=wrong", follow_redirects=False)
    assert res.status_code == 403
    assert "set-cookie" not in res.headers
    assert client.get("/", headers={"cookie": "echo_window=wrong"}).status_code == 403


def test_the_window_opens_with_its_key_and_stays_in():
    client = _client()
    res = client.get(f"/echo-window/open?key={KEY}", follow_redirects=False)
    assert res.status_code == 303
    assert res.headers["location"] == "/"
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/").json() == {"page": "shelf"}


def test_the_app_still_starts_and_stops_behind_the_gate():
    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])
        await receive()
        await send({"type": "lifespan.startup.complete"})
        await receive()
        await send({"type": "lifespan.shutdown.complete"})

    with TestClient(desktop.WindowOnly(inner, KEY, on_show=lambda: None)):
        pass
    assert seen == ["lifespan"]


def test_show_needs_the_key():
    shown = []
    client = _client(shown)
    assert client.post("/echo-window/show").status_code == 403
    assert client.post("/echo-window/show", headers={"x-echo-window": "wrong"}).status_code == 403
    assert shown == []
    assert client.post("/echo-window/show", headers={"x-echo-window": KEY}).status_code == 204
    assert shown == [1]


def test_the_page_colours_the_bar_and_nobody_else_does():
    bars = []
    client = TestClient(desktop.WindowOnly(_plain_app(), KEY, on_show=lambda: None, on_bar=bars.append),
                        base_url="http://127.0.0.1")
    assert client.post("/echo-window/bar?colour=121316").status_code == 403
    client.get(f"/echo-window/open?key={KEY}", follow_redirects=False)
    assert client.post("/echo-window/bar?colour=121316").status_code == 204
    assert client.post("/echo-window/bar?colour=blue").status_code == 400
    assert bars == ["121316"]


# --- one Echo per bookshelf ----------------------------------------------------------------------


def test_a_second_echo_cannot_take_the_same_bookshelf(tmp_path):
    first = desktop.BookshelfLock(str(tmp_path))
    assert first.acquire()
    code = (
        "import sys, desktop; "
        "sys.exit(0 if desktop.BookshelfLock(sys.argv[1]).acquire() else 7)"
    )
    backend = os.path.dirname(desktop.__file__)
    second = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=backend, timeout=30)
    assert second.returncode == 7
    first.release()
    third = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=backend, timeout=30)
    assert third.returncode == 0


def test_opening_echo_again_shows_the_first_window(tmp_path):
    shown = []
    server = desktop.start_server(desktop.WindowOnly(_plain_app(), KEY, on_show=lambda: shown.append(1)),
                                  desktop.free_socket())
    try:
        desktop.save_window_address(str(tmp_path), server.port, KEY)
        assert desktop.show_running_window(str(tmp_path), wait_s=2)
        assert shown == [1]
    finally:
        server.stop()


def test_opening_echo_again_gives_up_when_nothing_answers(tmp_path):
    assert not desktop.show_running_window(str(tmp_path), wait_s=0.1)
    sock = desktop.free_socket()
    port = sock.getsockname()[1]
    sock.close()
    desktop.save_window_address(str(tmp_path), port, KEY)
    assert not desktop.show_running_window(str(tmp_path), wait_s=0.1)


def test_the_saved_address_names_this_program(tmp_path):
    desktop.save_window_address(str(tmp_path), 1234, KEY)
    with open(tmp_path / "window.json", encoding="utf-8") as f:
        assert json.load(f) == {"port": 1234, "key": KEY, "pid": os.getpid()}


# --- the window remembers its settings ------------------------------------------------------------


def test_echo_keeps_the_same_address_between_starts(tmp_path):
    # The window keeps theme, text size and narrator per address, port included.
    first = desktop.window_socket(str(tmp_path))
    port = first.getsockname()[1]
    first.close()
    again = desktop.window_socket(str(tmp_path))
    assert again.getsockname() == ("127.0.0.1", port)
    again.close()


def test_a_taken_address_is_only_replaced_for_that_start(tmp_path):
    first = desktop.window_socket(str(tmp_path))
    port = first.getsockname()[1]
    other = desktop.window_socket(str(tmp_path))  # the first still holds the port
    assert other.getsockname()[1] != port
    first.close()
    other.close()
    back = desktop.window_socket(str(tmp_path))
    assert back.getsockname()[1] == port
    back.close()


@pytest.mark.parametrize("saved", ["", "rubbish", "99999999", "-1", "0"])
def test_a_damaged_address_file_is_replaced(tmp_path, saved):
    (tmp_path / "port.txt").write_text(saved)
    first = desktop.window_socket(str(tmp_path))
    port = first.getsockname()[1]
    first.close()
    again = desktop.window_socket(str(tmp_path))
    assert again.getsockname()[1] == port
    again.close()


def test_an_updated_echo_never_shows_old_screens():
    app = _plain_app()

    @app.get("/_next/static/app-1a2b.js")
    def script():
        return {}

    @app.get("/own")
    def own():
        return JSONResponse({}, headers={"cache-control": "private, max-age=60"})

    client = TestClient(desktop.WindowOnly(app, KEY, on_show=lambda: None), base_url="http://127.0.0.1")
    client.get(f"/echo-window/open?key={KEY}")
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/_next/static/app-1a2b.js").headers  # its name changes with its content
    assert client.get("/own").headers["cache-control"] == "private, max-age=60"


# --- the server ----------------------------------------------------------------------------------


def test_the_server_answers_on_this_computer_only_and_stops():
    sock = desktop.free_socket()
    assert sock.getsockname()[0] == "127.0.0.1"
    server = desktop.start_server(_plain_app(), sock)
    assert _get(server.port, "/")[0] == 200
    server.stop()
    with pytest.raises(OSError):
        _get(server.port, "/")


def test_a_server_that_cannot_start_is_reported():
    async def broken(scope, receive, send):
        await receive()
        await send({"type": "lifespan.startup.failed", "message": "no"})

    with pytest.raises(RuntimeError):
        desktop.start_server(broken, desktop.free_socket())


# --- where the books are, and whose ---------------------------------------------------------------


def test_books_are_kept_in_the_windows_user_folder():
    folder = desktop.storage_dir({"LOCALAPPDATA": r"C:\Users\me\AppData\Local"}, "win32")
    assert folder.replace("/", "\\") == r"C:\Users\me\AppData\Local\Echo\storage"


def test_a_chosen_books_folder_wins():
    assert desktop.storage_dir({"ECHO_STORAGE_DIR": "/x", "LOCALAPPDATA": "/y"}, "win32") == "/x"


def test_there_is_one_reader_and_no_sign_in(tmp_path, monkeypatch):
    from app import deps
    from app.accounts import AccountStore
    from app.auth import current_user
    from app.main import app

    monkeypatch.setattr(deps, "accounts", AccountStore(str(tmp_path / "accounts.db")))
    monkeypatch.setattr(app, "dependency_overrides", {})
    desktop.check_reader()
    assert TestClient(app).get("/api/books").status_code == 200
    first = current_user()
    desktop.check_reader()  # the next start: the same reader, so the same books
    assert current_user() == first


# --- when something goes wrong --------------------------------------------------------------------


def test_a_failed_start_tells_the_reader_plainly(tmp_path, monkeypatch):
    messages = []
    monkeypatch.setenv("ECHO_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr(desktop, "tell_reader", messages.append)

    def boom(folder):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(desktop, "run_window", boom)
    assert desktop.main() == 1
    assert messages == [desktop.COULD_NOT_START]
    assert "secret" not in messages[0]
    assert desktop.BookshelfLock(str(tmp_path)).acquire()  # let go, so the next start works


def test_several_readers_stop_the_start_with_their_own_message(tmp_path, monkeypatch):
    from app import deps
    from readers import add_reader

    from app.accounts import AccountStore

    store = AccountStore(str(tmp_path / "accounts.db"))
    add_reader(store, "a"), add_reader(store, "b")
    monkeypatch.setattr(deps, "accounts", store)
    messages = []
    monkeypatch.setenv("ECHO_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr(desktop, "tell_reader", messages.append)
    monkeypatch.setattr(desktop, "run_window", lambda folder: desktop.check_reader())
    assert desktop.main() == 1
    assert messages == [desktop.SEVERAL_READERS]


def test_a_second_start_opens_no_second_window(tmp_path, monkeypatch):
    ran, asked = [], []
    monkeypatch.setenv("ECHO_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr(desktop, "run_window", ran.append)
    monkeypatch.setattr(desktop, "show_running_window", lambda folder: asked.append(folder) or True)
    lock = desktop.BookshelfLock(str(tmp_path))
    assert lock.acquire()
    try:
        assert desktop.main() == 0
    finally:
        lock.release()
    assert ran == []
    assert asked == [str(tmp_path)]
