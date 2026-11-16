"""Runs AI tasks through the Claude Code program installed on this computer.

This is how the app uses a person's own Claude subscription. Anthropic allows an
end user to sign in to the *unmodified* Claude Code program with their
subscription, and does not allow other apps to offer their own claude.ai login or
to collect, store or pass along its tokens. So this module:

- only ever starts the ``claude`` program as published (``claude -p``,
  ``claude auth login``, ``claude auth status``, ``claude auth logout``);
- shows the sign-in link that program prints, and only when it points at an
  Anthropic site; the sign-in itself completes on Anthropic's page;
- never reads, copies or stores a credential. They stay inside Claude Code.

On Windows the program is also looked for inside WSL, where it is often installed.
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
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

logger = logging.getLogger("claude_code")

INSTALL_URL = "https://claude.com/product/claude-code"

# The only instruction passed on the command line. It contains nothing that needs
# shell quoting; the real task text always travels through stdin.
SYSTEM_PROMPT = (
    "You are a text-processing engine for an audiobook app. Follow the instructions in the "
    "user message exactly and reply with only the requested output."
)

# Anthropic's own sign-in pages. Nothing else from the program's output is ever shown as a link.
SIGN_IN_HOSTS = ("claude.com", "claude.ai", "console.anthropic.com", "platform.claude.com", "anthropic.com")

MODEL_CHOICES = ("sonnet", "haiku", "opus", "default")
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-\[\]]{0,63}$")
_CODE_RE = re.compile(r"^[A-Za-z0-9_\-#.:]{8,1024}$")
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
_URL_RE = re.compile(r"https://\S+")

# Sign-in state is re-read rarely once signed in (a failed call resets it at once).
STATUS_TTL_SIGNED_IN = 120.0
STATUS_TTL_SIGNED_OUT = 10.0
NOT_FOUND_RETRY_SECONDS = 30.0
LOGIN_LINK_TIMEOUT = 40.0
LOGIN_LIFETIME = 15 * 60.0
LOGIN_FINISH_TIMEOUT = 90.0
COMPLETION_TIMEOUT = 600.0
MAX_PARALLEL_CALLS = 2
MAX_LOGIN_OUTPUT = 32_768

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ClaudeCodeError(RuntimeError):
    """A problem a person can act on: not installed, not signed in, limit reached."""


def sign_in_link(value: Optional[str]) -> Optional[str]:
    """Returns ``value`` only if it is an https link to one of Anthropic's sign-in sites."""
    if not value:
        return None
    try:
        url = urlparse(value)
    except ValueError:
        return None
    host = (url.hostname or "").lower()
    trusted = any(host == allowed or host.endswith(f".{allowed}") for allowed in SIGN_IN_HOSTS)
    if url.scheme != "https" or not trusted or url.username or url.password:
        return None
    return value


def find_sign_in_link(output: str) -> Optional[str]:
    """The first Anthropic sign-in link in the program's output, if any."""
    for match in _URL_RE.finditer(_ANSI_RE.sub("", output)):
        link = sign_in_link(match.group(0).rstrip(").,;'\""))
        if link:
            return link
    return None


class _LoginFlow:
    def __init__(self, process: subprocess.Popen):
        self.id = uuid.uuid4().hex
        self.process = process
        self.output = ""
        self.link: Optional[str] = None
        self.link_ready = threading.Event()
        self.done = threading.Event()
        self.phase = "starting"  # starting | waiting | succeeded | failed | cancelled | expired
        self.message = ""
        self.expires_at = time.time() + LOGIN_LIFETIME
        self.code_sent = False


class ClaudeCodeEngine:
    def __init__(self, command: Optional[List[str]] = None, workdir: Optional[str] = None):
        self._fixed_command = list(command) if command else None
        self._command: Optional[List[str]] = None
        self._command_checked_at = 0.0
        self._via: Optional[str] = None
        self._resolve_lock = threading.Lock()
        self._status: Optional[Dict[str, Any]] = None
        self._status_at = 0.0
        self._status_lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(MAX_PARALLEL_CALLS)
        self._flow: Optional[_LoginFlow] = None
        self._flow_lock = threading.Lock()
        self._workdir = workdir

    # ------------------------------------------------------------------
    # Finding the program
    # ------------------------------------------------------------------
    def _resolve(self) -> Optional[List[str]]:
        if self._fixed_command:
            self._via = "custom"
            return self._fixed_command
        if os.environ.get("ECHO_DISABLE_CLAUDE_CODE") == "1":
            return None
        custom = (os.environ.get("ECHO_CLAUDE_CLI") or "").strip().strip('"')
        if custom:
            self._via = "custom"
            return [custom]
        found = shutil.which("claude")
        if found:
            self._via = "local"
            return [found]
        if os.name == "nt":
            wsl = shutil.which("wsl.exe")
            if wsl:
                try:
                    probe = subprocess.run(
                        [wsl, "-e", "bash", "-lc", "command -v claude"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                        stdin=subprocess.DEVNULL, timeout=30, creationflags=_NO_WINDOW,
                    )
                    if probe.returncode == 0 and probe.stdout.strip():
                        self._via = "wsl"
                        # "$@" hands every argument to claude untouched.
                        return [wsl, "-e", "bash", "-lc", 'exec claude "$@"', "claude"]
                except (OSError, subprocess.SubprocessError) as e:
                    logger.info(f"WSL probe for Claude Code failed: {e}")
        return None

    def command(self) -> Optional[List[str]]:
        """The command that starts Claude Code, or ``None`` when it is not installed."""
        with self._resolve_lock:
            now = time.time()
            if self._command is None and now - self._command_checked_at >= NOT_FOUND_RETRY_SECONDS:
                self._command = self._resolve()
                self._command_checked_at = now
            return self._command

    def is_installed(self) -> bool:
        return self.command() is not None

    def _run_dir(self) -> str:
        # An empty directory of our own, so no project files or instructions are picked up.
        path = self._workdir or os.path.join(tempfile.gettempdir(), "echo-claude-code")
        os.makedirs(path, exist_ok=True)
        return path

    def _run(self, args: List[str], *, input_text: Optional[str] = None, timeout: float = 60.0) -> subprocess.CompletedProcess:
        cmd = self.command()
        if cmd is None:
            raise ClaudeCodeError("Claude Code is not installed on this computer.")
        try:
            return subprocess.run(
                cmd + args,
                input=input_text,
                stdin=None if input_text is not None else subprocess.DEVNULL,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, cwd=self._run_dir(), creationflags=_NO_WINDOW,
            )
        except subprocess.TimeoutExpired as e:
            raise ClaudeCodeError("Claude Code took too long to answer.") from e
        except OSError as e:
            with self._resolve_lock:
                self._command = None  # look for it again next time
                self._command_checked_at = 0.0
            raise ClaudeCodeError(f"Claude Code could not be started: {e}") from e

    # ------------------------------------------------------------------
    # Sign-in status
    # ------------------------------------------------------------------
    def status(self, force: bool = False) -> Dict[str, Any]:
        """``{installed, signed_in, plan, account, via, install_url}``; cached for a few seconds."""
        with self._status_lock:
            if not force and self._status is not None:
                ttl = STATUS_TTL_SIGNED_IN if self._status.get("signed_in") else STATUS_TTL_SIGNED_OUT
                if time.time() - self._status_at < ttl:
                    return dict(self._status)
            result: Dict[str, Any] = {
                "installed": False, "signed_in": False, "plan": None, "account": None,
                "via": None, "install_url": INSTALL_URL,
            }
            if self.command() is not None:
                result["installed"] = True
                result["via"] = self._via
                try:
                    proc = self._run(["auth", "status"], timeout=45)
                    data = json.loads(proc.stdout or "{}")
                    if isinstance(data, dict) and data.get("loggedIn"):
                        result["signed_in"] = True
                        result["plan"] = data.get("subscriptionType") or data.get("planTier") or None
                        result["account"] = data.get("email") or None
                except (ClaudeCodeError, ValueError) as e:
                    logger.info(f"Could not read Claude Code sign-in status: {e}")
            self._status = result
            self._status_at = time.time()
            return dict(result)

    def is_ready(self) -> bool:
        return bool(self.status().get("signed_in"))

    def _forget_status(self) -> None:
        with self._status_lock:
            self._status = None

    # ------------------------------------------------------------------
    # Completions
    # ------------------------------------------------------------------
    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        model: Optional[str] = None,
        json_mode: bool = False,
        timeout: float = COMPLETION_TIMEOUT,
    ) -> str:
        """Sends one task to Claude Code and returns its text answer."""
        args = [
            "-p", "--output-format", "json", "--tools", "", "--strict-mcp-config",
            "--disable-slash-commands", "--no-session-persistence", "--system-prompt", SYSTEM_PROMPT,
        ]
        chosen = (model or "").strip()
        if chosen and chosen != "default":
            if not _MODEL_RE.match(chosen):
                raise ClaudeCodeError(f"Unsupported model name: {chosen!r}")
            args += ["--model", chosen]

        parts = [system_prompt.strip(), user_prompt.strip()]
        if json_mode:
            parts.append("Reply with JSON only: no code fences and no text before or after it.")
        prompt = "\n\n".join(p for p in parts if p) + "\n"

        with self._slots:
            proc = self._run(args, input_text=prompt, timeout=timeout)

        data: Any = None
        try:
            data = json.loads(proc.stdout) if proc.stdout.strip() else None
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get("type") == "result" and not data.get("is_error") and proc.returncode == 0:
            return str(data.get("result") or "").strip()

        detail = ""
        if isinstance(data, dict):
            detail = str(data.get("result") or data.get("error") or "")
        detail = (detail or proc.stderr or proc.stdout or "").strip()
        lowered = detail.lower()
        if "not logged in" in lowered or "/login" in lowered or "authentication" in lowered:
            self._forget_status()
            raise ClaudeCodeError("Claude is not signed in. Open AI settings and sign in.")
        if "limit" in lowered and ("usage" in lowered or "rate" in lowered or "reached" in lowered):
            raise ClaudeCodeError(f"Your Claude plan's usage limit was reached. {detail[:200]}")
        raise ClaudeCodeError(f"Claude Code returned an error: {detail[:300] or f'exit code {proc.returncode}'}")

    # ------------------------------------------------------------------
    # Sign-in / sign-out (always through the program's own commands)
    # ------------------------------------------------------------------
    def login_state(self) -> Dict[str, Any]:
        with self._flow_lock:
            flow = self._flow
        if flow is None:
            return {"phase": "idle", "flow_id": None, "authorization_url": None, "expires_at": None, "message": ""}
        if flow.phase in ("starting", "waiting") and time.time() > flow.expires_at:
            self._end(flow, "expired", "The sign-in link expired. Start sign-in again.")
        return {
            "phase": flow.phase,
            "flow_id": flow.id,
            "authorization_url": flow.link if flow.phase == "waiting" else None,
            "expires_at": flow.expires_at if flow.phase == "waiting" else None,
            "message": flow.message,
        }

    def start_login(self) -> Dict[str, Any]:
        """Starts ``claude auth login`` and returns its sign-in link."""
        cmd = self.command()
        if cmd is None:
            raise ClaudeCodeError("Claude Code is not installed on this computer.")
        if self.status(force=True).get("signed_in"):
            return {"phase": "succeeded", "flow_id": None, "authorization_url": None, "expires_at": None,
                    "message": "Already signed in."}
        with self._flow_lock:
            current = self._flow
            if current is not None and current.phase in ("starting", "waiting") and time.time() < current.expires_at:
                flow = current
            else:
                try:
                    process = subprocess.Popen(
                        cmd + ["auth", "login", "--claudeai"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace", bufsize=1,
                        cwd=self._run_dir(), creationflags=_NO_WINDOW,
                    )
                except OSError as e:
                    raise ClaudeCodeError(f"Claude Code could not be started: {e}") from e
                flow = _LoginFlow(process)
                self._flow = flow
                threading.Thread(target=self._watch_login, args=(flow,), daemon=True, name="ClaudeLogin").start()

        if not flow.link_ready.wait(LOGIN_LINK_TIMEOUT) and flow.phase == "starting":
            self._end(flow, "failed", "Claude Code did not show a sign-in link. Check that it is up to date, then try again.")
        return self.login_state()

    def _watch_login(self, flow: _LoginFlow) -> None:
        stream = flow.process.stdout
        try:
            while True:
                chunk = stream.read(1) if stream else ""
                if not chunk:
                    break
                if len(flow.output) < MAX_LOGIN_OUTPUT:
                    flow.output += chunk
                if chunk in ("\n", "\r", " ") and flow.link is None:
                    link = find_sign_in_link(flow.output)
                    if link:
                        flow.link = link
                        if flow.phase == "starting":
                            flow.phase = "waiting"
                        flow.link_ready.set()
        except (OSError, ValueError):
            pass
        flow.process.wait()
        if flow.phase in ("starting", "waiting"):
            if self.status(force=True).get("signed_in"):
                flow.phase, flow.message = "succeeded", "Signed in."
            else:
                tail = _ANSI_RE.sub("", flow.output).strip().splitlines()[-1:] or [""]
                flow.phase = "failed"
                flow.message = "Sign-in did not complete. " + (tail[0][:200] if not find_sign_in_link(tail[0]) else "")
        flow.link_ready.set()
        flow.done.set()

    def submit_login_code(self, code: str) -> Dict[str, Any]:
        """Passes the code shown on Anthropic's page to the waiting ``claude auth login``."""
        value = (code or "").strip()
        if not _CODE_RE.match(value):
            raise ClaudeCodeError("That does not look like a sign-in code. Copy it again from the Claude page.")
        with self._flow_lock:
            flow = self._flow
        if flow is None or flow.phase != "waiting":
            raise ClaudeCodeError("This sign-in is no longer available. Start sign-in again.")
        try:
            flow.process.stdin.write(value + "\n")
            flow.process.stdin.flush()
            flow.code_sent = True
        except (OSError, ValueError) as e:
            raise ClaudeCodeError("This sign-in is no longer available. Start sign-in again.") from e
        if not flow.done.wait(LOGIN_FINISH_TIMEOUT):
            self._end(flow, "failed", "Claude Code did not accept the code in time. Start sign-in again.")
        return self.login_state()

    def cancel_login(self) -> Dict[str, Any]:
        with self._flow_lock:
            flow = self._flow
        if flow is not None and flow.phase in ("starting", "waiting"):
            self._end(flow, "cancelled", "Sign-in cancelled.")
        return self.login_state()

    def _end(self, flow: _LoginFlow, phase: str, message: str) -> None:
        if flow.phase in ("starting", "waiting"):
            flow.phase, flow.message = phase, message
        try:
            if flow.process.poll() is None:
                flow.process.kill()
        except OSError:
            pass
        flow.link_ready.set()

    def logout(self) -> Dict[str, Any]:
        """Signs Claude Code out on this computer (``claude auth logout``)."""
        self.cancel_login()
        self._run(["auth", "logout"], timeout=60)
        self._forget_status()
        return self.status(force=True)
