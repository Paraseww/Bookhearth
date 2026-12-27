"""Runs AI tasks on a person's own Google account, through Google's Antigravity program (``agy``).

The same rules as ``codex_engine``: Echo only ever starts the unmodified program, shows a sign-in link only when it
points at Google, and never reads, copies or stores a credential. They stay in a folder of Echo's own, which the
program sees as the person's home folder. Only the version Echo was tested with is used.

The program is made for coding: it can run commands, open files and use a browser. All of that is refused in its
settings, and Echo talks to a small helper without tools (that also saves about 12,000 tokens a task). Everything goes
over ACP, Google's way for other apps to use the program: signed out, it says so and opens no page by itself.
"""
import base64
import json
import os
import re
import subprocess
import threading
import time
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

from app.services.claude_code import (COMPLETION_TIMEOUT, LOGIN_FINISH_TIMEOUT, AccountRefused, ContentFilterBlocked,
                                      UsageLimitReached, _MODEL_RE, _NO_WINDOW)
from app.services.codex_engine import CodexError, logger
from app.services.plan_engine import PlanEngine, json_in, seconds

# With "low" it named the right speaker for all 37 quotes of a real chapter.
DEFAULT_MODEL = "gemini-helium-low"
MODEL_CHOICES = (DEFAULT_MODEL,)
# The program silently drops the end of a message over about 192,000 bytes (measured 2026-12-27), and Echo's
# instructions stand there.
MAX_MESSAGE_BYTES = 190_000
STATUS_TIMEOUT = 45.0

_GEMINI = ".gemini"
_DATA = f"{_GEMINI}/antigravity-cli"
_HELPER = "echo-helper"
_FILES = {
    f"{_DATA}/settings.json": json.dumps({
        "toolPermission": "request-review", "historySize": 0, "showFeedbackSurvey": False,
        "useG1Credits": False,  # past the plan's limit the program could spend credits the person paid for
        "permissions": {"allow": [], "deny": [f"{what}(*)" for what in (
            "command", "read_file", "write_file", "read_url", "execute_url", "download_url", "mcp")]},
    }, indent=2) + "\n",
    f"{_GEMINI}/config/agents/{_HELPER}.md": (
        f"---\nname: {_HELPER}\ndescription: Answers one question about a book's text. Uses no tools.\n"
        "excludeDefaultComponents: true\ntools: []\n---\n\n"
        "You help a reading app with the text of a book. Answer only from the message, in exactly the format it asks "
        "for. Use no tools.\n"),
}
_ENVIRONMENT = {"AGY_CLI_DISABLE_AUTO_UPDATE": "true", "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "1"}
# A key or setting on the computer could send the task to another account.
_NOT_PASSED_ON = ("GEMINI_", "GOOGLE_", "AGY_", "ANTIGRAVITY_")

NOT_INSTALLED = "The Gemini program is not on this computer."
NOT_SIGNED_IN = "Gemini is not signed in. Open your profile and sign in."

_CODE_RE = re.compile(r"^[\x21-\x7e]{8,1000}$")
_LIMIT_RE = re.compile(r"resource_exhausted|quota|usage limit|rate limit|weekly limit|exhausted your capacity|too many requests",
                       re.IGNORECASE)
_SIGNED_OUT_RE = re.compile(r"please sign in|not signed in|authentication required|unauthenticated|invalid_grant|"
                            r"waiting for authentication", re.IGNORECASE)
_BANNED_RE = re.compile(r"terms of service|disabled in this account|permission_denied|not eligible|403 forbidden", re.IGNORECASE)


class GeminiLimitReached(CodexError, UsageLimitReached):
    pass


class GeminiRefused(CodexError, AccountRefused):
    pass


def google_link(value: Optional[str]) -> Optional[str]:
    """``value`` only if it is an https link to Google's sign-in page."""
    try:
        url = urlparse(value or "")
    except ValueError:
        return None
    if (url.scheme != "https" or (url.hostname or "").lower() != "accounts.google.com" or url.username or url.password
            or not url.path.startswith("/o/oauth2/")):
        return None
    return value


class GeminiEngine(PlanEngine):
    NAME = "Gemini"
    FOLDER = "google"
    NOT_INSTALLED = NOT_INSTALLED
    NOT_SIGNED_IN = NOT_SIGNED_IN
    LOGIN_INPUT = subprocess.PIPE  # the reader brings a code back from Google's page
    SIGN_IN_FILE = f"{_DATA}/antigravity-oauth-token"
    LEFT_BEHIND = tuple(f"{_DATA}/{name}" for name in (
        "brain", "conversations", "implicit", "media_cas", "annotations", "presence", "log", "cli.log",
        "conversation_summaries.db", "conversation_summaries.db-wal", "conversation_summaries.db-shm"))
    link_of = staticmethod(google_link)
    max_message_bytes = MAX_MESSAGE_BYTES

    # -- finding and starting the program ---------------------------------------------------------------
    def _resolve(self) -> Optional[List[str]]:
        if self._fixed_command:
            return self._fixed_command
        if os.environ.get("ECHO_DISABLE_GEMINI") == "1":
            return None
        found = (os.environ.get("ECHO_GEMINI_CLI") or "").strip().strip('"') or self._own_copy()
        return [found] if found else None

    def _start(self) -> tuple:
        cmd = self.command()
        if cmd is None:
            raise CodexError(NOT_INSTALLED)
        home = self.config_dir()
        self._write_settings(home)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(_NOT_PASSED_ON)}
        return list(cmd), {**env, **_ENVIRONMENT, "USERPROFILE": home, "HOME": home}

    def _write_settings(self, home: str) -> None:
        with self._lock:
            for name, text in _FILES.items():
                path = os.path.join(home, name)
                try:
                    with open(path, encoding="utf-8") as f:
                        if f.read() == text:
                            continue
                except (OSError, ValueError):
                    pass
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)

    def _acp(self, *more: str) -> List[str]:
        return ["acp", *more, "--gemini-dir", os.path.join(self.config_dir(), _GEMINI), "--app-data-dir", os.path.basename(_DATA)]

    # -- sign-in and plan -------------------------------------------------------------------------------
    def _ask_account(self) -> None:
        """Is the account still signed in, and is its plan used up? From the program itself (this uses nothing of it)."""
        mark = self._sign_in_mark()
        said, out = "", {}
        try:
            proc = self._run(["usage", "--json"], timeout=STATUS_TIMEOUT)
            said, out = proc.stderr or "", json_in(proc.stdout)
        except CodexError as e:
            logger.info(f"Could not read the Gemini sign-in status: {e}")
        with self._lock:
            if out.get("status") == "SUCCESS":
                self._signed_in, self._full_until = True, _used_up_until(out)
            elif self._signed_in is None or _SIGNED_OUT_RE.search(said):
                self._signed_out()
                self.unsure = not _SIGNED_OUT_RE.search(said)
            # Otherwise (no internet): what was known stays.
            self._status_at, self._mark = time.time(), mark

    def _login_args(self, device: bool) -> List[str]:
        return self._acp("--login")

    def submit_code(self, code: str) -> Dict[str, Any]:
        """Passes the code from Google's page to the waiting sign-in."""
        value = (code or "").strip()
        if not _CODE_RE.match(value):
            raise CodexError("That does not look like a sign-in code. Copy it again from Google’s page.")
        with self._flow_lock:
            flow = self._flow
        gone = CodexError("This sign-in is no longer available. Start sign-in again.")
        if flow is None or flow.phase != "waiting":
            raise gone
        try:
            flow.process.stdin.write(value + "\n")
            flow.process.stdin.flush()
        except (OSError, ValueError) as e:
            raise gone from e
        if not flow.done.wait(LOGIN_FINISH_TIMEOUT):
            self._end(flow, "failed", "Google did not accept the code in time. Start sign-in again.")
        return self.login_state()

    def logout(self) -> Dict[str, Any]:
        """Signs out through the program; a sign-in it leaves behind is removed, so signed out is signed out."""
        super().logout()
        try:
            os.remove(os.path.join(self.config_dir(), self.SIGN_IN_FILE))
        except OSError:
            pass
        return self.status(force=True)

    # -- answers ----------------------------------------------------------------------------------------
    def complete(self, system_prompt: str, user_prompt: str, model: Optional[str] = None, json_mode: bool = False,
                 timeout: float = COMPLETION_TIMEOUT, images: Optional[List[bytes]] = None) -> str:
        """Sends one task (optionally with JPEG page images) to Gemini and returns its text answer."""
        self._local.usage = None
        chosen = (model or "").strip() or DEFAULT_MODEL
        if not _MODEL_RE.match(chosen):
            raise CodexError(f"Unsupported model name: {chosen!r}")
        parts = [system_prompt.strip(), user_prompt.strip()]
        if json_mode:
            parts.append("Reply with JSON only: no code fences and no text before or after it.")
        text = "\n\n".join(p for p in parts if p)
        if not self.is_installed():
            raise CodexError(NOT_INSTALLED)
        if len(text.encode("utf-8")) > MAX_MESSAGE_BYTES:
            raise CodexError("This text is too long for Gemini to read at once.")
        if not self.status()["signed_in"]:
            raise GeminiRefused(NOT_SIGNED_IN)
        if self._full_until and self._full_until > time.time():
            raise self._limit()
        message = [{"type": "image", "mimeType": "image/jpeg", "data": base64.b64encode(i).decode("ascii")} for i in images or []]
        with self._task():
            return self._talk([*message, {"type": "text", "text": text}], chosen, timeout)

    def _talk(self, message: List[Dict[str, Any]], model: str, timeout: float) -> str:
        cmd, env = self._start()
        try:
            process = subprocess.Popen(cmd + self._acp("--agent", _HELPER, "--disable-telemetry"), stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                       errors="replace", cwd=self._run_dir(), env=env, creationflags=_NO_WINDOW)
        except OSError as e:
            raise self._not_started(e) from e
        late = threading.Event()

        def stop() -> None:
            late.set()
            process.kill()

        timer = threading.Timer(timeout, stop)
        timer.daemon = True
        timer.start()
        answer: List[str] = []
        try:
            ask = _Conversation(process, answer.append)
            ask("initialize", {"protocolVersion": 1, "clientCapabilities": {}, "clientInfo": {"name": "echo", "version": "1"}})
            session = ask("session/new", {"cwd": self._run_dir(), "mcpServers": []})["sessionId"]
            ask("session/set_model", {"sessionId": session, "modelId": model})
            result = ask("session/prompt", {"sessionId": session, "prompt": message})
        except _Said as e:
            raise self._failure(str(e)) from None
        except (OSError, ValueError, KeyError, EOFError) as e:
            if late.is_set():
                raise CodexError("Gemini took too long to answer.") from e
            raise CodexError("The Gemini program stopped before it answered.") from e
        finally:
            timer.cancel()
            process.kill()
            process.wait()
            for pipe in (process.stdin, process.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass
        usage = result.get("usage")
        if isinstance(usage, dict):
            cached = int(usage.get("cachedReadTokens") or 0)  # counted apart from the input
            self._count({"input_tokens": int(usage.get("inputTokens") or 0) + cached, "cached_input_tokens": cached,
                         "output_tokens": usage.get("outputTokens")})
        reason = result.get("stopReason")
        if reason == "refusal":
            raise ContentFilterBlocked("Gemini refused to answer.")
        if reason == "max_tokens":
            raise CodexError("Gemini's answer was cut off.")
        return "".join(answer).strip()

    def _limit(self, detail: str = "") -> GeminiLimitReached:
        return GeminiLimitReached(f"Your Gemini usage limit was reached. {detail[:200]}".strip(), self._full_until)

    def _failure(self, detail: str) -> Exception:
        low = detail.lower()
        if _LIMIT_RE.search(detail):
            self.status(force=True)  # when it can be used again
            return self._limit(detail)
        if _SIGNED_OUT_RE.search(detail):
            self._forget_status()
            return GeminiRefused(NOT_SIGNED_IN)
        if _BANNED_RE.search(detail):
            self._forget_status()
            return GeminiRefused(f"Google did not accept your account. {detail[:200]}")
        if any(s in low for s in ("no such host", "dial tcp", "connection", "network", "timed out", "unavailable")):
            return CodexError("Gemini could not be reached. Check your internet connection.")
        if "unknown model" in low or "invalid model" in low or "unknown agent" in low:
            return CodexError("The Gemini program on this computer needs an update.")
        return CodexError(f"Gemini returned an error: {detail[:300]}")


class _Said(Exception):
    """The program answered with an error; the text is its own."""


class _Conversation:
    """One question at a time to the program (JSON lines, ACP)."""

    def __init__(self, process: subprocess.Popen, on_text: Callable[[str], Any]):
        self._process, self._on_text, self._number = process, on_text, 0

    def _send(self, message: Dict[str, Any]) -> None:
        self._process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self._process.stdin.flush()

    def __call__(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        self._number += 1
        self._send({"id": self._number, "method": method, "params": params})
        for line in self._process.stdout:
            said = json_in(line)
            if "method" in said:
                update = (said.get("params") or {}).get("update") or {}
                if update.get("sessionUpdate") == "agent_message_chunk":
                    self._on_text(str((update.get("content") or {}).get("text") or ""))
                elif said["method"] == "session/request_permission":
                    self._send({"id": said.get("id"), "result": {"outcome": {"outcome": "cancelled"}}})
                elif "id" in said:
                    self._send({"id": said["id"], "error": {"code": -32601, "message": "Not available"}})
            elif said.get("id") == self._number:
                if said.get("error"):
                    raise _Said(_error_text(said["error"]))
                return said.get("result") or {}
        raise EOFError


def _error_text(error: Any) -> str:
    if not isinstance(error, dict):
        return str(error)
    data = error.get("data")
    more = data if isinstance(data, str) else json.dumps(data) if data else ""
    return f"{error.get('message') or 'no reason given'} {more}".strip()


def _used_up_until(out: Dict[str, Any]) -> Optional[float]:
    """When Gemini can be used again, if any of its limits (5 hours, the week) is used up. A paid plan also has limits
    for other companies' models: those do not matter here."""
    groups = ((out.get("command") or {}).get("data") or {}).get("groups") or []
    ends = [seconds(b.get("reset_time")) for g in groups if "gemini" in str(g.get("name")).lower()
            for b in g.get("buckets") or [] if isinstance(b.get("remaining_fraction"), (int, float)) and b["remaining_fraction"] <= 0]
    return max((e for e in ends if e), default=None)
