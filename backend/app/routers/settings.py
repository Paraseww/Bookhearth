"""Model / provider configuration endpoints.

Handlers are plain ``def`` so FastAPI runs them in its threadpool
(``verify`` makes a blocking network call).
"""
from fastapi import APIRouter, HTTPException

from app.deps import llm_service
from app.services.claude_code import ACCOUNT_APP, ClaudeCodeError
from app.services.llm_service import CLAUDE_CODE
from app.models import (
    ApiKeyRequest,
    ClaudeEngineStatus,
    ClaudeLoginCodeRequest,
    ClaudeLoginState,
    ClaudeUseRequest,
    ConfirmRequest,
    ConnectAccountRequest,
    DisconnectAccountRequest,
    ModelConfigResponse,
    ProviderChangeRequest,
    UpdateModelConfigRequest,
    VerifyConnectionRequest,
    VerifyConnectionResponse,
)

router = APIRouter(tags=["settings"])


def _bad_request(e: ValueError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(e))


@router.get("/api/llm/status", response_model=ModelConfigResponse)
def get_llm_status():
    """Returns the active provider, model, and full OpenMaus-style provider directory."""
    return llm_service.get_status()


@router.post("/api/settings/model", response_model=ModelConfigResponse)
def update_model_config(req: UpdateModelConfigRequest):
    """Updates active provider, model name, custom base URL, and API key."""
    try:
        return llm_service.update_model_config(
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            base_url=req.base_url,
        )
    except ValueError as e:
        raise _bad_request(e) from e


@router.post("/api/settings/verify", response_model=VerifyConnectionResponse)
def verify_model_connection(req: VerifyConnectionRequest):
    """Sends a lightweight health check to test latency and authentication."""
    try:
        res = llm_service.verify_connection(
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

def _claude_status(force: bool = False) -> ClaudeEngineStatus:
    overview = llm_service.claude_code.overview(force=force)
    ready = overview["signed_in"] and llm_service.active_provider_id == CLAUDE_CODE
    return ClaudeEngineStatus(**overview, active=ready)


def _after_login(state: dict) -> ClaudeLoginState:
    """A finished sign-in is the person's choice of account, so it becomes the one in use."""
    if state.get("phase") == "succeeded":
        engine = llm_service.claude_code
        if engine.account != ACCOUNT_APP or llm_service.active_provider_id != CLAUDE_CODE:
            try:
                llm_service.use_claude_subscription(ACCOUNT_APP)
            except (ClaudeCodeError, ValueError):
                pass  # signed out again in the meantime; the status call shows the truth
    return ClaudeLoginState(**state)


def _claude_error(e: ClaudeCodeError) -> HTTPException:
    return HTTPException(status_code=409, detail=str(e))


@router.get("/api/settings/claude", response_model=ClaudeEngineStatus)
def claude_engine_status(refresh: bool = False):
    return _claude_status(force=refresh)


@router.post("/api/settings/claude/use", response_model=ClaudeEngineStatus)
def use_claude_engine(req: ClaudeUseRequest):
    """Uses the chosen Claude account ("system" or "app") for AI tasks."""
    try:
        llm_service.use_claude_subscription(req.account)
    except ClaudeCodeError as e:
        raise _claude_error(e) from e
    except ValueError as e:
        raise _bad_request(e) from e
    return _claude_status()


@router.post("/api/settings/claude/login", response_model=ClaudeLoginState)
def claude_login_start(req: ConfirmRequest):
    """Starts Claude Code's own sign-in (kept apart from the terminal's) and returns the link to Anthropic's page."""
    try:
        return _after_login(llm_service.claude_code.start_login())
    except ClaudeCodeError as e:
        raise _claude_error(e) from e


@router.get("/api/settings/claude/login", response_model=ClaudeLoginState)
def claude_login_state():
    return _after_login(llm_service.claude_code.login_state())


@router.post("/api/settings/claude/login/code", response_model=ClaudeLoginState)
def claude_login_code(req: ClaudeLoginCodeRequest):
    """Hands the code from Anthropic's page to the waiting Claude Code sign-in."""
    try:
        return _after_login(llm_service.claude_code.submit_login_code(req.code))
    except ClaudeCodeError as e:
        raise _claude_error(e) from e


@router.post("/api/settings/claude/login/cancel", response_model=ClaudeLoginState)
def claude_login_cancel(req: ConfirmRequest):
    return ClaudeLoginState(**llm_service.claude_code.cancel_login())


@router.post("/api/settings/claude/forget", response_model=ClaudeEngineStatus)
def claude_forget_account(req: ConfirmRequest):
    """Stops using the chosen account, so another can be chosen. Signs nothing out."""
    llm_service.forget_claude_account()
    return _claude_status()


@router.post("/api/settings/claude/logout", response_model=ClaudeEngineStatus)
def claude_logout(req: ConfirmRequest):
    """Signs out the account that was signed in from inside the app.

    The computer's own Claude Code sign-in (the one the terminal uses) is never signed out here.
    """
    if not req.confirm:
        raise HTTPException(status_code=400, detail="Confirmation required")
    was_selected = llm_service.claude_code.account == ACCOUNT_APP
    try:
        llm_service.claude_code.logout()
    except ClaudeCodeError as e:
        raise _claude_error(e) from e
    if was_selected:
        llm_service.forget_claude_account()
    return _claude_status(force=True)


# Legacy compatibility endpoints
@router.post("/api/settings/provider")
def switch_provider_legacy(req: ProviderChangeRequest):
    success = llm_service.set_provider(req.provider)
    if not success:
        raise HTTPException(status_code=400, detail=f"Unsupported provider: '{req.provider}'")
    return llm_service.get_status()


@router.post("/api/settings/api-key")
def set_api_key_legacy(req: ApiKeyRequest):
    try:
        llm_service.set_api_key(req.api_key, req.provider)
    except ValueError as e:
        raise _bad_request(e) from e
    return {
        "success": True,
        "configured": llm_service.is_configured(),
        "status": llm_service.get_status(),
    }


@router.post("/api/settings/account/connect")
def connect_provider_account(req: ConnectAccountRequest):
    """Stores an API key (``auth_token``) with an optional display label (``account_name``)."""
    try:
        new_status = llm_service.connect_account(
            provider_id=req.provider,
            account_name=req.account_name,
            auth_token=req.auth_token,
        )
    except ValueError as e:
        raise _bad_request(e) from e
    return {
        "success": True,
        "configured": llm_service.is_configured(),
        "status": new_status,
    }


@router.post("/api/settings/account/disconnect")
def disconnect_provider_account(req: DisconnectAccountRequest):
    """Disconnects linked provider account."""
    new_status = llm_service.disconnect_account(provider_id=req.provider)
    return {
        "success": True,
        "configured": llm_service.is_configured(),
        "status": new_status,
    }
