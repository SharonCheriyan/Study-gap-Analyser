import uuid

import httpx
import pytest

from app.core.config import Settings
from app.services.documents.storage import DocumentStorage


def test_settings_normalizes_database_url_and_cors_formats() -> None:
    s1 = Settings(
        database_url="postgres://user:pass@db.supabase.co:5432/postgres?sslmode=require",
        cors_origins="https://app.vercel.app/, https://custom.edu",
        jwt_secret_key="a" * 32,
    )
    assert s1.database_url == "postgresql+psycopg://user:pass@db.supabase.co:5432/postgres?sslmode=require"
    assert s1.cors_origins == ["https://app.vercel.app", "https://custom.edu"]

    s2 = Settings(
        database_url="postgresql://user:pass@host:5432/db",
        cors_origins='["https://one.vercel.app/"]',
        jwt_secret_key="b" * 32,
    )
    assert s2.database_url == "postgresql+psycopg://user:pass@host:5432/db"
    assert s2.cors_origins == ["https://one.vercel.app"]


def test_production_rejects_insecure_jwt_secret_and_missing_supabase_keys() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            app_env="production",
            jwt_secret_key="dev-only-insecure-secret-change-before-production-32chars",
        )

    with pytest.raises(ValueError, match="SUPABASE_URL"):
        Settings(
            app_env="production",
            jwt_secret_key="prod-secret-key-at-least-32-characters-long",
            storage_backend="supabase",
            supabase_url="",
            supabase_service_role_key="",
        )


def test_supabase_storage_save_open_local_copy_and_delete() -> None:
    objects: dict[str, bytes] = {}
    seen_auth: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("authorization", ""))
        path = request.url.path
        if request.method == "POST":
            key = path.split("/storage/v1/object/studygap-documents/", 1)[1]
            objects[key] = request.content
            return httpx.Response(200, json={"Key": f"studygap-documents/{key}"})
        if request.method == "GET":
            key = path.split("/storage/v1/object/authenticated/studygap-documents/", 1)[1]
            if key not in objects:
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(200, content=objects[key])
        if request.method == "DELETE":
            key = path.split("/storage/v1/object/studygap-documents/", 1)[1]
            objects.pop(key, None)
            return httpx.Response(200, json={"message": "Deleted"})
        return httpx.Response(405)

    storage = DocumentStorage(
        backend="supabase",
        supabase_url="https://demo.supabase.co",
        supabase_service_role_key="service-role-secret",
        supabase_bucket="studygap-documents",
        http_client=httpx.Client(transport=httpx.MockTransport(_handler)),
    )

    uid = uuid.uuid4()
    key = storage.save_bytes(uid, ".pdf", b"%PDF-1.4\nhello")
    assert key.startswith(f"{uid}/")
    assert key.endswith(".pdf")
    assert len(objects) == 1

    with storage.open_local_copy(key) as tmp_path:
        assert tmp_path.exists()
        assert tmp_path.read_bytes() == b"%PDF-1.4\nhello"
    # Temporary file must be removed after extraction context exits
    assert not tmp_path.exists()

    with pytest.raises(ValueError, match="traversal"):
        storage.delete_file("../etc/passwd")

    storage.delete_file(key)
    assert len(objects) == 0
    assert all(a == "Bearer service-role-secret" for a in seen_auth)
