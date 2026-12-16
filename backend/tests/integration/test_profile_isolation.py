from fastapi.testclient import TestClient


def _register(client: TestClient, email: str, full_name: str) -> str:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123",
            "full_name": full_name,
            "university": "State University",
        },
    )
    assert resp.status_code == 201
    return resp.json()["access_token"]


def test_student_profile_crud_and_isolation(client: TestClient) -> None:
    token_a = _register(client, "alice@uni.edu", "Alice Smith")
    token_b = _register(client, "bob@uni.edu", "Bob Jones")

    # Unauthenticated request rejected
    assert client.get("/api/v1/profile").status_code == 401

    # Alice sees only Alice's profile
    prof_a = client.get(
        "/api/v1/profile",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert prof_a.status_code == 200
    assert prof_a.json()["email"] == "alice@uni.edu"
    assert prof_a.json()["full_name"] == "Alice Smith"

    # Alice updates her profile
    updated_a = client.patch(
        "/api/v1/profile",
        json={
            "degree_program": "M.S. Machine Learning",
            "semester_or_year": "Semester 2",
            "study_preferences": {"daily_goal_minutes": 45},
        },
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert updated_a.status_code == 200
    assert updated_a.json()["degree_program"] == "M.S. Machine Learning"
    assert updated_a.json()["study_preferences"]["daily_goal_minutes"] == 45

    # Bob's profile remains completely isolated and unchanged
    prof_b = client.get(
        "/api/v1/profile",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert prof_b.status_code == 200
    assert prof_b.json()["email"] == "bob@uni.edu"
    assert prof_b.json()["degree_program"] is None
    assert prof_b.json()["study_preferences"] == {}


def test_student_account_deletion_cascades_and_revokes_token(client: TestClient) -> None:
    token_a = _register(client, "delete_me@uni.edu", "Temp Student")

    delete_resp = client.request(
        "DELETE",
        "/api/v1/profile/data",
        json={"delete_account": True},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert delete_resp.status_code == 200

    # Token is immediately invalid after account deletion
    after = client.get(
        "/api/v1/profile",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert after.status_code == 401
