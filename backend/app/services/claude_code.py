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

Two accounts can be used, and the person chooses which:

- ``system``: the sign-in Claude Code already has on this computer (the one the
  terminal uses). The app can use it but never signs it out.
- ``app``: a separate sign-in made from inside the app. Claude Code keeps it in a
  folder of its own (``CLAUDE_CONFIG_DIR``), so signing in or out here leaves the
  terminal's sign-in alone.
"""
import base64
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
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple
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
SIGN_IN_FILE = ".credentials.json"  # only looked at from outside (is it there, did it change), never opened
NOT_FOUND_RETRY_SECONDS = 30.0
LOGIN_LINK_TIMEOUT = 40.0
LOGIN_LIFETIME = 15 * 60.0
LOGIN_FINISH_TIMEOUT = 90.0
COMPLETION_TIMEOUT = 600.0
MAX_PARALLEL_CALLS = 2
MAX_LOGIN_OUTPUT = 32_768

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

ACCOUNT_SYSTEM = "system"
ACCOUNT_APP = "app"
ACCOUNTS = (ACCOUNT_SYSTEM, ACCOUNT_APP)

PER_USER_APP_ONLY = "Sign in to your own Claude account."
PER_USER_NO_WSL = "Separate Claude accounts per user are not supported when Claude Code runs through WSL from Windows."

# Folder name (under the home directory) of the app's own Claude Code sign-in.
APP_ACCOUNT_DIRNAME = ".echo-audiobook/claude"
# Inside WSL the folder is created by the shell, where $HOME is the Linux home.
_WSL_SYSTEM_SCRIPT = 'exec claude "$@"'
_WSL_APP_SCRIPT = (
    'export CLAUDE_CONFIG_DIR="$HOME/' + APP_ACCOUNT_DIRNAME + '"; '
    'mkdir -p "$CLAUDE_CONFIG_DIR"; exec claude "$@"'
)


def check_account(account: Optional[str]) -> str:
    if account not in ACCOUNTS:
        raise ClaudeCodeError("Choose which Claude account to use first.")
    return account


class UsageLimitReached(RuntimeError):
    """The person's plan has no use left for now. ``resets_at``: when it has again (Unix seconds), if known."""
    resets_at: Optional[float] = None

    def __init__(self, message: str, resets_at: Optional[float] = None):
        super().__init__(message)
        self.resets_at = resets_at


def file_mark(folder: str, name: str) -> Optional[Tuple[int, int]]:
    """Tells whether a program's sign-in file came, went or changed, without opening it. Costs nothing, so a sign-in
    that ends outside Echo is seen at the next look and not when the remembered status runs out."""
    try:
        found = os.stat(os.path.join(folder, name))
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


class AccountRefused(RuntimeError):
    """The AI does not accept the person's account: signed out, the paid plan ended, access taken away."""


class ClaudeCodeError(RuntimeError):
    """A problem a person can act on: not installed, not signed in, limit reached."""


class ClaudeLimitReached(ClaudeCodeError, UsageLimitReached):
    pass


class ClaudeRefused(ClaudeCodeError, AccountRefused):
    pass


_HIT_LIMIT_RE = re.compile(r"\bhit your\b.*\blimit\b|\blimit reached\b|\busage limit\b.*\breached\b", re.IGNORECASE)
_RESETS_RE = re.compile(r"\bresets\s+(?:at\s+)?(?:(mon|tue|wed|thu|fri|sat|sun)[a-z]*\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b(\s*\()?",
                        re.IGNORECASE)
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


# Claude Code's words when it does not accept the account (its error page, 2026-12-26).
_REFUSED_RE = re.compile(r"not logged in|/login\b|log ?in again|login expired|oauth|authenticat|invalid authentication|"
                         r"not have access to claude|can't use your claude subscription|subscription access", re.IGNORECASE)


def has_paid_plan(plan: Optional[str]) -> bool:
    """Anthropic's free plan does not include the program Echo works through, so an account without a named paid plan
    is not let in. Any name but "free" counts: a new paid plan must not lock its reader out."""
    return (plan or "").strip().lower() not in ("", "free")


def limit_reached(text: str) -> bool:
    """Is this message about the plan's limit ("You've hit your session limit · resets 3:45pm")? A busy server
    ("not your usage limit") is not."""
    return "not your usage limit" not in text.lower() and bool(_HIT_LIMIT_RE.search(text))


def reset_time(text: str, now: Optional[float] = None) -> Optional[float]:
    """When a limit message says the plan can be used again (Unix seconds); None when it does not say, or says it in
    a way this does not know (a named time zone, a date)."""
    stamp = re.search(r"\|(\d{10})\b", text)
    if stamp:
        return float(stamp.group(1))
    found = _RESETS_RE.search(text)
    if not found or found.group(5):
        return None
    day, hour, minute, half = found.group(1), int(found.group(2)), int(found.group(3) or 0), found.group(4).lower()
    if not 1 <= hour <= 12 or minute > 59:
        return None
    today = datetime.fromtimestamp(time.time() if now is None else now)
    at = today.replace(hour=hour % 12 + (12 if half == "pm" else 0), minute=minute, second=0, microsecond=0)
    if day:
        at += timedelta(days=(_DAYS.index(day.lower()) - today.weekday()) % 7)
    if at <= today:
        at += timedelta(days=7 if day else 1)
    return at.timestamp()


class ContentFilterBlocked(ClaudeCodeError):
    """Claude's content filter refused to answer (it blocks replies that copy out book text)."""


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
    def __init__(self, process: subprocess.Popen, account: str):
        self.account = account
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
    def __init__(
        self,
        command: Optional[List[str]] = None,
        workdir: Optional[str] = None,
        app_config_dir: Optional[str] = None,
        account: Optional[str] = None,
        *,
        per_user: bool = False,
        own_copy: Optional[Callable[[], Optional[str]]] = None,
    ):
        self._fixed_command = list(command) if command else None
        # One person's own engine (Echo accounts): only the "app" account in its own folder,
        # never the computer's sign-in, never a server-wide API key.
        self._per_user = per_user
        self._own_copy = own_copy or (lambda: None)  # the program Echo downloaded itself (services/ai_programs.py)
        self._command: Optional[List[str]] = None
        self._command_checked_at = 0.0
        self._via: Optional[str] = None
        self._resolve_lock = threading.Lock()
        # The account the person chose ("system", "app" or None = not chosen yet).
        self.account: Optional[str] = account if account in ACCOUNTS else None
        self._app_config_dir = app_config_dir
        # Called with each finished call's usage (the user's usage ledger; services/usage_ledger.py).
        self.on_usage: Optional[Callable[[Dict[str, Any]], None]] = None
        self._statuses: Dict[str, Dict[str, Any]] = {}
        self._status_times: Dict[str, float] = {}
        self._unsure: set = set()  # accounts called "not signed in" only because the program gave no answer
        self._marks: Dict[str, Optional[Tuple[int, int]]] = {}  # the sign-in file as it was when the status was read
        self._status_lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(MAX_PARALLEL_CALLS)
        self._flow: Optional[_LoginFlow] = None
        self._flow_lock = threading.Lock()
        self._workdir = workdir
        # Usage of the most recent completion (tokens, cost, time), for measuring each stage.
        # Kept per thread: parallel calls each run in their own worker thread.
        self._local = threading.local()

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
        found = self._own_copy()
        if found:
            self._via = "echo"
            return [found]
        if os.name == "nt" and not self._per_user:  # the one inside WSL shares one sign-in: not for readers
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
                        return [wsl]
                except (OSError, subprocess.SubprocessError) as e:
                    logger.info(f"WSL probe for Claude Code failed: {e}")
        return None

    def command(self) -> Optional[List[str]]:
        """The command that starts Claude Code, or ``None`` when it is not installed."""
        with self._resolve_lock:
            now = time.time()
            if self._command is None and (now - self._command_checked_at >= NOT_FOUND_RETRY_SECONDS or self._own_copy()):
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

    def app_config_dir(self) -> str:
        """Folder holding the app's own Claude Code sign-in (not used inside WSL)."""
        path = (
            self._app_config_dir
            or (os.environ.get("ECHO_CLAUDE_CONFIG_DIR") or "").strip()
            or os.path.join(os.path.expanduser("~"), *APP_ACCOUNT_DIRNAME.split("/"))
        )
        os.makedirs(path, exist_ok=True)
        return path

    def _invocation(self, account: str):
        """(command, environment) that starts Claude Code for ``account``."""
        cmd = self.command()
        if cmd is None:
            raise ClaudeCodeError("Claude Code is not installed on this computer.")
        if self._per_user:
            if account != ACCOUNT_APP:
                raise ClaudeCodeError(PER_USER_APP_ONLY)
            if self._via == "wsl":
                # The WSL script uses one fixed folder: every user would share one sign-in.
                raise ClaudeCodeError(PER_USER_NO_WSL)
        env = dict(os.environ)
        # The terminal's own override must not decide which account the app uses.
        env.pop("CLAUDE_CONFIG_DIR", None)
        if self._per_user:
            for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
                env.pop(var, None)
        if self._via == "wsl":
            script = _WSL_APP_SCRIPT if account == ACCOUNT_APP else _WSL_SYSTEM_SCRIPT
            # "$@" hands every argument to claude untouched.
            return cmd + ["-e", "bash", "-lc", script, "claude"], env
        if self._via == "echo":
            env["DISABLE_UPDATES"] = "1"  # stays the version Echo was tested with
        if account == ACCOUNT_APP:
            env["CLAUDE_CONFIG_DIR"] = self.app_config_dir()
        return list(cmd), env

    def _run(
        self,
        args: List[str],
        *,
        account: str,
        input_text: Optional[str] = None,
        timeout: float = 60.0,
    ) -> subprocess.CompletedProcess:
        cmd, env = self._invocation(account)
        try:
            return subprocess.run(
                cmd + args,
                input=input_text,
                stdin=None if input_text is not None else subprocess.DEVNULL,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, cwd=self._run_dir(), env=env, creationflags=_NO_WINDOW,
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
    def _mark(self, account: str) -> Optional[Tuple[int, int]]:
        return file_mark(self.app_config_dir(), SIGN_IN_FILE) if account == ACCOUNT_APP else None

    def account_status(self, account: str, force: bool = False) -> Dict[str, Any]:
        """``{signed_in, plan, email}`` for one account; cached for a short while."""
        check_account(account)
        with self._status_lock:
            cached = self._statuses.get(account)
            if not force and cached is not None:
                ttl = STATUS_TTL_SIGNED_IN if cached.get("signed_in") else STATUS_TTL_SIGNED_OUT
                if time.time() - self._status_times.get(account, 0.0) < ttl and self._marks.get(account) == self._mark(account):
                    return dict(cached)
        mark = self._mark(account)  # before asking: a change during the check is seen at the next look
        result: Dict[str, Any] = {"signed_in": False, "plan": None, "email": None}
        unsure = False
        if self.command() is not None:
            try:
                proc = self._run(["auth", "status"], account=account, timeout=45)
                data = json.loads(proc.stdout or "{}")
                if isinstance(data, dict) and data.get("loggedIn"):
                    result["signed_in"] = True
                    result["plan"] = data.get("subscriptionType") or data.get("planTier") or None
                    result["email"] = data.get("email") or None
            except (ClaudeCodeError, ValueError) as e:
                unsure = True
                logger.info(f"Could not read Claude Code sign-in status ({account}): {e}")
        with self._status_lock:
            self._statuses[account] = result
            (self._unsure.add if unsure else self._unsure.discard)(account)
            self._status_times[account] = time.time()
            self._marks[account] = mark
        return dict(result)

    def status(self, force: bool = False) -> Dict[str, Any]:
        """Status of the chosen account: ``{installed, selected, signed_in, plan, account, via, install_url}``."""
        installed = self.command() is not None
        result: Dict[str, Any] = {
            "installed": installed, "selected": self.account, "signed_in": False, "plan": None,
            "account": None, "via": self._via if installed else None, "install_url": INSTALL_URL,
        }
        if installed and self.account:
            chosen = self.account_status(self.account, force=force)
            result.update(signed_in=chosen["signed_in"], plan=chosen["plan"], account=chosen["email"])
        return result

    def overview(self, force: bool = False) -> Dict[str, Any]:
        """``status()`` plus both accounts, for the screen where the person chooses one."""
        result = self.status(force=force)
        empty = {"signed_in": False, "plan": None, "email": None}
        if not result["installed"]:
            result[ACCOUNT_SYSTEM], result[ACCOUNT_APP] = dict(empty), dict(empty)
            return result
        found: Dict[str, Dict[str, Any]] = {}

        def _load(account: str) -> None:
            found[account] = self.account_status(account, force=force)

        threads = [threading.Thread(target=_load, args=(acc,), daemon=True) for acc in ACCOUNTS]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        for acc in ACCOUNTS:
            result[acc] = found.get(acc, dict(empty))
        return result

    def select_account(self, account: Optional[str]) -> None:
        """Chooses the account AI tasks run on (``None`` = none chosen)."""
        self.account = check_account(account) if account is not None else None

    @property
    def unsure(self) -> bool:
        return self.account in self._unsure

    def is_ready(self) -> bool:
        status = self.status()
        return bool(status.get("signed_in")) and has_paid_plan(status.get("plan"))

    def _forget_status(self, account: Optional[str] = None) -> None:
        with self._status_lock:
            if account is None:
                self._statuses.clear()
            else:
                self._statuses.pop(account, None)

    # ------------------------------------------------------------------
    # Completions
    # ------------------------------------------------------------------
    @property
    def last_usage(self) -> Optional[Dict[str, Any]]:
        """Usage of this thread's most recent completion (None if it had no result)."""
        return getattr(self._local, "usage", None)

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        model: Optional[str] = None,
        json_mode: bool = False,
        timeout: float = COMPLETION_TIMEOUT,
        images: Optional[List[bytes]] = None,
    ) -> str:
        """Sends one task (optionally with JPEG page images) to Claude Code and returns its text answer."""
        self._local.usage = None
        account = check_account(self.account)
        output_format = "stream-json" if images else "json"
        args = [
            "-p", "--output-format", output_format, "--tools", "", "--strict-mcp-config",
            "--disable-slash-commands", "--no-session-persistence", "--system-prompt", SYSTEM_PROMPT,
        ]
        if images:
            # Images only travel as stream-json input, which needs stream-json output (and --verbose).
            args += ["--input-format", "stream-json", "--verbose"]
        chosen = (model or "").strip()
        if chosen and chosen != "default":
            if not _MODEL_RE.match(chosen):
                raise ClaudeCodeError(f"Unsupported model name: {chosen!r}")
            args += ["--model", chosen]

        parts = [system_prompt.strip(), user_prompt.strip()]
        if json_mode:
            parts.append("Reply with JSON only: no code fences and no text before or after it.")
        prompt = "\n\n".join(p for p in parts if p) + "\n"
        if images:
            content: List[Dict[str, Any]] = [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(img).decode("ascii")}}
                for img in images
            ]
            content.append({"type": "text", "text": prompt})
            prompt = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"

        with self._slots:
            proc = self._run(args, account=account, input_text=prompt, timeout=timeout)
        return self._read_result(proc, account)

    @staticmethod
    def _result_event(stdout: str) -> Optional[Dict[str, Any]]:
        """The ``result`` event: the whole output (json) or its last such line (stream-json)."""
        text = (stdout or "").strip()
        candidates = [text] + text.splitlines()[::-1]
        for candidate in candidates:
            try:
                data = json.loads(candidate)
            except ValueError:
                continue
            if isinstance(data, dict) and data.get("type") == "result":
                return data
        return None

    def _read_result(self, proc: subprocess.CompletedProcess, account: str) -> str:
        data = self._result_event(proc.stdout)
        if data is not None:
            usage = dict(data["usage"]) if isinstance(data.get("usage"), dict) else {}
            for key in ("total_cost_usd", "duration_ms"):
                if data.get(key) is not None:
                    usage[key] = data[key]
            self._local.usage = usage
            if self.on_usage is not None:
                try:
                    self.on_usage(usage)
                except Exception as e:  # counting must never break the call
                    logger.warning(f"Could not record Claude usage: {e}")
        if data is not None and not data.get("is_error") and proc.returncode == 0:
            return str(data.get("result") or "").strip()

        detail = ""
        if data is not None:
            detail = str(data.get("result") or data.get("error") or "")
        if not detail:
            last_line = next((ln for ln in reversed((proc.stdout or "").splitlines()) if ln.strip()), "")
            detail = (proc.stderr or "").strip() or last_line
        detail = detail.strip()
        lowered = detail.lower()
        if "content filtering policy" in lowered or "output blocked" in lowered:
            raise ContentFilterBlocked("Claude's content filter blocked the answer.")
        if limit_reached(detail):
            raise ClaudeLimitReached(f"Your Claude plan's usage limit was reached. {detail[:200]}", reset_time(detail))
        if _REFUSED_RE.search(detail):
            self._forget_status(account)
            if "not logged in" in lowered or "/login" in lowered:
                raise ClaudeRefused("Claude is not signed in. Open your profile and sign in.")
            raise ClaudeRefused(f"Claude did not accept your account. Open your profile to check it. {detail[:200]}")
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
        """Starts ``claude auth login`` for the app's own account and returns its sign-in link.

        Sign-ins made from the app always go to the app's own folder, so they can
        never replace the account the terminal uses.
        """
        cmd, env = self._invocation(ACCOUNT_APP)
        if self.account_status(ACCOUNT_APP, force=True).get("signed_in"):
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
                        cwd=self._run_dir(), env=env, creationflags=_NO_WINDOW,
                    )
                except OSError as e:
                    raise ClaudeCodeError(f"Claude Code could not be started: {e}") from e
                flow = _LoginFlow(process, ACCOUNT_APP)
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
            if self.account_status(flow.account, force=True).get("signed_in"):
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
        """Signs the app's own account out (``claude auth logout`` in the app's folder).

        The computer's own sign-in is never signed out from here.
        """
        self.cancel_login()
        self._run(["auth", "logout"], account=ACCOUNT_APP, timeout=60)
        self._forget_status(ACCOUNT_APP)
        if self.account == ACCOUNT_APP:
            self.account = None
        return self.status(force=True)
