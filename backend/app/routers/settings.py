"""Model / provider configuration endpoints.

Handlers are plain ``def`` so FastAPI runs them in its threadpool
(``verify`` makes a blocking network call).
"""
from typing import Callable, Literal, Optional

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException

from app.accounts import User
from app.auth import current_user
from app import deps
from app.deps import ai_for_user
from app.services.claude_code import ACCOUNT_APP, ACCOUNT_SYSTEM, ClaudeCodeError
from app.services.codex_engine import CodexError
from app.services.llm_service import CHATGPT, CLAUDE_CODE
from app.models import (
    AiProgramRequest,
    AiProgramState,
    AiState,
    ChatGptLoginRequest,
    ChatGptLoginState,
    ChatGptStatus,
    ClaudeEngineStatus,
    ClaudeLoginCodeRequest,
    ClaudeLoginState,
    ClaudeUseRequest,
    ConfirmRequest,
    ModelConfigResponse,
    SignOutRequest,
    UpdateModelConfigRequest,
    VerifyConnectionRequest,
    VerifyConnectionResponse,
)

router = APIRouter(tags=["settings"])

# Every route works on the signed-in user's own AI only.
_User = Depends(current_user)


def _bad_request(e: ValueError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(e))


@router.get("/api/llm/status", response_model=ModelConfigResponse)
def get_llm_status(user: User = _User):
    """Returns the active provider, model, and full OpenMaus-style provider directory."""
    return ai_for_user(user.id).get_status()


@router.post("/api/settings/model", response_model=ModelConfigResponse)
def update_model_config(req: UpdateModelConfigRequest, user: User = _User):
    """Updates active provider, model name, custom base URL, and API key."""
    try:
        return ai_for_user(user.id).update_model_config(
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            base_url=req.base_url,
        )
    except ValueError as e:
        raise _bad_request(e) from e


@router.post("/api/settings/verify", response_model=VerifyConnectionResponse)
def verify_model_connection(req: VerifyConnectionRequest, user: User = _User):
    """Sends a lightweight health check to test latency and authentication."""
    try:
        res = ai_for_user(user.id).verify_connection(
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            base_url=req.base_url,
        )
    except ValueError as e:
        raise _bad_request(e) from e
    return VerifyConnectionResponse(**res)


# ------------------------------------------------------------------
# Sign in with a Claude subscription (through the Claude Code program)
# ------------------------------------------------------------------
# Every write below takes a JSON body, so a page on another site cannot trigger it.

def _claude_status(llm, force: bool = False) -> ClaudeEngineStatus:
    overview = llm.claude_code.overview(force=force)
    if llm.per_user:  # never show one person the computer owner's own Claude sign-in
        overview[ACCOUNT_SYSTEM] = {"signed_in": False, "plan": None, "email": None}
    ready = overview["signed_in"] and llm.active_provider_id == CLAUDE_CODE
    return ClaudeEngineStatus(**overview, active=ready, refused=overview["signed_in"] and llm.refused(CLAUDE_CODE))


def _engines(llm, ai: str) -> tuple:
    """(the engine of ``ai``, the other one)"""
    return (llm.codex, llm.claude_code) if ai == CHATGPT else (llm.claude_code, llm.codex)


def _choose(llm, ai: str) -> None:
    """The reader chose ``ai``. Every sign-in so far is settled: an old one that is looked at again (the window
    reopens) must not undo this choice."""
    if ai == CHATGPT:
        llm.use_chatgpt()
    else:
        llm.use_claude_subscription(ACCOUNT_APP)
    engine, other = _engines(llm, ai)
    other.cancel_login()
    llm.settled_sign_ins = {e.login_state()["flow_id"] for e in (engine, other)}
    deps.book_agent.wake()  # chapters that waited for the other plan go on with this one


def _start_login(llm, ai: str, start: Callable[[], dict]) -> dict:
    """One sign-in at a time. Already signed in counts as choosing that AI."""
    _engines(llm, ai)[1].cancel_login()
    state = start()
    if state.get("phase") == "succeeded":
        _choose(llm, ai)
    return state


def _after_login(llm, ai: str, state: dict) -> dict:
    """A finished sign-in is the reader's choice of AI, so it becomes the one in use: once."""
    if state.get("phase") == "succeeded" and state.get("flow_id") not in llm.settled_sign_ins:
        try:
            _choose(llm, ai)
        except (ClaudeCodeError, CodexError, ValueError):
            pass  # signed out again in the meantime; the status call shows the truth
    return state


def _ai_error(e: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(e))


@router.get("/api/settings/claude", response_model=ClaudeEngineStatus)
def claude_engine_status(refresh: bool = False, user: User = _User):
    return _claude_status(ai_for_user(user.id), force=refresh)


@router.post("/api/settings/claude/use", response_model=ClaudeEngineStatus)
def use_claude_engine(req: ClaudeUseRequest, user: User = _User):
    """Uses the user's own Claude account for AI tasks (only "app": the computer's sign-in is refused)."""
    llm = ai_for_user(user.id)
    try:
        if req.account == ACCOUNT_APP:
            _choose(llm, CLAUDE_CODE)
        else:
            llm.use_claude_subscription(req.account)
    except ClaudeCodeError as e:
        raise _ai_error(e) from e
    except ValueError as e:
        raise _bad_request(e) from e
    return _claude_status(llm)


@router.post("/api/settings/claude/login", response_model=ClaudeLoginState)
def claude_login_start(req: ConfirmRequest, user: User = _User):
    """Starts Claude Code's own sign-in (kept apart from the terminal's) and returns the link to Anthropic's page."""
    try:
        llm = ai_for_user(user.id)
        return ClaudeLoginState(**_start_login(llm, CLAUDE_CODE, llm.claude_code.start_login))
    except ClaudeCodeError as e:
        raise _ai_error(e) from e


@router.get("/api/settings/claude/login", response_model=ClaudeLoginState)
def claude_login_state(user: User = _User):
    llm = ai_for_user(user.id)
    return ClaudeLoginState(**_after_login(llm, CLAUDE_CODE, llm.claude_code.login_state()))


@router.post("/api/settings/claude/login/code", response_model=ClaudeLoginState)
def claude_login_code(req: ClaudeLoginCodeRequest, user: User = _User):
    """Hands the code from Anthropic's page to the waiting Claude Code sign-in."""
    try:
        llm = ai_for_user(user.id)
        return ClaudeLoginState(**_after_login(llm, CLAUDE_CODE, llm.claude_code.submit_login_code(req.code)))
    except ClaudeCodeError as e:
        raise _ai_error(e) from e


@router.post("/api/settings/claude/login/cancel", response_model=ClaudeLoginState)
def claude_login_cancel(req: ConfirmRequest, user: User = _User):
    return ClaudeLoginState(**ai_for_user(user.id).claude_code.cancel_login())


@router.post("/api/settings/claude/forget", response_model=ClaudeEngineStatus)
def claude_forget_account(req: ConfirmRequest, user: User = _User):
    """Stops using the chosen account, so another can be chosen. Signs nothing out."""
    llm = ai_for_user(user.id)
    llm.forget_claude_account()
    return _claude_status(llm)


@router.post("/api/settings/claude/logout", response_model=ClaudeEngineStatus)
def claude_logout(req: SignOutRequest, user: User = _User):
    """Signs out the account that was signed in from inside the app.

    The computer's own Claude Code sign-in (the one the terminal uses) is never signed out here.
    """
    if not req.confirm:
        raise HTTPException(status_code=400, detail="Confirmation required")
    llm = ai_for_user(user.id)
    was_selected = llm.claude_code.account == ACCOUNT_APP
    try:
        llm.claude_code.logout()
    except ClaudeCodeError as e:
        raise _ai_error(e) from e
    if was_selected:
        llm.forget_claude_account()
    if req.again:
        llm.keep_books_open()
    return _claude_status(llm, force=True)


# ------------------------------------------------------------------
# Sign in with a ChatGPT plan (through OpenAI's own program)
# ------------------------------------------------------------------

# ------------------------------------------------------------------
# Getting the program of an AI that is not on this computer yet
# ------------------------------------------------------------------

@router.get("/api/settings/ai/program", response_model=AiProgramState)
def ai_program(ai: Literal["claude_code", "chatgpt"], user: User = _User):
    return deps.ai_programs.state(ai)


@router.post("/api/settings/ai/program/start", response_model=AiProgramState)
def ai_program_start(req: AiProgramRequest, user: User = _User):
    if not req.confirm:
        raise HTTPException(status_code=400, detail="Confirmation required.")
    return deps.ai_programs.start(req.ai)


@router.post("/api/settings/ai/program/cancel", response_model=AiProgramState)
def ai_program_cancel(req: AiProgramRequest, user: User = _User):
    return deps.ai_programs.cancel(req.ai)


def _chatgpt_status(llm, force: bool = False) -> ChatGptStatus:
    status = llm.codex.status(force=force)
    return ChatGptStatus(**status, active=status["signed_in"] and llm.active_provider_id == CHATGPT,
                         refused=status["signed_in"] and llm.refused(CHATGPT))


@router.get("/api/settings/chatgpt", response_model=ChatGptStatus)
def chatgpt_status(refresh: bool = False, user: User = _User):
    return _chatgpt_status(ai_for_user(user.id), force=refresh)


@router.post("/api/settings/chatgpt/use", response_model=ChatGptStatus)
def use_chatgpt(req: ConfirmRequest, user: User = _User):
    llm = ai_for_user(user.id)
    try:
        _choose(llm, CHATGPT)
    except CodexError as e:
        raise _ai_error(e) from e
    return _chatgpt_status(llm)


@router.post("/api/settings/chatgpt/login", response_model=ChatGptLoginState)
def chatgpt_login_start(req: ChatGptLoginRequest, user: User = _User):
    """Starts the program's own sign-in. It opens OpenAI's page itself, except with ``device``."""
    llm = ai_for_user(user.id)
    try:
        return _start_login(llm, CHATGPT, lambda: llm.codex.start_login(device=req.device))
    except CodexError as e:
        raise _ai_error(e) from e


@router.get("/api/settings/chatgpt/login", response_model=ChatGptLoginState)
def chatgpt_login_state(user: User = _User):
    llm = ai_for_user(user.id)
    return _after_login(llm, CHATGPT, llm.codex.login_state())


@router.post("/api/settings/chatgpt/login/cancel", response_model=ChatGptLoginState)
def chatgpt_login_cancel(req: ConfirmRequest, user: User = _User):
    return ai_for_user(user.id).codex.cancel_login()


@router.post("/api/settings/chatgpt/logout", response_model=ChatGptStatus)
def chatgpt_logout(req: SignOutRequest, user: User = _User):
    """Signs ChatGPT out of Echo only. Echo never moves to the other AI by itself."""
    if not req.confirm:
        raise HTTPException(status_code=400, detail="Confirmation required")
    llm = ai_for_user(user.id)
    try:
        llm.sign_out_chatgpt()
    except CodexError as e:
        raise _ai_error(e) from e
    if req.again:
        llm.keep_books_open()
    return _chatgpt_status(llm)


class EchoChoices(BaseModel):
    ai_auto: Optional[bool] = None
    character_voices: Optional[bool] = None


@router.get("/api/settings/ai/state", response_model=AiState)
def ai_state(user: User = _User):
    """Is the AI in use connected? Asked every few seconds while Echo is on screen, so it must stay cheap."""
    llm = ai_for_user(user.id)
    return AiState(configured=llm.works(), set_up=llm.may_use_echo())


@router.get("/api/settings/ai/usage")
def ai_usage(book_id: str = "", ai: str = "", user: User = _User):
    """AI use by Echo for this reader (``ai``: only that one's): today, the last 7 days, and this book."""
    ledger = deps.user_ai.ledger
    if ledger is None:
        zero = {"calls": 0, "tokens": 0, "cache_read": 0}
        return {"today": zero, "week": zero, "book": zero}
    return ledger.totals(user.id, book_id=book_id or None, ai=ai or None)


@router.get("/api/settings/echo")
def echo_choices(user: User = _User):
    return deps.accounts.get_prefs(user.id)


@router.put("/api/settings/echo")
def save_echo_choices(req: EchoChoices, user: User = _User):
    return deps.accounts.set_prefs(user.id, req.model_dump())
