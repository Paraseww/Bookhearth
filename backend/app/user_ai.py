"""Each user's own AI: one gateway per account, with a folder of its own for each AI's program."""
import os
import threading
from typing import Callable, Dict, List, Optional

from app.accounts import AccountStore
from app.services.ai_programs import AiPrograms
from app.services.claude_code import ClaudeCodeEngine
from app.services.codex_engine import CodexEngine
from app.services.gemini_engine import GeminiEngine
from app.services.grok_engine import GrokEngine
from app.services.llm_service import CHATGPT, CLAUDE_CODE, GOOGLE, GROK, UniversalAIGateway
from app.services.usage_ledger import UsageLedger


class UserAI:
    """Hands out each user's own ``UniversalAIGateway`` (cached, thread-safe).

    Every gateway runs Claude Code with ``CLAUDE_CONFIG_DIR=<root_dir>/<user_id>`` and Codex with
    ``CODEX_HOME=<chatgpt_accounts beside root_dir>/<user_id>`` (Grok: ``GROK_HOME``, ``grok_accounts``; Gemini: ``google_accounts``), and saves the
    user's choice in their account record, never in ``.env``.
    """

    def __init__(self, root_dir: str, accounts: AccountStore, *, command: Optional[List[str]] = None,
                 codex_command: Optional[List[str]] = None, grok_command: Optional[List[str]] = None,
                 gemini_command: Optional[List[str]] = None, ledger: Optional[UsageLedger] = None, programs: Optional[AiPrograms] = None):
        self.root_dir = root_dir
        self.chatgpt_root = os.path.join(os.path.dirname(os.path.abspath(root_dir)), "chatgpt_accounts")
        self.grok_root = os.path.join(os.path.dirname(os.path.abspath(root_dir)), "grok_accounts")
        self.google_root = os.path.join(os.path.dirname(os.path.abspath(root_dir)), "google_accounts")
        self.accounts = accounts
        self._command = command  # tests only: a fake Claude Code program
        self._codex_command = codex_command  # tests only: a fake Codex program
        self._grok_command = grok_command  # tests only: a fake Grok program
        self._gemini_command = gemini_command  # tests only: a fake Antigravity program
        self._programs = programs  # the programs Echo downloaded itself
        self.ledger = ledger  # every AI call is recorded here for its user
        self._gateways: Dict[str, UniversalAIGateway] = {}
        self._lock = threading.Lock()
        # Tests only: when set, every user gets this one gateway.
        self.shared: Optional[UniversalAIGateway] = None

    @staticmethod
    def _folder(root: str, user_id: str) -> str:
        if not user_id or os.sep in user_id or "/" in user_id or user_id in (".", ".."):
            raise ValueError("Invalid user id")
        path = os.path.join(root, user_id)
        os.makedirs(path, mode=0o700, exist_ok=True)
        os.chmod(path, 0o700)  # makedirs' mode is reduced by the umask
        return path

    def _own_copy(self, ai: str) -> Callable[[], Optional[str]]:
        return lambda: self._programs.path(ai) if self._programs else None

    def gateway_for(self, user_id: str) -> UniversalAIGateway:
        if self.shared is not None:
            return self.shared
        with self._lock:
            gateway = self._gateways.get(user_id)
            if gateway is None:
                engine = ClaudeCodeEngine(command=self._command, app_config_dir=self._folder(self.root_dir, user_id), per_user=True,
                                          own_copy=self._own_copy(CLAUDE_CODE))
                codex = CodexEngine(command=self._codex_command, config_dir=self._folder(self.chatgpt_root, user_id),
                                    own_copy=self._own_copy(CHATGPT))
                grok = GrokEngine(command=self._grok_command, config_dir=self._folder(self.grok_root, user_id),
                                  own_copy=self._own_copy(GROK))
                google = GeminiEngine(command=self._gemini_command, config_dir=self._folder(self.google_root, user_id),
                                      own_copy=self._own_copy(GOOGLE))
                if self.ledger is not None:
                    engine.on_usage = lambda usage, uid=user_id: self.ledger.record(uid, usage, ai=CLAUDE_CODE)
                    codex.on_usage = lambda usage, uid=user_id: self.ledger.record(uid, usage, ai=CHATGPT)
                    grok.on_usage = lambda usage, uid=user_id: self.ledger.record(uid, usage, ai=GROK)
                    google.on_usage = lambda usage, uid=user_id: self.ledger.record(uid, usage, ai=GOOGLE)
                gateway = UniversalAIGateway(
                    claude_code=engine,
                    codex=codex,
                    grok=grok,
                    google=google,
                    saved=self.accounts.get_ai_settings(user_id),
                    save=lambda settings, uid=user_id: self.accounts.set_ai_settings(uid, settings),
                )
                self._gateways[user_id] = gateway
            return gateway

    def close(self) -> None:
        """Echo is closing: a sign-in still waiting for the browser must not keep running without it."""
        with self._lock:
            gateways = list(self._gateways.values())
        for gateway in gateways:
            gateway.codex.cancel_login()
            gateway.grok.cancel_login()
            gateway.google.cancel_login()
