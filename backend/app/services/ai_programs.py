"""Gets an AI's own program (Claude Code, OpenAI's Codex, xAI's Grok, Google's Antigravity) for a reader who does not have it.

The rules: the reader asked for it; it comes only from the company's own address over https; it is exactly the file
Echo was tested with (its SHA-256 is written below); Windows confirms the company's signature; it is kept unmodified in
a folder of Echo's own. Nothing half-finished stays behind, and nothing is run before all checks passed.

    <root>/<ai>/<version>/…   a finished program (the folder appears in one step, when everything is checked)
    <root>/<ai>/.new-…/       a download that is under way
"""
import hashlib
import logging
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple

import httpx

logger = logging.getLogger("ai_programs")

MAX_REDIRECTS = 5
MAX_BREAKS = 8  # how often a broken connection is taken up again where it stopped
MAX_MOVES = 45  # tries, 2 seconds apart, to put the program in its place
SPARE_BYTES = 200_000_000  # left free on the disk
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

FAILED = "The download didn’t finish. Try again."
NO_INTERNET = "Bookhearth could not reach the internet. Check your connection and try again."
WRONG_FILE = "The download could not be confirmed as the real program, so Bookhearth deleted it. Try again."
NOT_STARTING = "The program was downloaded but does not start on this computer."


@dataclass(frozen=True)
class Release:
    """One tested version of a company's program."""
    version: str
    url: str
    hosts: Tuple[str, ...]  # the only addresses the file may come from, redirects included
    size: int
    sha256: str
    disk_size: int
    program: str  # the file to start, inside the version's folder
    signer: str  # the name on the program's Windows signature
    archive: bool = False  # a .tar.gz with the program and its helpers


# A new version goes in only after Echo was tested with it.
RELEASES: Dict[Tuple[str, str], Dict[str, Release]] = {
    ("win32", "AMD64"): {
        "claude_code": Release(
            version="2.1.323",
            url="https://downloads.claude.ai/claude-code-releases/2.1.323/win32-x64/claude.exe",
            hosts=("downloads.claude.ai",),
            size=367_634_080, disk_size=367_634_080,
            sha256="5064e6e0572dca86257363ca04d48653eef20ef27f1bd04b504ed7199ed3fd13",
            program="claude.exe", signer="Anthropic, PBC",
        ),
        "chatgpt": Release(
            version="0.180.0",
            url="https://github.com/openai/codex/releases/download/rust-v0.180.0/codex-package-x86_64-pc-windows-msvc.tar.gz",
            hosts=("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"),
            size=209_374_184, disk_size=602_559_705,
            sha256="d2a45511115ca306fe7827d55e202af3ac25a200962a6ac4cdbb35a621dcfa8b",
            program="bin/codex.exe", signer="OpenAI OpCo, LLC", archive=True,
        ),
        "grok": Release(
            version="1.0.116",
            url="https://x.ai/cli/grok-1.0.116-windows-x86_64.exe",
            hosts=("x.ai",),
            size=196_649_616, disk_size=196_649_616,
            sha256="e99f48bc783ee5e0e1f07bb8be2b2501b95f51a877d8b62f21669f4a05940310",
            program="grok.exe", signer="X Corp.",
        ),
        "google": Release(
            version="1.6.4",
            url="https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.4-4620199824064512/windows-x64/cli_windows_x64.exe",
            hosts=("storage.googleapis.com",),
            size=335_365_632, disk_size=335_365_632,
            sha256="a96005a611213c9136a0d54c3b842076c2ee93ee7fd40455e24bd84da1203018",
            program="agy.exe", signer="Google LLC",
        ),
    },
}


class _Stop(Exception):
    """The download ends here; the text is for the reader ('' when they cancelled it)."""


def _signed_by(path: str, signer: str) -> bool:
    """Does Windows confirm that ``path`` is unchanged and signed by ``signer``?"""
    if os.name != "nt":
        return False
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:ECHO_CHECK_FILE; [Console]::Out.WriteLine($s.Status); "
              "[Console]::Out.WriteLine($s.SignerCertificate.GetNameInfo('SimpleName', $false))")
    shell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    try:
        done = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=120, creationflags=_NO_WINDOW,
                              env={**os.environ, "ECHO_CHECK_FILE": path})
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning(f"The signature could not be checked: {e}")
        return False
    return done.stdout.splitlines()[:2] == ["Valid", signer]


def _starts(path: str) -> bool:
    try:
        return subprocess.run([path, "--version"], capture_output=True, stdin=subprocess.DEVNULL, timeout=90,
                              env={**os.environ, "AGY_CLI_DISABLE_AUTO_UPDATE": "true"}, creationflags=_NO_WINDOW).returncode == 0
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning(f"The downloaded program does not start: {e}")
        return False


def _free_bytes(path: str) -> int:
    return shutil.disk_usage(path).free


class _Run:
    """One download."""

    def __init__(self) -> None:
        self.cancelled = threading.Event()
        self.phase = "downloading"  # downloading | checking | ready | failed
        self.done = 0
        self.message = ""
        self.began = time.monotonic()

    def go_on(self) -> None:
        if self.cancelled.is_set():
            raise _Stop("")


class AiPrograms:
    def __init__(self, root: str, releases: Optional[Dict[str, Release]] = None, *,
                 transport: Optional[httpx.BaseTransport] = None,
                 check_signature: Callable[[str, str], bool] = _signed_by, run_once: Callable[[str], bool] = _starts,
                 free_bytes: Callable[[str], int] = _free_bytes, retry_wait_s: float = 2.0):
        self.root = root
        self.releases = RELEASES.get((sys.platform, platform.machine()), {}) if releases is None else releases
        self._transport = transport
        self._check_signature = check_signature
        self._run_once = run_once
        self._free_bytes = free_bytes
        self._retry_wait_s = retry_wait_s
        self._runs: Dict[str, _Run] = {}
        self._lock = threading.Lock()
        self._sweep()

    # -- what is there --------------------------------------------------------------------------------------
    def path(self, ai: str) -> Optional[str]:
        """Echo's own copy of the program: the tested version, else an older one Echo got before."""
        release = self.releases.get(ai)
        if release is None:
            return None
        folder = os.path.join(self.root, ai)
        versions = [release.version]
        try:
            versions += sorted((v for v in os.listdir(folder) if not v.startswith(".")), reverse=True)
        except OSError:
            return None
        for version in versions:
            program = os.path.join(folder, version, *release.program.split("/"))
            if os.path.isfile(program):
                return program
        return None

    def _sweep(self) -> None:
        """Removes what a closed Echo left half-done, and versions that a newer one replaced."""
        for ai, release in self.releases.items():
            folder = os.path.join(self.root, ai)
            if not os.path.isdir(folder):
                continue
            newest = os.path.isfile(os.path.join(folder, release.version, *release.program.split("/")))
            for name in os.listdir(folder):
                if name.startswith(".new-") or (newest and name != release.version):
                    shutil.rmtree(os.path.join(folder, name), ignore_errors=True)

    def state(self, ai: str) -> Dict[str, Any]:
        release = self.releases.get(ai)
        with self._lock:
            run = self._runs.get(ai)
        phase = run.phase if run else "idle"
        left = None
        if run and phase == "downloading" and release and run.done > 1_000_000:
            spent = time.monotonic() - run.began
            if spent >= 3:
                left = round((release.size - run.done) * spent / run.done)
        return {
            "can_download": release is not None, "phase": phase, "done_bytes": run.done if run else 0,
            "total_bytes": release.size if release else 0, "disk_bytes": release.disk_size if release else 0,
            "seconds_left": left, "message": run.message if run else "",
        }

    # -- getting it ----------------------------------------------------------------------------------------
    def start(self, ai: str) -> Dict[str, Any]:
        """Starts the download, or joins the one under way."""
        release = self.releases.get(ai)
        if release is None:
            return self.state(ai)
        with self._lock:
            run = self._runs.get(ai)
            if run is None or run.phase not in ("downloading", "checking"):
                run = self._runs[ai] = _Run()
                needed = (release.size if release.archive else 0) + release.disk_size + SPARE_BYTES
                os.makedirs(self.root, exist_ok=True)
                if self._free_bytes(self.root) < needed:
                    run.message = f"There is not enough free space on this computer. About {needed / 1e9:.1f} GB is needed."
                    run.phase = "failed"
                else:
                    threading.Thread(target=self._work, args=(ai, release, run), name=f"get-{ai}", daemon=True).start()
        return self.state(ai)

    def cancel(self, ai: str) -> Dict[str, Any]:
        with self._lock:
            run = self._runs.get(ai)
            if run is not None and run.phase != "ready":
                run.cancelled.set()
                del self._runs[ai]
        return self.state(ai)

    def _work(self, ai: str, release: Release, run: _Run) -> None:
        folder = os.path.join(self.root, ai)
        new = os.path.join(folder, f".new-{uuid.uuid4().hex}")
        phase, message = "failed", FAILED
        try:
            content = os.path.join(new, "content")
            os.makedirs(content)
            target = os.path.join(new, "download") if release.archive else os.path.join(content, *release.program.split("/"))
            self._download(release, run, target)
            run.phase = "checking"
            self._check(release, run, target, content)
            self._put_in_place(run, content, os.path.join(folder, release.version))
            phase, message = "ready", ""
        except _Stop as stop:
            message = str(stop)
        except Exception as e:  # the reader gets a plain message, the log the reason
            logger.warning(f"The {ai} program could not be downloaded: {type(e).__name__}: {e}")
        finally:
            shutil.rmtree(new, ignore_errors=True)
            run.message, run.phase = message, phase

    def _put_in_place(self, run: _Run, content: str, final: str) -> None:
        """Windows refuses the move while another program, such as a virus scanner, has a file in it open."""
        for left in reversed(range(MAX_MOVES)):
            try:
                with self._lock:
                    run.go_on()
                    shutil.rmtree(final, ignore_errors=True)
                    os.rename(content, final)
                return
            except PermissionError as e:
                if not left:
                    raise
                logger.info(f"The program is still in use, trying again: {e}")
            if run.cancelled.wait(self._retry_wait_s):
                raise _Stop("")

    def _check(self, release: Release, run: _Run, target: str, content: str) -> None:
        digest = hashlib.sha256()
        with open(target, "rb") as f:
            while chunk := f.read(1 << 20):
                run.go_on()
                digest.update(chunk)
        if digest.hexdigest() != release.sha256:
            raise _Stop(WRONG_FILE)
        if release.archive:
            with tarfile.open(target, "r:gz") as archive:
                for member in archive:
                    run.go_on()
                    archive.extract(member, content, filter="data")  # refuses anything outside the folder
            os.remove(target)
        program = os.path.join(content, *release.program.split("/"))
        os.chmod(program, 0o755)
        if not self._check_signature(program, release.signer):
            raise _Stop(WRONG_FILE)
        run.go_on()
        if not self._run_once(program):
            raise _Stop(NOT_STARTING)

    def _download(self, release: Release, run: _Run, target: str) -> None:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        breaks = 0
        with httpx.Client(transport=self._transport, timeout=httpx.Timeout(30.0, read=60.0), trust_env=True) as client, \
                open(target, "wb") as out:
            while run.done < release.size:
                before = run.done
                try:
                    self._fetch(client, release, run, out)
                except httpx.TransportError as e:
                    breaks = 1 if run.done > before else breaks + 1
                    logger.info(f"The download was interrupted at {run.done} bytes: {type(e).__name__}")
                    if breaks > MAX_BREAKS:
                        raise _Stop(NO_INTERNET if run.done == 0 else FAILED) from e
                    if run.cancelled.wait(self._retry_wait_s):
                        raise _Stop("") from e
                    continue
                if run.done == before:
                    raise _Stop(FAILED)

    def _fetch(self, client: httpx.Client, release: Release, run: _Run, out: Any) -> None:
        """One request: from where the file stands to its end, or until the connection breaks."""
        url = httpx.URL(release.url)
        for _ in range(MAX_REDIRECTS + 1):
            run.go_on()
            if url.scheme != "https" or url.host not in release.hosts:
                logger.warning(f"The download was sent to another address: {url.host}")
                raise _Stop(FAILED)
            headers = {"Accept-Encoding": "identity", "User-Agent": "Bookhearth"}
            if run.done:
                headers["Range"] = f"bytes={run.done}-"
            with client.stream("GET", url, headers=headers) as answer:
                if answer.is_redirect:
                    url = url.join(answer.headers["location"])
                    continue
                if answer.status_code not in (200, 206):
                    logger.warning(f"The download was answered with {answer.status_code}")
                    raise _Stop(FAILED)
                if answer.status_code == 200:  # from the beginning, whatever was asked
                    out.seek(0)
                    out.truncate()
                    run.done = 0
                for chunk in answer.iter_bytes():
                    run.go_on()
                    if run.done + len(chunk) > release.size:
                        raise _Stop(WRONG_FILE)
                    out.write(chunk)
                    run.done += len(chunk)
                return
        raise _Stop(FAILED)
