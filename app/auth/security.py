from datetime import datetime, timedelta, timezone
import secrets
import bcrypt
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.errors import UnauthorizedError
from app.database.connection import get_connection
from config import ACCESS_TOKEN_EXPIRE_MINUTES, JWT_ALGORITHM, JWT_SECRET_KEY

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: int, email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def create_oauth_state_token(redirect_after: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "purpose": "google_oauth_state",
        "nonce": secrets.token_urlsafe(16),
        "redirect_after": redirect_after or "",
        "iat": now,
        "exp": now + timedelta(minutes=10),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def verify_oauth_state_token(state: str) -> dict:
    try:
        payload = jwt.decode(state, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid or expired OAuth state parameter") from exc
    if payload.get("purpose") != "google_oauth_state":
        raise UnauthorizedError("Invalid OAuth state purpose")
    return payload


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid authentication token") from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Missing bearer token")

    payload = decode_access_token(credentials.credentials)
    user_id_raw = payload.get("sub")
    if not user_id_raw or not str(user_id_raw).isdigit():
        raise UnauthorizedError("Invalid token subject")

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, email, full_name, risk_profile, auth_provider, avatar_url, is_active, created_at
            FROM users
            WHERE id = %s;
            """,
            (int(user_id_raw),),
        )
        row = cur.fetchone()
        if not row:
            raise UnauthorizedError("User not found")
        if not row[6]:
            raise UnauthorizedError("User account is inactive")
        return {
            "id": row[0],
            "email": row[1],
            "full_name": row[2],
            "risk_profile": row[3],
            "auth_provider": row[4],
            "avatar_url": row[5],
            "is_active": row[6],
            "created_at": row[7],
        }
    finally:
        cur.close()
        conn.close()
