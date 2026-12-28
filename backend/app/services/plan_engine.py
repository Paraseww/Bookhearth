"""What Grok's and Gemini's programs share: they take seconds to say how the account is doing, and they keep every
conversation on the disk."""
import json
import os
import shutil
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Iterator, Optional, Tuple

from app.services.claude_code import NOT_FOUND_RETRY_SECONDS, STATUS_TTL_SIGNED_IN, file_mark
from app.services.codex_engine import CodexEngine


class PlanEngine(CodexEngine):
    SIGN_IN_FILE = ""  # inside the sign-in folder; only looked at from outside, never opened
    LEFT_BEHIND: Tuple[str, ...] = ()  # what the program writes down of a conversation

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._full_until: Optional[float] = None  # the plan is used up until then
        self._asking = threading.Lock()  # one look at the account at a time
        self._running = 0

    def _sign_in_mark(self) -> Any:
        return file_mark(self.config_dir(), self.SIGN_IN_FILE)

    def status(self, force: bool = False) -> Dict[str, Any]:
        """The program needs seconds to answer, so an older answer is given at once while a new one is fetched."""
        if not self.is_installed():
            return {**self._answer(), "installed": False, "signed_in": False}
        mark = self._sign_in_mark()
        if mark is None:  # no sign-in on this computer: nothing to ask
            with self._lock:
                self._signed_out()
                self._mark = None
            return self._answer()
        with self._lock:
            known = bool(self._signed_in) and not force
            old = self._mark != mark or time.time() - self._status_at >= STATUS_TTL_SIGNED_IN
            recent_no = self._signed_in is False and self._mark == mark and time.time() - self._status_at < NOT_FOUND_RETRY_SECONDS
        if known and old and self._asking.acquire(blocking=False):
            threading.Thread(target=self._ask_and_release, daemon=True, name=f"{self.NAME}Status").start()
        elif not known and (force or not recent_no):
            came = time.time()
            with self._asking:
                with self._lock:  # somebody asked while this one waited: that answer is fresh enough
                    answered = self._signed_in is not None and self._status_at >= came and self._mark == mark
                if force or not answered:
                    self._ask_account()
        return self._answer()

    def _answer(self) -> Dict[str, Any]:
        with self._lock:
            return {"installed": True, "signed_in": bool(self._signed_in)}

    def _signed_out(self) -> None:
        """(The lock is held.)"""
        self._signed_in, self._full_until, self.unsure = False, None, False

    @property
    def full_until(self) -> Optional[float]:
        """The program itself says the plan is used up until then."""
        with self._lock:
            return self._full_until

    def _ask_and_release(self) -> None:
        try:
            self._ask_account()
        finally:
            self._asking.release()

    def _ask_account(self) -> None:
        raise NotImplementedError

    @contextmanager
    def _task(self) -> Iterator[None]:
        """One task of the few that may run at a time. Afterwards nothing of the book is left on the disk."""
        with self._slots:
            with self._lock:
                self._running += 1
            try:
                yield
            finally:
                with self._lock:
                    self._running -= 1
                self._forget_conversations()

    def _forget_conversations(self) -> None:
        """Only once no task is running. What cannot be removed yet goes next time."""
        with self._lock:
            if self._running:
                return
            for name in self.LEFT_BEHIND:
                path = os.path.join(self.config_dir(), name)
                if os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    try:
                        os.remove(path)
                    except OSError:
                        pass


def json_in(text: Optional[str]) -> Dict[str, Any]:
    """The JSON object in a program's output, with or without other lines around it."""
    text = text or ""
    start = text.find("{")
    try:
        found = json.JSONDecoder().raw_decode(text[start:])[0] if start >= 0 else {}
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def seconds(moment: Any) -> Optional[float]:
    try:
        return datetime.fromisoformat(str(moment).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
