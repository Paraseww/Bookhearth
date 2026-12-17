"""Model / provider configuration endpoints.

Handlers are plain ``def`` so FastAPI runs them in its threadpool
(``verify`` makes a blocking network call).
"""
from typing import Optional

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException

from app.accounts import User
from app.auth import current_user
from app import deps
from app.deps import ai_for_user
from app.services.claude_code import ACCOUNT_APP, ACCOUNT_SYSTEM, ClaudeCodeError
from app.services.llm_service import CLAUDE_CODE
from app.models import (
    ClaudeEngineStatus,
    ClaudeLoginCodeRequest,
    ClaudeLoginState,
    ClaudeUseRequest,
    ConfirmRequest,
    ModelConfigResponse,
    UpdateModelConfigRequest,
    VerifyConnectionRequest,
    VerifyConnectionResponse,
)

router = APIRouter(tags=["settings"])

# Every route works on the signed-in user's own Claude only.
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
    return ClaudeEngineStatus(**overview, active=ready)


def _after_login(llm, state: dict) -> ClaudeLoginState:
    """A finished sign-in is the person's choice of account, so it becomes the one in use."""
    if state.get("phase") == "succeeded":
        engine = llm.claude_code
        if engine.account != ACCOUNT_APP or llm.active_provider_id != CLAUDE_CODE:
            try:
                llm.use_claude_subscription(ACCOUNT_APP)
            except (ClaudeCodeError, ValueError):
                pass  # signed out again in the meantime; the status call shows the truth
    return ClaudeLoginState(**state)


def _claude_error(e: ClaudeCodeError) -> HTTPException:
    return HTTPException(status_code=409, detail=str(e))


@router.get("/api/settings/claude", response_model=ClaudeEngineStatus)
def claude_engine_status(refresh: bool = False, user: User = _User):
    return _claude_status(ai_for_user(user.id), force=refresh)


@router.post("/api/settings/claude/use", response_model=ClaudeEngineStatus)
def use_claude_engine(req: ClaudeUseRequest, user: User = _User):
    """Uses the user's own Claude account for AI tasks (only "app": the computer's sign-in is refused)."""
    llm = ai_for_user(user.id)
    try:
        llm.use_claude_subscription(req.account)
    except ClaudeCodeError as e:
        raise _claude_error(e) from e
    except ValueError as e:
        raise _bad_request(e) from e
    return _claude_status(llm)


@router.post("/api/settings/claude/login", response_model=ClaudeLoginState)
def claude_login_start(req: ConfirmRequest, user: User = _User):
    """Starts Claude Code's own sign-in (kept apart from the terminal's) and returns the link to Anthropic's page."""
    try:
        llm = ai_for_user(user.id)
        return _after_login(llm, llm.claude_code.start_login())
    except ClaudeCodeError as e:
        raise _claude_error(e) from e


@router.get("/api/settings/claude/login", response_model=ClaudeLoginState)
def claude_login_state(user: User = _User):
    llm = ai_for_user(user.id)
    return _after_login(llm, llm.claude_code.login_state())


@router.post("/api/settings/claude/login/code", response_model=ClaudeLoginState)
def claude_login_code(req: ClaudeLoginCodeRequest, user: User = _User):
    """Hands the code from Anthropic's page to the waiting Claude Code sign-in."""
    try:
        llm = ai_for_user(user.id)
        return _after_login(llm, llm.claude_code.submit_login_code(req.code))
    except ClaudeCodeError as e:
        raise _claude_error(e) from e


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
def claude_logout(req: ConfirmRequest, user: User = _User):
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
        raise _claude_error(e) from e
    if was_selected:
        llm.forget_claude_account()
    return _claude_status(llm, force=True)


class EchoChoices(BaseModel):
    ai_auto: Optional[bool] = None
    character_voices: Optional[bool] = None


@router.get("/api/settings/claude/usage")
def claude_usage(book_id: str = "", user: User = _User):
    """Claude use by Echo for this reader: today, the last 7 days, and this book."""
    ledger = deps.user_ai.ledger
    if ledger is None:
        zero = {"calls": 0, "tokens": 0, "cache_read": 0}
        return {"today": zero, "week": zero, "book": zero}
    return ledger.totals(user.id, book_id=book_id or None)


@router.get("/api/settings/echo")
def echo_choices(user: User = _User):
    return deps.accounts.get_prefs(user.id)


@router.put("/api/settings/echo")
def save_echo_choices(req: EchoChoices, user: User = _User):
    return deps.accounts.set_prefs(user.id, req.model_dump())
