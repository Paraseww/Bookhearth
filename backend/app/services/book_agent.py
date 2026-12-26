"""The book agent: prepares chapters in the background through fixed steps.

Each chapter goes through ``extract, guide, find, fix, script, voices`` in that order.
Only the open chapter and the next one are queued (``focus``), so automatic AI
work stays within the user's plan limits. When the plan is at its limit or
the account cannot be used, AI steps wait and go on by themselves once it can be used again. A failed step is never retried
automatically, and finished steps are never redone (unless rules.md changed).

State per chapter lives in the sidecar ``<book>_<chapter>.agent.json`` in
``storage_dir`` (the Docling cache dir, so deleting a book removes it).

Threading: one worker thread per book. Every shared structure is guarded by
``self._cond``; the lock is never held while a step runs. A worker owns a token;
``stop`` takes it away, and a worker writes a sidecar only while it still holds
its token (checked under the lock), so nothing is written after ``stop`` returns.
"""
import copy
import json
import logging
import os
import threading
import time
from typing import Callable, Dict, List, Optional, Set, Tuple

from app.agent.rules import rules_version, step_rules_version
from app.services.claude_code import AccountRefused, UsageLimitReached
from app.services.usage_ledger import label as usage_label

logger = logging.getLogger("echo.agent")

# layout: free, before any Claude step. No "script" step (2026-12-17): narration is made by code; Claude only casts.
ORDER = ("extract", "layout", "guide", "find", "fix", "voices")
AI_STEPS = ("guide", "find", "fix", "voices")
FINDER_STEPS = ("find", "fix", "voices")  # redone when the finder's rules change (FIND_VERSION)

_NOW_WAITED_OUT = ("usage limit was reached", "is not signed in")

Step = Callable[[str, str], None]


def _current_rules() -> Optional[str]:
    try:
        return rules_version()
    except OSError as e:
        logger.warning(f"Could not read the agent rules file: {e}")
        return None


def _current_finder() -> int:
    from app.services.finding import chapter as finding_chapter  # read at call time, so a bump is seen
    return finding_chapter.FIND_VERSION


def _current_step_rules() -> Optional[Dict[str, str]]:
    try:
        return {name: step_rules_version(name) for name in AI_STEPS}
    except OSError as e:
        logger.warning(f"Could not read the agent rules file: {e}")
        return None


def _blank_state() -> Dict:
    return {
        "steps": {name: {"status": "waiting", "error": None} for name in ORDER},
        "rules_version": _current_rules() or "",
        "rules_versions": _current_step_rules() or {},
        "finder_version": _current_finder(),
    }


class BookAgent:
    def __init__(self, steps: Dict[str, Step], storage_dir: str, *, dwell_s: float = 0.0,
                 ai_allowed: Optional[Callable[[str], bool]] = None,
                 ai_rest: Optional[Callable[[str], object]] = None, rest_check_s: float = 60.0):
        unknown = set(steps) - set(ORDER)
        if unknown:
            raise ValueError(f"Unknown agent steps: {', '.join(sorted(unknown))}")
        self.steps = dict(steps)
        self.storage_dir = storage_dir
        self._cond = threading.Condition()
        self._queues: Dict[str, List[str]] = {}
        self._workers: Dict[str, object] = {}  # book -> token of its running worker
        self._focus_gen: Dict[str, int] = {}
        self._states: Dict[Tuple[str, str], Dict] = {}
        self._local = threading.local()  # the token of the worker running this thread's step
        # Claude care (2026-12-17): Claude steps start only after the open chapter has been open dwell_s seconds,
        # and only when the owner lets Echo prepare automatically (ai_allowed) or asked for that chapter (prepare).
        self.dwell_s = dwell_s
        self.ai_allowed = ai_allowed or (lambda book_id: True)
        # The owner's plan is at its limit (truthy): AI steps are left waiting, and looked at again every rest_check_s.
        self.ai_rest = ai_rest or (lambda book_id: None)
        self.rest_check_s = rest_check_s
        self._sleeping: Dict[str, List[str]] = {}  # book -> chapters waiting for the plan
        self._alarm: Optional[threading.Timer] = None
        self._opened: Dict[str, Tuple[str, float]] = {}  # book -> (open chapter, when it was opened)
        self._asked: Set[Tuple[str, str]] = set()

    # ------------------------------------------------------------------ state
    def _path(self, book_id: str, chapter_id: str) -> str:
        return os.path.join(self.storage_dir, f"{book_id}_{chapter_id}.agent.json")

    def _load(self, book_id: str, chapter_id: str) -> Dict:
        """Cached state of a chapter. Call with the lock held."""
        key = (book_id, chapter_id)
        state = self._states.get(key)
        if state is not None:
            return state
        state = _blank_state()
        try:
            with open(self._path(book_id, chapter_id), encoding="utf-8") as f:
                stored = json.load(f)
            for name in ORDER:
                step = (stored.get("steps") or {}).get(name) or {}
                status = step.get("status")
                if status not in ("waiting", "running", "done", "failed"):
                    status = "waiting"
                if status == "failed" and any(s in str(step.get("error")) for s in _NOW_WAITED_OUT):
                    status = "waiting"  # stopped before these were waited out (2026-12-26)
                if status == "running":  # the server stopped mid-step
                    status = "waiting"
                state["steps"][name] = {"status": status, "error": step.get("error") if status == "failed" else None}
            state["rules_version"] = str(stored.get("rules_version") or "")
            saved_versions = stored.get("rules_versions")
            # Before per-step versions (2026-12-17) a chapter is taken as made with today's rules: never redone.
            state["rules_versions"] = dict(saved_versions) if isinstance(saved_versions, dict) else (
                _current_step_rules() or {})
            state["finder_version"] = stored.get("finder_version")  # missing: made before finder versions
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            logger.warning(f"Unreadable agent state for {book_id}/{chapter_id}, starting over: {e}")
        self._states[key] = state
        return state

    def _save(self, book_id: str, chapter_id: str, state: Dict) -> None:
        """Writes the sidecar atomically. Call with the lock held."""
        path = self._path(book_id, chapter_id)
        tmp = f"{path}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state, f)
            os.replace(tmp, path)
        except OSError as e:
            logger.warning(f"Could not save agent state for {book_id}/{chapter_id}: {e}")

    def state(self, book_id: str, chapter_id: str) -> Dict:
        with self._cond:
            return copy.deepcopy(self._load(book_id, chapter_id))

    # --------------------------------------------------------------- control
    def focus(self, book_id: str, chapter_ids: List[str]) -> None:
        """Replaces the book's queue with these chapters (the open one and the next one)."""
        with self._cond:
            self._queues[book_id] = list(dict.fromkeys(chapter_ids))
            self._sleeping.pop(book_id, None)  # these go to sleep again if the plan still rests
            self._cond.notify_all()  # a worker waiting out a dwell re-checks
            self._focus_gen[book_id] = self._focus_gen.get(book_id, 0) + 1
            first = chapter_ids[0] if chapter_ids else ""
            if self._opened.get(book_id, ("", 0.0))[0] != first:
                self._opened[book_id] = (first, time.monotonic())
            self._ensure_worker(book_id)

    def dwell_left(self, book_id: str, chapter_id: str) -> float:
        """Seconds before Claude may start on this chapter: the rest of its open-chapter wait (the whole wait when it
        is not the open one), none when the reader asked for it."""
        with self._cond:
            if (book_id, chapter_id) in self._asked:
                return 0.0
            opened_id, at = self._opened.get(book_id, ("", 0.0))
            if opened_id != chapter_id:
                return float(self.dwell_s)
            return max(0.0, self.dwell_s - (time.monotonic() - at))

    def prepare(self, book_id: str, chapter_id: str) -> Dict:
        """The reader asked Echo to prepare this chapter with Claude now (no wait, even in "only when I ask")."""
        with self._cond:
            self._asked.add((book_id, chapter_id))
            queue = [c for c in self._queues.get(book_id, []) if c != chapter_id]
            self._queues[book_id] = [chapter_id] + queue
            self._focus_gen[book_id] = self._focus_gen.get(book_id, 0) + 1  # a worker waiting on another chapter
            self._cond.notify_all()  # moves on; one waiting on this one starts now
            self._ensure_worker(book_id)
            return copy.deepcopy(self._load(book_id, chapter_id))

    def _claude_may_start(self, book_id: str, chapter_id: str, gen: int, allowed: bool) -> bool:
        """Waits out the chapter's dwell (lock held; the wait releases it). False: leave the Claude steps waiting
        (automatic preparing is off, or the reader moved on before the wait was over). ``allowed``: the owner lets
        Echo prepare automatically (read before the lock: it is a database read)."""
        while True:
            if (book_id, chapter_id) in self._asked:
                return True  # the reader asked for this chapter: no wait, even mid-wait
            if not allowed:
                return False
            if self._focus_gen.get(book_id, 0) != gen or book_id not in self._workers:
                return False
            opened = self._opened.get(book_id, ("", 0.0))[1]
            left = self.dwell_s - (time.monotonic() - opened)
            if left <= 0:
                return True
            self._cond.wait(timeout=left)

    def redo(self, book_id: str, chapter_id: str, step: str) -> None:
        """Marks a done step as waiting again (its chapter runs it when focused next)."""
        with self._cond:
            state = self._load(book_id, chapter_id)
            if state["steps"].get(step, {}).get("status") == "done":
                state["steps"][step] = {"status": "waiting", "error": None}
                self._save(book_id, chapter_id, state)

    def retry(self, book_id: str, chapter_id: str) -> Dict:
        """Resets the chapter's failed step to waiting and queues the chapter first."""
        with self._cond:
            self._asked.add((book_id, chapter_id))  # the reader asked: runs even in "only when I ask"
            state = self._load(book_id, chapter_id)
            for step in state["steps"].values():
                if step["status"] == "failed":
                    step["status"], step["error"] = "waiting", None
            self._save(book_id, chapter_id, state)
            queue = [c for c in self._queues.get(book_id, []) if c != chapter_id]
            self._queues[book_id] = [chapter_id] + queue
            self._ensure_worker(book_id)
            return copy.deepcopy(state)

    # ---------------------------------------------------------------- the plan is at its limit
    def sleeps(self, book_id: str, chapter_id: str) -> bool:
        """This chapter's AI work waits for the reader's plan."""
        with self._cond:
            return chapter_id in self._sleeping.get(book_id, [])

    def _sleep(self, book_id: str, chapter_id: str) -> None:
        """Call with the lock held."""
        chapters = self._sleeping.setdefault(book_id, [])
        if chapter_id not in chapters:
            chapters.append(chapter_id)
        self._set_alarm()

    def _set_alarm(self) -> None:
        """Call with the lock held."""
        if self._alarm is None and self._sleeping:
            self._alarm = threading.Timer(self.rest_check_s, self._ring)
            self._alarm.daemon = True
            self._alarm.start()

    def _ring(self) -> None:
        with self._cond:
            self._alarm = None
        try:
            self.wake()
        finally:
            with self._cond:
                self._set_alarm()

    def wake(self) -> None:
        """Goes on with the chapters whose plan can be used again (looking costs nothing of the plan)."""
        with self._cond:
            books = list(self._sleeping)
        ready = [b for b in books if not self.ai_rest(b)]  # outside the lock: a database read
        with self._cond:
            for book_id in ready:
                queue = self._queues.setdefault(book_id, [])
                queue += [c for c in self._sleeping.pop(book_id, []) if c not in queue]
                if queue:
                    self._ensure_worker(book_id)

    def stop(self, book_id: str) -> None:
        """Clears the queue; the worker exits after its current step and writes nothing more."""
        with self._cond:
            self._queues.pop(book_id, None)
            self._sleeping.pop(book_id, None)
            self._workers.pop(book_id, None)
            for key in [k for k in self._states if k[0] == book_id]:
                del self._states[key]
            self._cond.notify_all()

    def write_if_owned(self, book_id: str, write: Callable[[], None]) -> bool:
        """Steps write their files through this: ``write`` runs (under the lock, so ``stop`` cannot
        interleave) only while the calling worker still owns the book. Returns False when it does
        not, and nothing is written. Called outside a worker (direct use, tests), it just writes."""
        with self._cond:
            token = getattr(self._local, "token", None)
            if token is not None and not self._owns(book_id, token):
                return False
            write()
            return True

    def wait_idle(self, book_id: str, timeout: float) -> bool:
        """Waits until the book has no worker. Returns False on timeout (used by tests)."""
        with self._cond:
            return self._cond.wait_for(lambda: book_id not in self._workers, timeout=timeout)

    def _ensure_worker(self, book_id: str) -> None:
        if book_id in self._workers:
            return
        token = object()
        self._workers[book_id] = token
        threading.Thread(target=self._work, args=(book_id, token), name=f"book-agent-{book_id}", daemon=True).start()

    # ---------------------------------------------------------------- worker
    def _owns(self, book_id: str, token: object) -> bool:
        return self._workers.get(book_id) is token

    def _exiting(self, book_id: str) -> None:
        """Test hook: runs outside the lock just before the worker thread ends."""

    def _work(self, book_id: str, token: object) -> None:
        try:
            while True:
                with self._cond:
                    if not self._owns(book_id, token):
                        return
                    queue = self._queues.get(book_id)
                    if not queue:
                        # Give up the token in the same locked block that saw the empty queue,
                        # so a focus arriving now starts a new worker instead of being lost.
                        del self._workers[book_id]
                        self._cond.notify_all()
                        return
                    chapter_id = queue.pop(0)
                    gen = self._focus_gen.get(book_id, 0)
                    state = self._load(book_id, chapter_id)
                    current = _current_rules()
                    versions = _current_step_rules()
                    if current is not None and versions is not None and state.get("rules_versions") != versions:
                        # Only the steps whose own rules changed are done again (each redo spends Claude).
                        for name in AI_STEPS:
                            if state.get("rules_versions", {}).get(name) != versions[name]:
                                state["steps"][name] = {"status": "waiting", "error": None}
                        state["rules_version"], state["rules_versions"] = current, versions
                        self._save(book_id, chapter_id, state)
                    finder = _current_finder()
                    if state.get("finder_version") != finder:
                        for name in FINDER_STEPS:
                            state["steps"][name] = {"status": "waiting", "error": None}
                        state["finder_version"] = finder
                        self._save(book_id, chapter_id, state)
                if not self._run_chapter(book_id, chapter_id, token, gen):
                    return
        except Exception:
            logger.exception(f"Book agent worker for {book_id} crashed")
        finally:
            self._exiting(book_id)
            with self._cond:
                if self._owns(book_id, token):
                    del self._workers[book_id]
                self._cond.notify_all()

    def _run_chapter(self, book_id: str, chapter_id: str, token: object, gen: int) -> bool:
        """Runs the chapter's remaining steps. Returns False when the worker was stopped."""
        allowed = self.ai_allowed(book_id)  # outside the lock: a database read
        for name in ORDER:
            resting = name in AI_STEPS and self.ai_rest(book_id)  # outside the lock too
            with self._cond:
                if not self._owns(book_id, token):
                    return False
                state = self._load(book_id, chapter_id)
                step = state["steps"][name]
                if step["status"] == "done":
                    continue
                if step["status"] == "failed" or name not in self.steps:
                    return True
                if name in AI_STEPS and not self._claude_may_start(book_id, chapter_id, gen, allowed):
                    return True
                if resting:
                    self._sleep(book_id, chapter_id)
                    return True
                if not self._owns(book_id, token):
                    return False
                state = self._load(book_id, chapter_id)
                step = state["steps"][name]
                step["status"], step["error"] = "running", None
                self._save(book_id, chapter_id, state)
                fn = self.steps[name]

            self._local.token = token
            try:
                with usage_label(book_id, chapter_id, name):
                    fn(book_id, chapter_id)
                result = {"status": "done", "error": None}
            except (UsageLimitReached, AccountRefused) as e:
                logger.info(f"Agent step {name} waits for the plan ({book_id}/{chapter_id}): {e}")
                result = {"status": "waiting", "error": None}
            except Exception as e:
                logger.warning(f"Agent step {name} failed for {book_id}/{chapter_id}: {e}")
                result = {"status": "failed", "error": str(e) or e.__class__.__name__}
            finally:
                self._local.token = None

            with self._cond:
                if not self._owns(book_id, token):
                    return False
                state = self._load(book_id, chapter_id)
                state["steps"][name] = result
                self._save(book_id, chapter_id, state)
                if result["status"] == "failed":
                    return True
                if result["status"] == "waiting":
                    self._sleep(book_id, chapter_id)
                    return True
                if self._focus_gen.get(book_id, 0) != gen:
                    return True  # the reader moved on; its chapters come first
        return True
