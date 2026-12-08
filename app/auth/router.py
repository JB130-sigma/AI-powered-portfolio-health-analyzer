from fastapi import APIRouter, Depends, status

from app.auth.schemas import (
    AuthResponse,
    UserLoginRequest,
    UserProfileUpdateRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.auth.security import get_current_user
from app.auth.service import authenticate_user, register_user, update_user_profile

router = APIRouter(prefix="/auth", tags=["Authentication"])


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
