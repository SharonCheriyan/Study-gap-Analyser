import uuid
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.core.rate_limit import limiter
from app.services.documents.storage import DocumentStorage


def test_security_headers_present(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_storage_prevents_path_traversal(tmp_path: Path) -> None:
    storage = DocumentStorage(tmp_path)
    with pytest.raises(ValueError, match="traversal"):
        storage.read_path("../../etc/passwd")
    with pytest.raises(ValueError, match="traversal"):
        storage.delete_file(f"{uuid.uuid4()}/../../outside.txt")


def test_rate_limiter_enforces_429_when_enabled(client: TestClient) -> None:
    prev_enabled = limiter.enabled
    limiter.enabled = True
    try:
        statuses: list[int] = []
        for _ in range(18):
            r = client.post(
                "/api/v1/auth/login",
                json={"email": "nobody@uni.edu", "password": "WrongPassword1"},
            )
            statuses.append(r.status_code)
        assert 429 in statuses
    finally:
        limiter.enabled = prev_enabled
