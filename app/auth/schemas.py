from datetime import datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field


class UserRegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    risk_profile: Literal["CONSERVATIVE", "MODERATE", "AGGRESSIVE"] = "MODERATE"


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class GoogleCredentialRequest(BaseModel):
    credential: str = Field(..., min_length=20)


class UserProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    risk_profile: Literal["CONSERVATIVE", "MODERATE", "AGGRESSIVE"] | None = None


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    risk_profile: str
    auth_provider: str = "LOCAL"
    avatar_url: str | None = None
    is_active: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
