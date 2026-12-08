from urllib.parse import urlencode
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse

from app.api.errors import AppError
from app.auth.schemas import (
    AuthResponse,
    GoogleCredentialRequest,
    UserLoginRequest,
    UserProfileUpdateRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.auth.security import (
    create_oauth_state_token,
    get_current_user,
    verify_oauth_state_token,
)
from app.auth.service import (
    GOOGLE_AUTH_URL,
    _upsert_google_user,
    authenticate_google_user,
    authenticate_user,
    exchange_google_code_for_profile,
    register_user,
    update_user_profile,
)
from config import FRONTEND_URL, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get("/google/config")
def google_auth_config():
    return {
        "google_enabled": bool(GOOGLE_CLIENT_ID),
        "oauth_redirect_enabled": bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET),
        "client_id": GOOGLE_CLIENT_ID or None,
        "redirect_uri": GOOGLE_REDIRECT_URI,
    }


@router.get("/google/login")
def google_oauth_login(next_url: str | None = Query(default=None)):
    if not (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET):
        raise AppError(
            "Google OAuth is not configured yet. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env.",
            status_code=503,
            code="GOOGLE_NOT_CONFIGURED",
        )
    state = create_oauth_state_token(redirect_after=next_url)
    params = urlencode(
        {
            "client_id": GOOGLE_CLIENT_ID,
            "redirect_uri": GOOGLE_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "access_type": "online",
            "prompt": "select_account",
        }
    )
    return RedirectResponse(url=f"{GOOGLE_AUTH_URL}?{params}", status_code=302)


@router.get("/google/callback")
def google_oauth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
):
    target_base = FRONTEND_URL or "/"
    if error:
        qs = urlencode({"auth_error": f"Google sign-in cancelled or failed: {error}"})
        return RedirectResponse(url=f"{target_base}/?{qs}", status_code=302)

    if not code or not state:
        qs = urlencode({"auth_error": "Missing code or state from Google callback"})
        return RedirectResponse(url=f"{target_base}/?{qs}", status_code=302)

    try:
        state_payload = verify_oauth_state_token(state)
        profile = exchange_google_code_for_profile(code)
        auth_res = _upsert_google_user(profile)
        redirect_target = state_payload.get("redirect_after") or target_base
        redirect_target = redirect_target.rstrip("/")
        return RedirectResponse(url=f"{redirect_target}/#token={auth_res['access_token']}", status_code=302)
    except Exception as exc:
        qs = urlencode({"auth_error": str(exc)})
        return RedirectResponse(url=f"{target_base}/?{qs}", status_code=302)


@router.post("/google", response_model=AuthResponse)
def google_id_token_login(payload: GoogleCredentialRequest):
    return authenticate_google_user(payload.credential)


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest):
    return register_user(
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        risk_profile=payload.risk_profile,
    )


@router.post("/login", response_model=AuthResponse)
def login(payload: UserLoginRequest):
    return authenticate_user(email=payload.email, password=payload.password)


@router.get("/me", response_model=UserResponse)
def get_me(current_user: dict = Depends(get_current_user)):
    return current_user


@router.put("/me", response_model=UserResponse)
def update_me(payload: UserProfileUpdateRequest, current_user: dict = Depends(get_current_user)):
    return update_user_profile(
        user_id=current_user["id"],
        full_name=payload.full_name,
        risk_profile=payload.risk_profile,
    )
