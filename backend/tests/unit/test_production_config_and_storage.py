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


def test_supabase_pooler_url_preserves_suffix_encoded_password_and_sslmode() -> None:
    from pathlib import Path
    from alembic.config import Config
    from sqlalchemy import create_engine, engine_from_config, pool

    pooler_url = (
        '"postgresql://postgres.mzbxrxlohioapnjayrfg:my%40pass%231%25'
        '@aws-0-eu-west-1.pooler.supabase.com:5432/postgres"'
    )
    s = Settings(database_url=pooler_url, jwt_secret_key="c" * 32)

    eng = create_engine(s.database_url, pool_pre_ping=True)
    _, ckwargs = eng.dialect.create_connect_args(eng.url)
    assert eng.url.drivername == "postgresql+psycopg"
    assert ckwargs["user"] == "postgres.mzbxrxlohioapnjayrfg"
    assert ckwargs["password"] == "my@pass#1%"
    assert ckwargs["host"] == "aws-0-eu-west-1.pooler.supabase.com"
    assert ckwargs["port"] == 5432
    assert ckwargs["dbname"] == "postgres"
    assert ckwargs["sslmode"] == "require"

    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", s.database_url.replace("%", "%%"))
    alembic_eng = engine_from_config(
        cfg.get_section(cfg.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    _, alembic_ckwargs = alembic_eng.dialect.create_connect_args(alembic_eng.url)
    assert alembic_ckwargs["user"] == "postgres.mzbxrxlohioapnjayrfg"
    assert alembic_ckwargs["password"] == "my@pass#1%"
    assert alembic_ckwargs["sslmode"] == "require"


def test_safe_db_diagnostics_never_exposes_password(caplog) -> None:
    import logging
    from app.db.session import get_safe_db_diagnostics, log_safe_db_diagnostics

    secret_pw = "SuperSecret%40Pass123"
    url = (
        f"postgresql+psycopg://postgres.mzbxrxlohioapnjayrfg:{secret_pw}"
        "@aws-0-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
    )
    info = get_safe_db_diagnostics(url)
    assert info == {
        "driver": "postgresql+psycopg",
        "host": "aws-0-eu-west-1.pooler.supabase.com",
        "port": 5432,
        "username": "postgres.mzbxrxlohioapnjayrfg",
        "database": "postgres",
        "sslmode": "require",
    }
    assert "password" not in info

    with caplog.at_level(logging.INFO):
        log_safe_db_diagnostics(url, source="test")
        log_safe_db_diagnostics(
            "postgresql+psycopg://postgres:othersecret@aws-0-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require",
            source="test-warn",
        )

    assert "SuperSecret" not in caplog.text
    assert "othersecret" not in caplog.text
    assert "postgres.mzbxrxlohioapnjayrfg" in caplog.text
    assert "missing '.<project-ref>' suffix" in caplog.text



def test_production_excludes_localhost_from_default_cors() -> None:
    s = Settings(
        _env_file=None,
        app_env="production",
        jwt_secret_key="prod-secret-key-at-least-32-characters-long",
        storage_backend="local",
    )
    assert "https://study-gap-analyser.vercel.app" in s.cors_origins
    assert not any("localhost" in o or "127.0.0.1" in o for o in s.cors_origins)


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
