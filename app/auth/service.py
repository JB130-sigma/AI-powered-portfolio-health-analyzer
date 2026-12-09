import psycopg2
import requests as http_requests
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.api.errors import AppError, ConflictError, UnauthorizedError
from app.auth.security import create_access_token, hash_password, verify_password
from app.database.connection import db_transaction, get_connection
from config import GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


def _row_to_user(row) -> dict:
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


def register_user(email: str, full_name: str, password: str, risk_profile: str = "MODERATE") -> dict:
    normalized_email = email.strip().lower()
    pw_hash = hash_password(password)

    try:
        with db_transaction() as (_, cur):
            cur.execute(
                """
                INSERT INTO users (email, full_name, password_hash, auth_provider, risk_profile)
                VALUES (%s, %s, %s, 'LOCAL', %s)
                RETURNING id, email, full_name, risk_profile, auth_provider, avatar_url, is_active, created_at;
                """,
                (normalized_email, full_name.strip(), pw_hash, risk_profile),
            )
            user = _row_to_user(cur.fetchone())
    except psycopg2.errors.UniqueViolation as exc:
        raise ConflictError("An account with this email already exists") from exc

    token = create_access_token(user["id"], user["email"])
    return {"access_token": token, "token_type": "bearer", "user": user}


def authenticate_user(email: str, password: str) -> dict:
    normalized_email = email.strip().lower()
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, email, full_name, password_hash, risk_profile, auth_provider, avatar_url, is_active, created_at
            FROM users
            WHERE LOWER(email) = %s;
            """,
            (normalized_email,),
        )
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()

    if not row:
        raise UnauthorizedError("Invalid email or password")
    if not row[3]:
        raise UnauthorizedError("This account uses Google Sign-In. Please continue with Google.")
    if not verify_password(password, row[3]):
        raise UnauthorizedError("Invalid email or password")
    if not row[7]:
        raise UnauthorizedError("User account is inactive")

    user = {
        "id": row[0],
        "email": row[1],
        "full_name": row[2],
        "risk_profile": row[4],
        "auth_provider": row[5],
        "avatar_url": row[6],
        "is_active": row[7],
        "created_at": row[8],
    }
    token = create_access_token(user["id"], user["email"])
    return {"access_token": token, "token_type": "bearer", "user": user}


def verify_google_id_token(credential: str) -> dict:
    if not GOOGLE_CLIENT_ID:
        raise AppError(
            "Google Sign-In is not configured on the server (missing GOOGLE_CLIENT_ID).",
            status_code=503,
            code="GOOGLE_NOT_CONFIGURED",
        )
    try:
        id_info = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            GOOGLE_CLIENT_ID,
            clock_skew_in_seconds=60,
        )
    except Exception as exc:
        raise UnauthorizedError(f"Invalid Google credential: {exc}") from exc

    if id_info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise UnauthorizedError("Invalid Google token issuer")
    if not id_info.get("email_verified"):
        raise UnauthorizedError("Google account email is not verified")
    if not id_info.get("sub") or not id_info.get("email"):
        raise UnauthorizedError("Google token missing required identity fields")

    return {
        "sub": str(id_info["sub"]),
        "email": str(id_info["email"]).strip().lower(),
        "full_name": str(id_info.get("name") or id_info["email"].split("@")[0]).strip(),
        "avatar_url": id_info.get("picture"),
    }


def exchange_google_code_for_profile(code: str) -> dict:
    if not (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET):
        raise AppError(
            "Google OAuth redirect flow is not configured (missing GOOGLE_CLIENT_ID or GOOGLE_CLIENT_SECRET).",
            status_code=503,
            code="GOOGLE_NOT_CONFIGURED",
        )
    resp = http_requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri": GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    if not resp.ok:
        raise UnauthorizedError("Failed to exchange Google authorization code")
    token_data = resp.json()
    raw_id_token = token_data.get("id_token")
    if not raw_id_token:
        raise UnauthorizedError("Google OAuth response did not include an id_token")
    return verify_google_id_token(raw_id_token)


def authenticate_google_user(credential: str) -> dict:
    profile = verify_google_id_token(credential)
    return _upsert_google_user(profile)


def _upsert_google_user(profile: dict) -> dict:
    with db_transaction() as (_, cur):
        cur.execute(
            """
            SELECT id, email, full_name, risk_profile, auth_provider, avatar_url, is_active, created_at
            FROM users
            WHERE google_sub = %s OR LOWER(email) = %s
            LIMIT 1;
            """,
            (profile["sub"], profile["email"]),
        )
        existing = cur.fetchone()
        if existing:
            if not existing[6]:
                raise UnauthorizedError("User account is inactive")
            cur.execute(
                """
                UPDATE users
                SET
                    google_sub = COALESCE(google_sub, %s),
                    avatar_url = COALESCE(%s, avatar_url),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                RETURNING id, email, full_name, risk_profile, auth_provider, avatar_url, is_active, created_at;
                """,
                (profile["sub"], profile["avatar_url"], existing[0]),
            )
            user = _row_to_user(cur.fetchone())
        else:
            cur.execute(
                """
                INSERT INTO users (email, full_name, password_hash, auth_provider, google_sub, avatar_url, risk_profile)
                VALUES (%s, %s, NULL, 'GOOGLE', %s, %s, 'MODERATE')
                RETURNING id, email, full_name, risk_profile, auth_provider, avatar_url, is_active, created_at;
                """,
                (profile["email"], profile["full_name"], profile["sub"], profile["avatar_url"]),
            )
            user = _row_to_user(cur.fetchone())

    token = create_access_token(user["id"], user["email"])
    return {"access_token": token, "token_type": "bearer", "user": user}


def update_user_profile(user_id: int, full_name: str | None, risk_profile: str | None) -> dict:
    with db_transaction() as (_, cur):
        cur.execute(
            """
            UPDATE users
            SET
                full_name = COALESCE(%s, full_name),
                risk_profile = COALESCE(%s, risk_profile),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = %s
            RETURNING id, email, full_name, risk_profile, auth_provider, avatar_url, is_active, created_at;
            """,
            (full_name.strip() if full_name else None, risk_profile, user_id),
        )
        return _row_to_user(cur.fetchone())
