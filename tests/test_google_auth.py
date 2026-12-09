import uuid
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.api.main import app
from app.auth.security import create_oauth_state_token
from app.database.connection import get_connection

client = TestClient(app)


def _cleanup_user(email: str) -> None:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM users WHERE email = %s;", (email,))
        conn.commit()
    finally:
        cur.close()
        conn.close()


def test_google_config_endpoint():
    resp = client.get("/api/v1/auth/google/config")
    assert resp.status_code == 200
    data = resp.json()
    assert "google_enabled" in data
    assert "oauth_redirect_enabled" in data
    assert "redirect_uri" in data


def test_google_id_token_flow_creates_and_reuses_user_and_blocks_password_login():
    sub = f"google-sub-{uuid.uuid4().hex[:12]}"
    email = f"guser_{uuid.uuid4().hex[:10]}@gmail.com"
    fake_claims = {
        "iss": "https://accounts.google.com",
        "email_verified": True,
        "sub": sub,
        "email": email,
        "name": "Google Portfolio User",
        "picture": "https://example.com/avatar.png",
    }

    try:
        with (
            patch("app.auth.service.GOOGLE_CLIENT_ID", "test-client-id"),
            patch("app.auth.service.google_id_token.verify_oauth2_token", return_value=fake_claims) as mock_verify,
        ):
            resp1 = client.post("/api/v1/auth/google", json={"credential": "x" * 30})
            assert resp1.status_code == 200, resp1.text
            assert mock_verify.call_args.kwargs.get("clock_skew_in_seconds") == 60
            d1 = resp1.json()
            assert d1["user"]["email"] == email
            assert d1["user"]["auth_provider"] == "GOOGLE"
            assert d1["user"]["avatar_url"] == "https://example.com/avatar.png"

            # Verify issued JWT works against /me
            me_resp = client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {d1['access_token']}"},
            )
            assert me_resp.status_code == 200
            assert me_resp.json()["email"] == email

            # Second sign-in reuses the exact same user id
            resp2 = client.post("/api/v1/auth/google", json={"credential": "y" * 30})
            assert resp2.status_code == 200
            assert resp2.json()["user"]["id"] == d1["user"]["id"]

        # Password login on a Google-only account returns clean 401
        pw_resp = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "SomePassword123"},
        )
        assert pw_resp.status_code == 401
        assert "google" in pw_resp.json()["detail"].lower()

        # Unverified Google email must be rejected
        unverified_claims = dict(fake_claims, email_verified=False)
        with (
            patch("app.auth.service.GOOGLE_CLIENT_ID", "test-client-id"),
            patch("app.auth.service.google_id_token.verify_oauth2_token", return_value=unverified_claims),
        ):
            bad_resp = client.post("/api/v1/auth/google", json={"credential": "z" * 30})
            assert bad_resp.status_code == 401
    finally:
        _cleanup_user(email)


def test_google_oauth_redirect_and_callback_flow():
    sub = f"google-cb-{uuid.uuid4().hex[:12]}"
    email = f"gcb_{uuid.uuid4().hex[:10]}@gmail.com"
    fake_claims = {
        "iss": "accounts.google.com",
        "email_verified": True,
        "sub": sub,
        "email": email,
        "name": "OAuth Redirect User",
        "picture": None,
    }

    try:
        with (
            patch("app.auth.router.GOOGLE_CLIENT_ID", "test-client-id"),
            patch("app.auth.router.GOOGLE_CLIENT_SECRET", "test-client-secret"),
        ):
            login_resp = client.get("/api/v1/auth/google/login", follow_redirects=False)
            assert login_resp.status_code == 302
            loc = login_resp.headers["location"]
            assert "accounts.google.com/o/oauth2/v2/auth" in loc
            assert "client_id=test-client-id" in loc

        state = create_oauth_state_token(redirect_after="http://127.0.0.1:8000")
        with (
            patch("app.auth.service.GOOGLE_CLIENT_ID", "test-client-id"),
            patch("app.auth.service.GOOGLE_CLIENT_SECRET", "test-client-secret"),
            patch("app.auth.service.http_requests.post") as mock_token_post,
            patch("app.auth.service.google_id_token.verify_oauth2_token", return_value=fake_claims),
        ):
            mock_token_post.return_value.ok = True
            mock_token_post.return_value.json.return_value = {"id_token": "fake.id.token"}

            cb_resp = client.get(
                "/api/v1/auth/google/callback",
                params={"code": "auth-code-123", "state": state},
                follow_redirects=False,
            )
            assert cb_resp.status_code == 302
            cb_loc = cb_resp.headers["location"]
            assert cb_loc.startswith("http://127.0.0.1:8000/#token=")
    finally:
        _cleanup_user(email)
