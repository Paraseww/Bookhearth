"""Echo as a desktop app: starts the server on this computer and shows it in Echo's own window.

    python desktop.py

Books are kept in ``%LOCALAPPDATA%\\Echo\\storage``, for Echo from the Microsoft Store in ``%USERPROFILE%\\Echo Audio Books``
(or ``ECHO_STORAGE_DIR``).
"""
import contextlib
import http.client
import json
import os
import secrets
import socket
import sys
import threading
import time
import traceback
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs

import window_taskbar as taskbar
from window_bar import COLOUR, paint_bar, save_bar, saved_bar

OPEN_PATH = "/echo-window/open"
SHOW_PATH = "/echo-window/show"
BAR_PATH = "/echo-window/bar"
COOKIE = "echo_window"
KEY_HEADER = "x-echo-window"
TITLE = "Bookhearth"
ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bookhearth.ico")

COULD_NOT_START = (
    "Bookhearth could not start. Please try again.\n\n"
    "If this keeps happening, restart your computer. Your books are safe."
)
ALREADY_OPEN = "Bookhearth is already open. If you can't see its window, wait a moment and try again."
SEVERAL_READERS = (
    "Bookhearth found books that belong to more than one reader, so it can't tell which ones are yours.\n\n"
    "Nothing was changed or deleted."
)


class CannotOpen(Exception):
    """Echo must not open; the message is written for the reader."""


class WindowOnly:
    """Lets in only Echo's own window: it opens with a secret key made at each start and keeps it as a cookie."""

    def __init__(self, inner, key, on_show, on_bar=lambda colour: None):
        self.inner, self.key, self.on_show, self.on_bar = inner, key, on_show, on_bar

    def _is_key(self, value):
        return secrets.compare_digest(value.encode(), self.key.encode())

    def _has_cookie(self, headers):
        try:
            morsel = SimpleCookie(headers.get(b"cookie", b"").decode("latin-1")).get(COOKIE)
        except CookieError:
            return False
        return morsel is not None and self._is_key(morsel.value)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await self.inner(scope, receive, send)
            return
        headers = dict(scope["headers"])
        if scope["type"] == "http":
            if scope["path"] == OPEN_PATH:
                given = parse_qs(scope["query_string"].decode("latin-1")).get("key", [""])[0]
                if self._is_key(given):
                    cookie = f"{COOKIE}={self.key}; Path=/; HttpOnly; SameSite=Strict"
                    await _answer(send, 303, [(b"location", b"/"), (b"set-cookie", cookie.encode())])
                    return
            elif scope["path"] == SHOW_PATH and scope["method"] == "POST":
                if self._is_key(headers.get(KEY_HEADER.encode(), b"").decode("latin-1")):
                    self.on_show()
                    await _answer(send, 204)
                    return
            elif scope["path"] == BAR_PATH and scope["method"] == "POST" and self._has_cookie(headers):
                colour = parse_qs(scope["query_string"].decode("latin-1")).get("colour", [""])[0]
                if COLOUR.fullmatch(colour):
                    self.on_bar(colour)
                    await _answer(send, 204)
                else:
                    await _answer(send, 400)
                return
            elif self._has_cookie(headers):
                await self.inner(scope, receive, _always_checked(scope["path"], send))
                return
            await _answer(send, 403, [(b"content-type", b"text/plain; charset=utf-8")],
                          b"Bookhearth opens in its own window.")
        elif self._has_cookie(headers):
            await self.inner(scope, receive, send)
        else:
            await send({"type": "websocket.close", "code": 1008})


def _always_checked(path, send):
    """The window keeps files between starts: it must ask for the page again, or an update would show old screens."""
    if path.startswith("/_next/static/"):  # these names change with their content
        return send

    async def checked(message):
        if message["type"] == "http.response.start":
            headers = list(message.get("headers", []))
            if not any(name.lower() == b"cache-control" for name, _ in headers):
                message = dict(message, headers=[*headers, (b"cache-control", b"no-cache")])
        await send(message)

    return checked


async def _answer(send, status, headers=(), body=b""):
    await send({"type": "http.response.start", "status": status, "headers": list(headers)})
    await send({"type": "http.response.body", "body": body})


class BookshelfLock:
    """Held while Echo runs, so two Echos never write to the same books. Windows lets go of it if Echo crashes."""

    def __init__(self, folder):
        self.path = os.path.join(folder, "echo.lock")
        self._file = None

    def acquire(self):
        file = open(self.path, "a+b")
        try:
            file.seek(0)
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            file.close()
            return False
        self._file = file
        return True

    def release(self):
        if self._file is not None:
            self._file.close()
            self._file = None


def _address_file(folder):
    return os.path.join(folder, "window.json")


def save_window_address(folder, port, key):
    """Where a second start finds the open window."""
    with open(_address_file(folder), "w", encoding="utf-8") as f:
        json.dump({"port": port, "key": key, "pid": os.getpid()}, f)


def show_running_window(folder, wait_s=40.0):
    """Asks the Echo that is already open to come to the front. It may still be starting, so keep trying."""
    end = time.monotonic() + wait_s
    while True:
        with contextlib.suppress(OSError, ValueError, KeyError, http.client.HTTPException):
            with open(_address_file(folder), encoding="utf-8") as f:
                there = json.load(f)
            if sys.platform == "win32":
                import ctypes

                # Windows only lets the program the person just clicked hand over the front place.
                ctypes.windll.user32.AllowSetForegroundWindow(there["pid"])
            con = http.client.HTTPConnection("127.0.0.1", there["port"], timeout=5)
            try:
                con.request("POST", SHOW_PATH, headers={KEY_HEADER: there["key"]})
                if con.getresponse().status == 204:
                    return True
            finally:
                con.close()
        if time.monotonic() >= end:
            return False
        time.sleep(0.5)


def free_socket():
    """A free port that only this computer can reach."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    return sock


def window_socket(folder):
    """Echo's own port, the same at every start: the window keeps its settings per address."""
    path = os.path.join(folder, "port.txt")
    with contextlib.suppress(OSError, ValueError):
        with open(path, encoding="utf-8") as f:
            saved = int(f.read())
        if 1024 <= saved <= 65535:
            # Taken by another program: a different one for this start only, the saved one stays.
            return _bound(saved) or free_socket()
    # Below the range Windows hands out to other programs, so it is likely to stay free.
    for _ in range(50):
        port = 20000 + secrets.randbelow(20000)
        sock = _bound(port)
        if sock is not None:
            with open(path, "w", encoding="utf-8") as f:
                f.write(str(port))
            return sock
    return free_socket()


def _bound(port):
    sock = socket.socket()
    try:
        if sys.platform != "win32":  # on Windows this option would let two programs share a port
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        sock.listen()
    except OSError:
        sock.close()
        return None
    return sock


class RunningServer:
    def __init__(self, server, thread, port):
        self._server, self._thread, self.port = server, thread, port

    def stop(self, wait_s=8.0):
        self._server.should_exit = True
        self._thread.join(wait_s)


def start_server(app, sock):
    import uvicorn

    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on", timeout_graceful_shutdown=3))

    def run():
        with contextlib.suppress(SystemExit):  # uvicorn's way to say it could not start; noticed below
            server.run(sockets=[sock])

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("The server stopped while starting")
        time.sleep(0.05)
    return RunningServer(server, thread, port)


def is_store_app(platform):
    """True for Echo from the Microsoft Store (Windows then knows the program by its package's name)."""
    if platform != "win32":
        return False
    import ctypes

    length = ctypes.c_uint32(0)
    return ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None) != 15700  # no package


def storage_dir(environ, platform, from_store=False):
    chosen = environ.get("ECHO_STORAGE_DIR")
    if chosen:
        return chosen
    if platform == "win32" and from_store:
        # Windows deletes a Store app's part of AppData with the app: the books must outlive it.
        return os.path.join(environ["USERPROFILE"], "Bookhearth")
    if platform == "win32":
        return os.path.join(environ["LOCALAPPDATA"], "Echo", "storage")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "storage")


def check_reader():
    """One reader per computer: a library with several must not open."""
    from app import deps
    from app.accounts import SeveralReaders

    try:
        deps.accounts.local_reader()
    except SeveralReaders:
        raise CannotOpen(SEVERAL_READERS) from None


def tell_reader(message):
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x40 | 0x10000)  # information, in front
    else:
        print(message, file=sys.stderr)


def bring_to_front(window):
    """Windows only. Keeps a maximised window maximised."""
    import ctypes

    user32 = ctypes.windll.user32
    handle = ctypes.c_void_p(window.native.Handle.ToInt64())
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)  # SW_RESTORE
    user32.SetForegroundWindow(handle)


def run_window(folder):
    """Starts Echo and returns when its window is closed."""
    from_store = is_store_app(sys.platform)  # the Store gives Echo its name, icon and place in the taskbar
    taskbar.save_choices(folder, os.environ)
    start_again = taskbar.start_command(sys.executable, os.path.abspath(__file__), folder)
    sock = window_socket(folder)
    # Read by app.config when the app is loaded.
    os.environ["ECHO_LOAD_DOTENV"] = "0"
    os.environ["ECHO_STORAGE_DIR"] = folder
    os.environ["ECHO_PORT"] = str(sock.getsockname()[1])

    import webview

    from app.main import app
    from window_zoom import add_zoom

    check_reader()
    key = secrets.token_urlsafe(32)
    windows = []

    def show():
        if windows and windows[0].native is not None:
            bring_to_front(windows[0])

    def colour_bar(colour):
        save_bar(folder, colour)
        if windows and windows[0].native is not None:
            paint_bar(windows[0], colour)

    def before_show():
        if not from_store:
            taskbar.quietly(taskbar.describe_window, windows[0], TITLE, ICON, start_again)
        add_zoom(windows[0].native.webview, folder)
        colour = saved_bar(folder)
        if colour:
            paint_bar(windows[0], colour)

    if not from_store:
        taskbar.use_own_place()
    server = start_server(WindowOnly(app, key, on_show=show, on_bar=colour_bar), sock)
    try:
        save_window_address(folder, server.port, key)
        windows.append(webview.create_window(TITLE, f"http://127.0.0.1:{server.port}{OPEN_PATH}?key={key}",
                                             width=1280, height=860, text_select=True, zoomable=True))
        windows[0].events.before_show += before_show
        if not from_store:
            windows[0].events.closing += lambda: taskbar.quietly(taskbar.forget_window, windows[0])
        webview.start(private_mode=False, storage_path=os.path.join(folder, "window"), icon=ICON)
    finally:
        server.stop()


def main():
    folder = storage_dir(os.environ, sys.platform, is_store_app(sys.platform))
    os.makedirs(folder, exist_ok=True)
    lock = BookshelfLock(folder)
    if not lock.acquire():
        if not show_running_window(folder):
            tell_reader(ALREADY_OPEN)
        return 0
    try:
        run_window(folder)
        return 0
    except CannotOpen as reason:
        tell_reader(str(reason))
        return 1
    except Exception:
        traceback.print_exc()
        tell_reader(COULD_NOT_START)
        return 1
    finally:
        with contextlib.suppress(OSError):
            os.remove(_address_file(folder))
        lock.release()


if __name__ == "__main__":
    taskbar.take_choices(sys.argv[1:], os.environ)
    if sys.stdout is None or sys.stderr is None:  # started without a console
        _folder = storage_dir(os.environ, sys.platform, is_store_app(sys.platform))
        os.makedirs(_folder, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(_folder, "echo.log"), "a", encoding="utf-8", buffering=1)
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    # Background reading of the next chapter must not keep Echo running after its window is closed.
    os._exit(code)
