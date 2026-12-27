"""Runs AI tasks on a person's own SuperGrok or SuperGrok Heavy plan, through xAI's Grok program.

The same rules as ``codex_engine``: Echo only ever starts the unmodified program, shows a sign-in link only when it
points at xAI, and never reads, copies or stores a credential. They stay in a folder of Echo's own (``GROK_HOME``).
Only the version Echo was tested with is used, never another Grok on the computer: xAI also has a 2.x program, which
signs in at cursor.com and counts a SuperGrok subscriber as free.

Grok is made for coding: it can run commands, read files and search the web. All of that is switched off; the page
pictures of the task are the only files it may open. It also keeps every conversation on the disk, so Echo removes
those after each task.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from app.services.claude_code import (COMPLETION_TIMEOUT, NOT_FOUND_RETRY_SECONDS, STATUS_TTL_SIGNED_IN, AccountRefused,
                                      ContentFilterBlocked, UsageLimitReached, _MODEL_RE, _NO_WINDOW, file_mark, has_paid_plan)
from app.services.codex_engine import CodexEngine, CodexError, logger

DEFAULT_MODEL = "grok-4.7"
MODEL_CHOICES = (DEFAULT_MODEL,)
# On a real chapter "low" named the same speaker for all 37 quotes as the default ("high"), in half the time and with
# 40% of the output.
EFFORT = "low"
SIGN_IN_FILE = "auth.json"  # only looked at from outside, never opened
STATUS_TIMEOUT = 45.0

# Everything Grok could do besides answering. Checked against the real program (1.0.116).
_SWITCHED_OFF = (
    "search_replace", "write", "run_terminal_cmd", "list_dir", "grep", "kill_task", "todo_write", "get_task_output", "task",
    "scheduler_create", "scheduler_delete", "scheduler_list", "monitor", "search_tool", "use_tool", "workflow",
    "enter_plan_mode", "exit_plan_mode", "ask_user_question", "send_feedback", "image_gen", "image_edit", "image_to_video",
    "reference_to_video", "web_search", "web_fetch", "Agent",
)
_READ = "read_file"
_ENVIRONMENT = {
    "GROK_DISABLE_AUTOUPDATER": "1", "GROK_MEMORY": "0", "GROK_TELEMETRY_ENABLED": "0", "GROK_TELEMETRY_TRACE_UPLOAD": "0",
    "GROK_IMAGE_GEN": "false", "GROK_IMAGE_EDIT": "false", "GROK_VIDEO_GEN": "false", "GROK_MANAGED_MCPS_ENABLED": "false",
    # The rules, hooks and connections the reader made for other coding programs are not for this.
    **{f"GROK_{app}_{what}_ENABLED": "0" for app in ("CLAUDE", "CURSOR") for what in ("AGENTS", "HOOKS", "MCPS", "RULES", "SKILLS")},
}
# A key or setting on the computer could send the task to another account.
_NOT_PASSED_ON = ("GROK_", "XAI_", "CURSOR_")

NOT_INSTALLED = "The Grok program is not on this computer."
NOT_SIGNED_IN = "Grok is not signed in. Open “Your AI” and sign in."
NEEDS_PAID = "Grok needs a paid plan, SuperGrok or SuperGrok Heavy, to work in Echo."

_LIMIT_RE = re.compile(r"usage limit|weekly limit|monthly limit|credit limit|spending cap|out of credits|rate limit|"
                       r"too many requests", re.IGNORECASE)
_PLAN_RE = re.compile(r"plan_required|PRO_USER_ONLY|FREE_TIER_UPGRADE_REQUIRED|not available for free", re.IGNORECASE)
_SIGNED_OUT_RE = re.compile(r"not signed in|not logged in|not authenticated|authentication required|token (?:is invalid or )?expired|unauthorized", re.IGNORECASE)


class GrokLimitReached(CodexError, UsageLimitReached):
    pass


class GrokRefused(CodexError, AccountRefused):
    pass


def grok_link(value: Optional[str]) -> Optional[str]:
    """``value`` only if it is an https link to xAI's sign-in pages."""
    try:
        url = urlparse(value or "")
    except ValueError:
        return None
    host = (url.hostname or "").lower()
    if url.scheme != "https" or host not in ("accounts.x.ai", "auth.x.ai") or url.username or url.password:
        return None
    return value


class GrokEngine(CodexEngine):
    NAME = "Grok"
    FOLDER = "grok"
    NOT_INSTALLED = NOT_INSTALLED
    link_of = staticmethod(grok_link)

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._plan: Optional[str] = None
        self._full_until: Optional[float] = None  # the plan is used up until then
        self._asking = threading.Lock()  # one look at the account at a time
        self._running = 0

    # -- finding and starting the program ---------------------------------------------------------------
    def _resolve(self) -> Optional[List[str]]:
        if self._fixed_command:
            return self._fixed_command
        if os.environ.get("ECHO_DISABLE_GROK") == "1":
            return None
        found = (os.environ.get("ECHO_GROK_CLI") or "").strip().strip('"') or self._own_copy()
        return [found] if found else None

    def _start(self) -> tuple:
        cmd = self.command()
        if cmd is None:
            raise CodexError(NOT_INSTALLED)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(_NOT_PASSED_ON)}
        return list(cmd), {**env, **_ENVIRONMENT, "GROK_HOME": self.config_dir()}

    @staticmethod
    def _login_args(device: bool) -> List[str]:
        return ["login", "--device-auth"]

    def start_login(self, device: bool = False) -> Dict[str, Any]:
        """xAI's page shows a short code, already filled in: the person checks it and approves."""
        return super().start_login(device=True)

    # -- sign-in and plan -------------------------------------------------------------------------------
    def _sign_in_mark(self) -> Any:
        return file_mark(self.config_dir(), SIGN_IN_FILE)

    def status(self, force: bool = False) -> Dict[str, Any]:
        """``{installed, signed_in, plan}``. The program needs seconds to answer, so an older answer is given at once
        while a new one is fetched."""
        if not self.is_installed():
            return {"installed": False, "signed_in": False, "plan": None}
        mark = self._sign_in_mark()
        if mark is None:  # no sign-in on this computer: nothing to ask
            with self._lock:
                self._signed_in, self._plan, self._full_until, self._mark = False, None, None, None
            return self._answer()
        with self._lock:
            known = bool(self._signed_in) and not force
            old = self._mark != mark or time.time() - self._status_at >= STATUS_TTL_SIGNED_IN
            recent_no = self._signed_in is False and self._mark == mark and time.time() - self._status_at < NOT_FOUND_RETRY_SECONDS
        if known and old and self._asking.acquire(blocking=False):
            threading.Thread(target=self._ask_and_release, daemon=True, name="GrokStatus").start()
        elif not known and (force or not recent_no):
            with self._asking:
                self._ask_account()
        return self._answer()

    def _answer(self) -> Dict[str, Any]:
        with self._lock:
            return {"installed": True, "signed_in": bool(self._signed_in), "plan": self._plan if self._signed_in else None}

    def is_ready(self) -> bool:
        status = self.status()
        return status["signed_in"] and has_paid_plan(status["plan"])

    def _ask_and_release(self) -> None:
        try:
            self._ask_account()
        finally:
            self._asking.release()

    def _ask_account(self) -> None:
        """The plan and how much of it is used, from the program itself (this uses nothing of the plan)."""
        mark = self._sign_in_mark()
        said, out = "", {}
        try:
            said, out = self._billing()
        except (CodexError, OSError, ValueError) as e:
            logger.info(f"Could not read the Grok sign-in status: {e}")
        with self._lock:
            if out:
                config = out.get("config") or {}
                self._signed_in, self._plan = True, str(out.get("subscription_tier") or "") or None
                used = config.get("creditUsagePercent")  # not there: nothing used
                full = isinstance(used, (int, float)) and used >= 100
                self._full_until = _seconds((config.get("currentPeriod") or {}).get("end")) if full else None
            elif self._signed_in is None or _SIGNED_OUT_RE.search(said):
                self._signed_in, self._plan, self._full_until = False, None, None
            # Otherwise (no internet): what was known stays.
            self._status_at, self._mark = time.time(), mark

    def _billing(self) -> Tuple[str, Dict[str, Any]]:
        """(what went wrong, the answer) of the question Grok's own usage screen asks. No conversation is opened."""
        cmd, env = self._start()
        process = subprocess.Popen([*cmd, "agent", "--no-leader", "stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                   cwd=self._run_dir(), env=env, creationflags=_NO_WINDOW)
        stop = threading.Timer(STATUS_TIMEOUT, process.kill)
        stop.start()
        try:
            hello = {"protocolVersion": 1, "clientCapabilities": {}}
            reply: Dict[str, Any] = {}
            for number, (method, params) in enumerate((("initialize", hello), ("_x.ai/billing", {})), 1):
                process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params}) + "\n")
                process.stdin.flush()
                reply = next((m for m in map(_json_in, process.stdout) if m.get("id") == number and "method" not in m), {})
            return json.dumps(reply.get("error") or ""), reply.get("result") or {}
        finally:
            stop.cancel()
            process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()

    # -- answers ----------------------------------------------------------------------------------------
    def complete(self, system_prompt: str, user_prompt: str, model: Optional[str] = None, json_mode: bool = False,
                 timeout: float = COMPLETION_TIMEOUT, images: Optional[List[bytes]] = None) -> str:
        """Sends one task (optionally with JPEG page images) to Grok and returns its text answer."""
        self._local.usage = None
        chosen = (model or "").strip() or DEFAULT_MODEL
        if not _MODEL_RE.match(chosen):
            raise CodexError(f"Unsupported model name: {chosen!r}")
        self.status()
        if self._full_until and self._full_until > time.time():
            # Some accounts go on past the limit and pay for it: that is never Echo's to start.
            raise self._limit()
        parts = [system_prompt.strip(), user_prompt.strip()]
        if json_mode:
            parts.append("Reply with JSON only: no code fences and no text before or after it.")
        with tempfile.TemporaryDirectory(prefix="task-", dir=self._run_dir(), ignore_cleanup_errors=True) as folder:
            names = [f"{n}.jpg" for n in range(1, len(images or []) + 1)]
            for name, image in zip(names, images or [], strict=True):
                with open(os.path.join(folder, name), "wb") as f:
                    f.write(image)
            if names:
                parts.insert(0, f"First open the page pictures of this task, in this order: {', '.join(names)}. "
                                "Write nothing about opening them: your reply holds only the answer.")
            task = os.path.join(folder, "task.txt")
            with open(task, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n\n".join(p for p in parts if p) + "\n")
            off = _SWITCHED_OFF if names else (*_SWITCHED_OFF, _READ)
            args = ["--prompt-file", task, "--verbatim", "--output-format", "json", "-m", chosen, "--effort", EFFORT,
                    "--max-turns", str(len(names) + 2 if names else 1), "--permission-mode", "dontAsk",
                    "--disable-web-search", "--no-subagents", "--no-memory", "--no-plan", "--disallowed-tools", ",".join(off)]
            for name in names:
                args += ["--allow", f"Read({name})"]
            with self._slots:
                with self._lock:
                    self._running += 1
                try:
                    proc = self._run(args, timeout=timeout, cwd=folder)
                finally:
                    with self._lock:
                        self._running -= 1
                    self._forget_conversations()
        return self._read_result(proc)

    def _forget_conversations(self) -> None:
        """Removes what Grok wrote down of the book, once no task is running. What cannot be removed yet goes next time."""
        with self._lock:
            if self._running:
                return
            shutil.rmtree(os.path.join(self.config_dir(), "sessions"), ignore_errors=True)

    def _read_result(self, proc: Any) -> str:
        result = _json_in(proc.stdout)
        usage = result.get("usage")
        if isinstance(usage, dict):
            self._count(usage)
        stop = result.get("stopReason")
        if stop == "refusal":
            raise ContentFilterBlocked("Grok refused to answer.")
        if stop == "max_tokens":
            raise CodexError("Grok's answer was cut off.")
        if proc.returncode == 0 and isinstance(result.get("text"), str) and not result.get("is_error"):
            return result["text"].strip()
        detail = result.get("message") or result.get("error") or (proc.stderr or "").strip() or f"exit code {proc.returncode}"
        raise self._failure(str(detail))

    def _count(self, usage: Dict[str, Any]) -> None:
        cached = int(usage.get("cache_read_input_tokens") or 0)  # Grok counts these apart from its input
        super()._count({"input_tokens": int(usage.get("input_tokens") or 0) + cached, "cached_input_tokens": cached,
                        "output_tokens": usage.get("output_tokens")})

    def _limit(self, detail: str = "") -> GrokLimitReached:
        return GrokLimitReached(f"Your Grok plan's usage limit was reached. {detail[:200]}".strip(), self._full_until)

    def _failure(self, detail: str) -> Exception:
        low = detail.lower()
        if any(s in low for s in ("content filter", "content policy", "can't help with that")):
            return ContentFilterBlocked("Grok refused to answer.")
        if _PLAN_RE.search(detail):
            self._forget_status()
            return GrokRefused(NEEDS_PAID)
        if _LIMIT_RE.search(detail):
            self.status(force=True)  # when it can be used again
            return self._limit(detail)
        if _SIGNED_OUT_RE.search(detail):
            self._forget_status()
            return GrokRefused(NOT_SIGNED_IN)
        if any(s in low for s in ("error sending request", "connection", "could not reach", "dns", "timed out", "network")):
            return CodexError("Grok could not be reached. Check your internet connection.")
        if "unexpected argument" in low:
            return CodexError("The Grok program on this computer needs an update.")
        return CodexError(f"Grok returned an error: {detail[:300]}")


def _json_in(text: Optional[str]) -> Dict[str, Any]:
    """The JSON object in the program's output, with or without other lines around it."""
    text = text or ""
    start = text.find("{")
    try:
        found = json.JSONDecoder().raw_decode(text[start:])[0] if start >= 0 else {}
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _seconds(moment: Any) -> Optional[float]:
    try:
        return datetime.fromisoformat(str(moment).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
