from fastapi.testclient import TestClient


def _register_payload(email: str = "student@university.edu", password: str = "StudyGap123") -> dict:
    return {
        "email": email,
        "password": password,
        "full_name": "Ada Lovelace",
        "university": "Tech University",
        "degree_program": "B.S. Computer Science",
        "semester_or_year": "Year 3",
    }


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_register_login_and_me(client: TestClient) -> None:
    reg = client.post("/api/v1/auth/register", json=_register_payload())
    assert reg.status_code == 201
    tokens = reg.json()
    assert "access_token" in tokens
    assert "refresh_token" in tokens
    assert tokens["token_type"] == "bearer"

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "student@university.edu"

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "STUDENT@university.edu", "password": "StudyGap123"},
    )
    assert login.status_code == 200
    assert "access_token" in login.json()


def test_duplicate_email_rejected(client: TestClient) -> None:
    first = client.post("/api/v1/auth/register", json=_register_payload())
    assert first.status_code == 201
    second = client.post("/api/v1/auth/register", json=_register_payload())
    assert second.status_code == 409


def test_weak_password_rejected(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/register",
        json=_register_payload(password="weak"),
    )
    assert resp.status_code == 422

    resp_no_digits = client.post(
        "/api/v1/auth/register",
        json=_register_payload(password="OnlyLettersHere"),
    )
    assert resp_no_digits.status_code == 422


def test_invalid_login_rejected(client: TestClient) -> None:
    client.post("/api/v1/auth/register", json=_register_payload())
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "student@university.edu", "password": "WrongPassword1"},
    )
    assert resp.status_code == 401


def test_refresh_token_rotation_and_logout_revocation(client: TestClient) -> None:
    reg = client.post("/api/v1/auth/register", json=_register_payload()).json()
    access = reg["access_token"]
    refresh = reg["refresh_token"]

    # Refresh issues new pair and revokes old refresh token
    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh},
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["access_token"] != access
    assert new_tokens["refresh_token"] != refresh

    # Replaying old refresh token must fail
    replay = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh},
    )
    assert replay.status_code == 401

    # Logout revokes current access and refresh tokens
    logout = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_tokens["refresh_token"]},
        headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
    )
    assert logout.status_code == 200

    # Revoked access token is rejected
    me_after = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
    )
    assert me_after.status_code == 401


def test_password_reset_flow_single_use(client: TestClient) -> None:
    client.post("/api/v1/auth/register", json=_register_payload())

    reset_req = client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "student@university.edu"},
    )
    assert reset_req.status_code == 200
    dev_token = reset_req.json()["dev_reset_token"]
    assert dev_token is not None

    confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": dev_token, "new_password": "NewPassword99"},
    )
    assert confirm.status_code == 200

    # Old password fails, new password succeeds
    old_login = client.post(
        "/api/v1/auth/login",
        json={"email": "student@university.edu", "password": "StudyGap123"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": "student@university.edu", "password": "NewPassword99"},
    )
    assert new_login.status_code == 200

    # Reusing the same reset token fails
    reuse = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": dev_token, "new_password": "AnotherPass123"},
    )
    assert reuse.status_code == 400
