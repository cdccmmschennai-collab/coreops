"""API tests for the auth flow (login, logout, me) + throttling."""
from app.core.config import settings
from app.core.redis import get_redis
from app.modules.users.models import UserRole


def test_login_success_returns_token(client, make_user):
    make_user("a@example.com", "password123", UserRole.project_manager)
    res = client.post("/api/v1/auth/login", json={"identifier": "a@example.com", "password": "password123"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["expires_in"] == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


def test_login_wrong_password_401(client, make_user):
    make_user("a@example.com", "password123")
    res = client.post("/api/v1/auth/login", json={"identifier": "a@example.com", "password": "nope"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "invalid_credentials"


def test_login_inactive_user_401(client, make_user):
    make_user("a@example.com", "password123", is_active=False)
    res = client.post("/api/v1/auth/login", json={"identifier": "a@example.com", "password": "password123"})
    assert res.status_code == 401


def test_login_email_is_case_insensitive(client, make_user):
    make_user("Mixed@Example.com", "password123")
    res = client.post("/api/v1/auth/login", json={"identifier": "mixed@example.com", "password": "password123"})
    assert res.status_code == 200


def test_me_returns_current_user(client, auth_header):
    headers = auth_header("me@example.com", role=UserRole.project_manager)
    res = client.get("/api/v1/auth/me", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["user"]["email"] == "me@example.com"
    assert body["user"]["role"] == "project_manager"
    assert body["employee"] is None
    assert body["employee_id"] is None


def test_me_includes_linked_employee_id(client, make_user, make_employee, login):
    user = make_user("linked@example.com", "password123", UserRole.employee)
    emp = make_employee(employee_code="E-100", user_id=user.id)
    headers = login("linked@example.com")
    body = client.get("/api/v1/auth/me", headers=headers).json()
    assert body["employee_id"] == str(emp.id)


def test_me_without_token_401(client):
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401


def test_logout_revokes_token(client, auth_header):
    headers = auth_header("x@example.com")
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    # token is now denylisted
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


# --- idle timeout ----------------------------------------------------------

def _session_key() -> str:
    (key,) = get_redis().keys("session:*")
    return key


def test_ordinary_requests_do_not_extend_the_idle_timeout(client, auth_header):
    headers = auth_header("idle@example.com")
    key = _session_key()
    assert get_redis().ttl(key) > settings.SESSION_IDLE_TIMEOUT_MINUTES * 60 - 10
    get_redis().expire(key, 50)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert get_redis().ttl(key) <= 50


def test_heartbeat_restarts_the_idle_timeout(client, auth_header):
    headers = auth_header("idle@example.com")
    key = _session_key()
    get_redis().expire(key, 50)
    res = client.post("/api/v1/auth/heartbeat", headers=headers)
    assert res.status_code == 200, res.text
    idle = settings.SESSION_IDLE_TIMEOUT_MINUTES * 60
    assert res.json()["idle_timeout_seconds"] == idle
    assert 0 < res.json()["expires_in"] <= settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    assert get_redis().ttl(key) > idle - 10


def test_idle_session_is_rejected_and_cannot_be_revived(client, auth_header):
    headers = auth_header("idle@example.com")
    get_redis().delete(_session_key())  # what Redis does when the time runs out
    for res in (
        client.get("/api/v1/auth/me", headers=headers),
        client.post("/api/v1/auth/heartbeat", headers=headers),
        client.get("/api/v1/auth/me", headers=headers),
    ):
        assert res.status_code == 401
        assert res.json()["error"]["code"] == "session_idle"


def test_login_throttled_after_repeated_failures(client, make_user):
    make_user("t@example.com", "password123")
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"identifier": "t@example.com", "password": "bad"})
    res = client.post("/api/v1/auth/login", json={"identifier": "t@example.com", "password": "password123"})
    assert res.status_code == 429
    assert res.json()["error"]["code"] == "rate_limited"


def test_login_empty_identifier_422(client):
    # identifier is free-form now (any non-empty string); only an empty/missing
    # value is a validation error — a non-email string is a normal auth attempt.
    res = client.post("/api/v1/auth/login", json={"identifier": "", "password": "x"})
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "validation_error"


def test_login_non_email_identifier_is_not_validation_error(client):
    res = client.post("/api/v1/auth/login", json={"identifier": "not-an-email", "password": "x"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "invalid_credentials"


# --- change password (self-service) ---------------------------------------

def test_change_password_success_rotates_credentials(client, auth_header):
    headers = auth_header("cp@example.com", "password123")
    res = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "password123", "new_password": "newpassword123"},
    )
    assert res.status_code == 204, res.text
    # old password rejected, new password accepted
    assert client.post(
        "/api/v1/auth/login",
        json={"identifier": "cp@example.com", "password": "password123"},
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/login",
        json={"identifier": "cp@example.com", "password": "newpassword123"},
    ).status_code == 200


def test_change_password_keeps_current_session_active(client, auth_header):
    headers = auth_header("cp@example.com", "password123")
    res = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "password123", "new_password": "newpassword123"},
    )
    assert res.status_code == 204
    # the existing token is NOT revoked
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200


def test_change_password_wrong_current_400(client, auth_header):
    headers = auth_header("cp@example.com", "password123")
    res = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "wrongpassword", "new_password": "newpassword123"},
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "invalid_credentials"


def test_change_password_same_as_current_422(client, auth_header):
    headers = auth_header("cp@example.com", "password123")
    res = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "password123", "new_password": "password123"},
    )
    assert res.status_code == 422


def test_change_password_too_short_422(client, auth_header):
    headers = auth_header("cp@example.com", "password123")
    res = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "password123", "new_password": "short"},
    )
    assert res.status_code == 422


def test_change_password_requires_auth_401(client):
    res = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "password123", "new_password": "newpassword123"},
    )
    assert res.status_code == 401
