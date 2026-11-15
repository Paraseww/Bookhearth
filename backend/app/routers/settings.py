"""Model / provider configuration endpoints.

Handlers are plain ``def`` so FastAPI runs them in its threadpool
(``verify`` makes a blocking network call).
"""
from fastapi import APIRouter, HTTPException

from app.deps import llm_service
from app.models import (
    ApiKeyRequest,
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
