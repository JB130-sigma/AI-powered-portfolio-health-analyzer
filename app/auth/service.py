import psycopg2
from app.api.errors import ConflictError, UnauthorizedError
from app.auth.security import create_access_token, hash_password, verify_password
from app.database.connection import db_transaction, get_connection


def register_user(email: str, full_name: str, password: str, risk_profile: str = "MODERATE") -> dict:
    normalized_email = email.strip().lower()
    pw_hash = hash_password(password)

    try:
        with db_transaction() as (_, cur):
            cur.execute(
                """
                INSERT INTO users (email, full_name, password_hash, risk_profile)
                VALUES (%s, %s, %s, %s)
                RETURNING id, email, full_name, risk_profile, is_active, created_at;
                """,
                (normalized_email, full_name.strip(), pw_hash, risk_profile),
            )
            row = cur.fetchone()
    except psycopg2.errors.UniqueViolation as exc:
        raise ConflictError("An account with this email already exists") from exc

    user = {
        "id": row[0],
        "email": row[1],
        "full_name": row[2],
        "risk_profile": row[3],
        "is_active": row[4],
        "created_at": row[5],
    }
    token = create_access_token(user["id"], user["email"])
    return {"access_token": token, "token_type": "bearer", "user": user}


def authenticate_user(email: str, password: str) -> dict:
    normalized_email = email.strip().lower()
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, email, full_name, password_hash, risk_profile, is_active, created_at
            FROM users
            WHERE LOWER(email) = %s;
            """,
            (normalized_email,),
        )
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()

    if not row or not verify_password(password, row[3]):
        raise UnauthorizedError("Invalid email or password")
    if not row[5]:
        raise UnauthorizedError("User account is inactive")

    user = {
        "id": row[0],
        "email": row[1],
        "full_name": row[2],
        "risk_profile": row[4],
        "is_active": row[5],
        "created_at": row[6],
    }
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
            RETURNING id, email, full_name, risk_profile, is_active, created_at;
            """,
            (full_name.strip() if full_name else None, risk_profile, user_id),
        )
        row = cur.fetchone()
    return {
        "id": row[0],
        "email": row[1],
        "full_name": row[2],
        "risk_profile": row[3],
        "is_active": row[4],
        "created_at": row[5],
    }
