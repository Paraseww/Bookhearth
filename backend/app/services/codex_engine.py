"""Runs AI tasks on a person's own ChatGPT plan, through OpenAI's Codex program.

The same rules as ``claude_code``: Echo only ever starts the unmodified ``codex`` program (``codex exec``,
``codex login``, ``codex login status``, ``codex logout``), shows a sign-in link only when it points at OpenAI, and
never reads, copies or stores a credential. They stay in a folder of Echo's own (``CODEX_HOME``), so the sign-in of a
Codex already on the computer is neither used nor changed.

Codex is made for coding: it can run commands, read files and use the person's connected apps. Echo sends it text from
books, so all of that is switched off (``_SWITCHED_OFF``); it can only answer.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

from app.services.claude_code import (_ANSI_RE, _MODEL_RE, _NO_WINDOW, _URL_RE, COMPLETION_TIMEOUT, LOGIN_LIFETIME,
                                      LOGIN_LINK_TIMEOUT, MAX_LOGIN_OUTPUT, MAX_PARALLEL_CALLS, NOT_FOUND_RETRY_SECONDS,
                                      STATUS_TTL_SIGNED_IN, STATUS_TTL_SIGNED_OUT, AccountRefused,
                                      ContentFilterBlocked, UsageLimitReached, file_mark)

logger = logging.getLogger("codex_engine")

# Measured 2026-12-23 on real chapters: this pair named speakers and fixed words nearly as well as Claude; Codex's own
# default did clearly worse, so the model is always named.
DEFAULT_MODEL = "gpt-6-luna"
EFFORT = "medium"
MODEL_CHOICES = (DEFAULT_MODEL,)

SIGN_IN_FILE = "auth.json"  # only looked at from outside (is it there, did it change), never opened
SIGN_IN_HOST = "auth.openai.com"
_USER_CODE_RE = re.compile(r"^\s*([A-Z0-9]{4,5}-[A-Z0-9]{4,6})\s*$", re.MULTILINE)

# Everything Codex could do besides answering. Checked against the real program (0.180.0).
_SWITCHED_OFF = (
    "shell_tool", "unified_exec", "code_mode_host", "apps", "plugins", "remote_plugin", "hooks", "multi_agent",
    "browser_use", "browser_use_external", "browser_use_full_cdp_access", "computer_use", "in_app_browser",
    "in_app_local_automation", "image_generation", "view_image", "goals", "tool_suggest", "skill_mcp_dependency_install",
    "workspace_dependencies", "sleep_tool",
)
# A key on the computer would be billed to someone else's account: only the person's own sign-in is used.
_KEY_VARS = ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")

LIMITS_TIMEOUT = 20.0  # seconds to wait for the program to say when the plan resets

NOT_INSTALLED = "The ChatGPT program is not on this computer."
NOT_SIGNED_IN = "ChatGPT is not signed in. Open your profile and sign in."


class CodexError(RuntimeError):
    """A problem a person can act on: not installed, not signed in, limit reached, no internet."""


class ChatGptLimitReached(CodexError, UsageLimitReached):
    pass


class ChatGptRefused(CodexError, AccountRefused):
    pass


def openai_link(value: Optional[str]) -> Optional[str]:
    """``value`` only if it is an https link to OpenAI's sign-in site."""
    try:
        url = urlparse(value or "")
    except ValueError:
        return None
    if url.scheme != "https" or (url.hostname or "").lower() != SIGN_IN_HOST or url.username or url.password:
        return None
    return value


class _LoginFlow:
    def __init__(self, process: subprocess.Popen, device: bool):
        self.id = uuid.uuid4().hex
        self.process = process
        self.device = device
        self.output = ""
        self.link: Optional[str] = None
        self.code: Optional[str] = None
        self.ready = threading.Event()
        self.done = threading.Event()  # the program ended and the result is known
        self.phase = "starting"  # starting | waiting | succeeded | failed | cancelled | expired
        self.message = ""
        self.expires_at = time.time() + LOGIN_LIFETIME

    @property
    def open(self) -> bool:
        return self.phase in ("starting", "waiting")


class CodexEngine:
    """Also the base of ``GrokEngine`` and ``GeminiEngine``: finding and starting the program and signing in work the same way."""
    NAME = "ChatGPT"
    FOLDER = "chatgpt"
    NOT_INSTALLED = NOT_INSTALLED
    NOT_SIGNED_IN = NOT_SIGNED_IN
    LOGIN_INPUT = subprocess.DEVNULL  # nothing to type into the program
    link_of = staticmethod(openai_link)

    def __init__(self, command: Optional[List[str]] = None, config_dir: Optional[str] = None,
                 workdir: Optional[str] = None, own_copy: Optional[Callable[[], Optional[str]]] = None):
        self._fixed_command = list(command) if command else None
        self._command: Optional[List[str]] = None
        self._command_checked_at = 0.0
        self._config_dir = config_dir
        self._workdir = workdir
        self._own_copy = own_copy or (lambda: None)  # the program Echo downloaded itself (services/ai_programs.py)
        # Called with each finished call's usage (the user's usage ledger; services/usage_ledger.py).
        self.on_usage: Optional[Callable[[Dict[str, Any]], None]] = None
        self._lock = threading.Lock()
        self._signed_in: Optional[bool] = None
        self.unsure = False  # "not signed in" only because nobody could be asked (no internet, the program failed)
        self._status_at = 0.0
        self._mark: Any = None  # the sign-in file as it was when the status was read
        self._slots = threading.BoundedSemaphore(MAX_PARALLEL_CALLS)
        self._flow: Optional[_LoginFlow] = None
        self._flow_lock = threading.Lock()
        self._local = threading.local()  # usage per thread: parallel calls do not mix

    # -- finding and starting the program ---------------------------------------------------------------
    def _resolve(self) -> Optional[List[str]]:
        if self._fixed_command:
            return self._fixed_command
        if os.environ.get("ECHO_DISABLE_CODEX") == "1":
            return None
        custom = (os.environ.get("ECHO_CODEX_CLI") or "").strip().strip('"')
        found = custom or shutil.which("codex") or self._own_copy()
        return [found] if found else None

    def command(self) -> Optional[List[str]]:
        """The command that starts Codex, or ``None`` when it is not on this computer."""
        with self._lock:
            now = time.time()
            if self._command is None and (now - self._command_checked_at >= NOT_FOUND_RETRY_SECONDS or self._own_copy()):
                self._command = self._resolve()
                self._command_checked_at = now
            return self._command

    def is_installed(self) -> bool:
        return self.command() is not None

    def _run_dir(self) -> str:
        # An empty directory of our own, so no project files or instructions are picked up.
        path = self._workdir or os.path.join(tempfile.gettempdir(), f"echo-{self.FOLDER}")
        os.makedirs(path, exist_ok=True)
        return path

    def config_dir(self) -> str:
        """Folder where Codex keeps Echo's own sign-in, apart from any other Codex on the computer."""
        path = self._config_dir or os.path.join(os.path.expanduser("~"), ".echo-audiobook", self.FOLDER)
        os.makedirs(path, mode=0o700, exist_ok=True)
        return path

    def _start(self) -> tuple:
        """(command, environment) that starts Codex on Echo's own sign-in."""
        cmd = self.command()
        if cmd is None:
            raise CodexError(self.NOT_INSTALLED)
        env = {k: v for k, v in os.environ.items() if k not in _KEY_VARS}
        env["CODEX_HOME"] = self.config_dir()
        return list(cmd), env

    def _not_started(self, e: OSError) -> CodexError:
        with self._lock:
            self._command = None  # look for it again next time
            self._command_checked_at = 0.0
        return CodexError(f"The {self.NAME} program could not be started: {e}")

    def _run(self, args: List[str], input_text: Optional[str] = None, timeout: float = 60.0,
             cwd: Optional[str] = None) -> subprocess.CompletedProcess:
        cmd, env = self._start()
        try:
            return subprocess.run(
                cmd + args, input=input_text, stdin=None if input_text is not None else subprocess.DEVNULL,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, cwd=cwd or self._run_dir(), env=env, creationflags=_NO_WINDOW,
            )
        except subprocess.TimeoutExpired as e:
            raise CodexError(f"{self.NAME} took too long to answer.") from e
        except OSError as e:
            raise self._not_started(e) from e

    # -- sign-in status ---------------------------------------------------------------------------------
    def status(self, force: bool = False) -> Dict[str, Any]:
        """``{installed, signed_in}``; the sign-in is cached for a short while."""
        if not self.is_installed():
            return {"installed": False, "signed_in": False}
        with self._lock:
            ttl = STATUS_TTL_SIGNED_IN if self._signed_in else STATUS_TTL_SIGNED_OUT
            if not force and self._signed_in is not None and (
                    time.time() - self._status_at < ttl and self._mark == file_mark(self.config_dir(), SIGN_IN_FILE)):
                return {"installed": True, "signed_in": self._signed_in}
        mark = file_mark(self.config_dir(), SIGN_IN_FILE)  # before asking: a change during the check is seen at the next look
        signed_in = unsure = False
        try:
            proc = self._run(["login", "status"], timeout=45)
            # An API key also counts as a sign-in for Codex; Echo uses only the person's ChatGPT plan.
            signed_in = proc.returncode == 0 and "using chatgpt" in f"{proc.stdout}{proc.stderr}".lower()
        except CodexError as e:
            unsure = True
            logger.info(f"Could not read the ChatGPT sign-in status: {e}")
        with self._lock:
            self.unsure = unsure
            self._signed_in, self._status_at, self._mark = signed_in, time.time(), mark
        return {"installed": True, "signed_in": signed_in}

    def is_ready(self) -> bool:
        return bool(self.status()["signed_in"])

    def _forget_status(self) -> None:
        with self._lock:
            self._signed_in = None

    # -- answers ----------------------------------------------------------------------------------------
    @property
    def last_usage(self) -> Optional[Dict[str, Any]]:
        """Usage of this thread's most recent call (None if it had no result)."""
        return getattr(self._local, "usage", None)

    def complete(self, system_prompt: str, user_prompt: str, model: Optional[str] = None, json_mode: bool = False,
                 timeout: float = COMPLETION_TIMEOUT, images: Optional[List[bytes]] = None) -> str:
        """Sends one task (optionally with JPEG page images) to ChatGPT and returns its text answer."""
        self._local.usage = None
        chosen = (model or "").strip() or DEFAULT_MODEL
        if not _MODEL_RE.match(chosen):
            raise CodexError(f"Unsupported model name: {chosen!r}")
        args = ["exec", "--json", "--skip-git-repo-check", "--ephemeral", "-s", "read-only",
                "--web-search", "disabled", "--no-subagents", "-m", chosen, "--effort", EFFORT]
        for feature in _SWITCHED_OFF:
            args += ["--disable", feature]
        parts = [system_prompt.strip(), user_prompt.strip()]
        if json_mode:
            parts.append("Reply with JSON only: no code fences and no text before or after it.")
        prompt = "\n\n".join(p for p in parts if p) + "\n"
        # Codex takes pictures as files: written just for this call.
        with tempfile.TemporaryDirectory(prefix="pages-", dir=self._run_dir(), ignore_cleanup_errors=True) as folder:
            for n, image in enumerate(images or [], 1):
                path = os.path.join(folder, f"{n}.jpg")
                with open(path, "wb") as f:
                    f.write(image)
                args += ["-i", path]
            with self._slots:
                proc = self._run(args + ["-"], input_text=prompt, timeout=timeout)
        return self._read_result(proc)

    def _read_result(self, proc: subprocess.CompletedProcess) -> str:
        answer, failure, usage = None, "", None
        for line in (proc.stdout or "").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            item = event.get("item") if isinstance(event.get("item"), dict) else {}
            if event.get("type") == "item.completed" and item.get("type") == "agent_message":
                answer = str(item.get("text") or "")  # the last one is the answer
            elif event.get("type") == "turn.failed":
                error = event.get("error")
                failure = str(error.get("message") if isinstance(error, dict) else error or "") or "no reason given"
            elif event.get("type") == "turn.completed":
                usage = event.get("usage")
        if isinstance(usage, dict):
            self._count(usage)
        if proc.returncode == 0 and answer is not None and not failure:
            return answer.strip()
        raise self._failure(failure or (proc.stderr or "").strip() or f"exit code {proc.returncode}")

    def _count(self, usage: Dict[str, Any]) -> None:
        """Codex counts reused (cached) tokens inside its input; Echo's ledger keeps them apart, as Claude does."""
        def num(key: str) -> int:
            return int(usage.get(key) or 0)

        cached = num("cached_input_tokens")
        counted = {"input_tokens": max(0, num("input_tokens") - cached), "cache_read_input_tokens": cached,
                   "output_tokens": num("output_tokens")}
        self._local.usage = counted
        if self.on_usage is not None:
            try:
                self.on_usage(counted)
            except Exception as e:  # counting must never break the call
                logger.warning(f"Could not record ChatGPT usage: {e}")

    def _failure(self, detail: str) -> Exception:
        low = detail.lower()
        if "content_filter" in low or "content policy" in low or "content filter" in low:
            return ContentFilterBlocked("ChatGPT's content filter blocked the answer.")
        if "usage limit" in low or "rate limit" in low or "quota" in low:
            return ChatGptLimitReached(f"Your ChatGPT plan's usage limit was reached. {detail[:200]}", self._reset_time())
        if any(s in low for s in ("not logged in", "log in again", "sign in again", "unauthorized", "access token")):
            self._forget_status()
            return ChatGptRefused(NOT_SIGNED_IN)
        if any(s in low for s in ("error sending request", "stream disconnected", "connection", "dns", "timed out")):
            return CodexError("ChatGPT could not be reached. Check your internet connection.")
        if "unexpected argument" in low or "unknown feature flag" in low:
            return CodexError("The ChatGPT program on this computer needs an update.")
        return CodexError(f"ChatGPT returned an error: {detail[:300]}")

    def _reset_time(self) -> Optional[float]:
        """When the plan can be used again, asked from the program itself (this uses nothing of the plan). Only the
        limits are asked for, never who the person is. None when it does not say."""
        cmd, env = self._start()
        asks = ({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "echo", "title": "Bookhearth", "version": "1"}}},
                {"method": "initialized"}, {"id": 2, "method": "account/rateLimits/read"})
        try:
            process = subprocess.Popen(cmd + ["app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                       cwd=self._run_dir(), env=env, creationflags=_NO_WINDOW)
        except OSError:
            return None
        stop = threading.Timer(LIMITS_TIMEOUT, process.kill)
        stop.daemon = True
        stop.start()
        try:
            process.stdin.write("".join(json.dumps(a) + "\n" for a in asks))
            process.stdin.flush()
            for line in process.stdout:
                reply = json.loads(line)
                if isinstance(reply, dict) and reply.get("id") == 2:
                    limits = (reply.get("result") or {}).get("rateLimits") or {}
                    full = [w["resetsAt"] for w in (limits.get("primary"), limits.get("secondary"))
                            if w and w.get("usedPercent", 0) >= 100 and w.get("resetsAt")]
                    return float(max(full)) if full else None
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
            logger.info(f"Could not read when the ChatGPT plan resets: {type(e).__name__}")
        finally:
            stop.cancel()
            process.kill()
            process.communicate()
        return None

    # -- sign-in / sign-out (always through the program's own commands) -----------------------------------
    def login_state(self) -> Dict[str, Any]:
        with self._flow_lock:
            flow = self._flow
        if flow is None:
            return self._state("idle")
        if flow.open and time.time() > flow.expires_at:
            self._end(flow, "expired", "The sign-in link expired. Start sign-in again.")
        waiting = flow.phase == "waiting"
        return self._state(flow.phase, flow.message, flow_id=flow.id, link=flow.link if waiting else None,
                           code=flow.code if waiting else None, expires_at=flow.expires_at if waiting else None)

    @staticmethod
    def _state(phase: str, message: str = "", *, flow_id: Optional[str] = None, link: Optional[str] = None,
               code: Optional[str] = None, expires_at: Optional[float] = None) -> Dict[str, Any]:
        return {"phase": phase, "flow_id": flow_id, "authorization_url": link, "user_code": code,
                "expires_at": expires_at, "message": message}

    def _login_args(self, device: bool) -> List[str]:
        return ["login"] + (["--device-auth"] if device else [])

    def start_login(self, device: bool = False) -> Dict[str, Any]:
        """Starts Codex's own sign-in. The browser comes back to it by itself; with ``device`` the person types a
        short code on OpenAI's page instead (for when the browser cannot come back)."""
        cmd, env = self._start()
        if self.status(force=True)["signed_in"]:
            return self._state("succeeded", "Already signed in.")
        with self._flow_lock:
            flow = self._flow
            if flow is not None and flow.open and (flow.device != device or time.time() > flow.expires_at):
                self._end(flow, "cancelled", "Sign-in cancelled.")
            if flow is None or not flow.open:
                try:
                    process = subprocess.Popen(
                        cmd + self._login_args(device),
                        stdin=self.LOGIN_INPUT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace", bufsize=1,
                        cwd=self._run_dir(), env=env, creationflags=_NO_WINDOW,
                    )
                except OSError as e:
                    raise self._not_started(e) from e
                flow = self._flow = _LoginFlow(process, device)
                threading.Thread(target=self._watch_login, args=(flow,), daemon=True, name=f"{self.NAME}Login").start()
        if not flow.ready.wait(LOGIN_LINK_TIMEOUT):
            self._end(flow, "failed", f"The {self.NAME} program did not show a sign-in link. Try again.")
        return self.login_state()

    def _watch_login(self, flow: _LoginFlow) -> None:
        try:
            for line in flow.process.stdout or ():
                if len(flow.output) < MAX_LOGIN_OUTPUT:
                    flow.output += _ANSI_RE.sub("", line)
                if flow.link is None:
                    flow.link = next((link for link in map(self.link_of, _URL_RE.findall(flow.output)) if link), None)
                if flow.device and flow.code is None:
                    found = _USER_CODE_RE.search(flow.output)
                    flow.code = found.group(1) if found else None
                if flow.phase == "starting" and flow.link and (flow.code or not flow.device):
                    flow.phase = "waiting"
                    flow.ready.set()
        except (OSError, ValueError):
            pass
        flow.process.wait()
        if flow.open:
            if self.status(force=True)["signed_in"]:
                flow.phase, flow.message = "succeeded", "Signed in."
            else:
                flow.phase, flow.message = "failed", "Sign-in did not complete. Start sign-in again."
                logger.info(f"{self.NAME} sign-in ended without success (exit code {flow.process.returncode})")
        flow.ready.set()
        flow.done.set()

    def cancel_login(self) -> Dict[str, Any]:
        with self._flow_lock:
            flow = self._flow
        if flow is not None and flow.open:
            self._end(flow, "cancelled", "Sign-in cancelled.")
        return self.login_state()

    @staticmethod
    def _end(flow: _LoginFlow, phase: str, message: str) -> None:
        if flow.open:
            flow.phase, flow.message = phase, message
        try:
            if flow.process.poll() is None:
                flow.process.kill()
        except OSError:
            pass
        flow.ready.set()

    def logout(self) -> Dict[str, Any]:
        """Signs Echo's own sign-in out. The same program used elsewhere on the computer stays signed in."""
        self.cancel_login()
        self._run(["logout"], timeout=60)
        return self.status(force=True)
