import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import httpx

from app.core.config import Settings


class DocumentStorage:
    """Private document storage isolated per student user_id (local disk or Supabase Storage)."""

    def __init__(
        self,
        root_dir: Path | None = None,
        *,
        backend: str = "local",
        supabase_url: str = "",
        supabase_service_role_key: str = "",
        supabase_bucket: str = "studygap-documents",
        http_client: httpx.Client | None = None,
    ) -> None:
        self.backend = backend.strip().lower()
        self.root_dir = (root_dir or Path("./storage/documents")).resolve()
        if self.backend == "local":
            self.root_dir.mkdir(parents=True, exist_ok=True)
        self.supabase_url = supabase_url.strip().rstrip("/")
        self.supabase_service_role_key = supabase_service_role_key.strip()
        self.supabase_bucket = supabase_bucket.strip()
        self._http_client = http_client

    @classmethod
    def from_settings(cls, settings: Settings) -> "DocumentStorage":
        return cls(
            root_dir=settings.storage_root,
            backend=settings.storage_backend,
            supabase_url=settings.supabase_url,
            supabase_service_role_key=settings.supabase_service_role_key,
            supabase_bucket=settings.supabase_storage_bucket,
        )

    def _validate_storage_key(self, storage_key: str) -> str:
        normalized = storage_key.replace("\\", "/").strip()
        if not normalized or normalized.startswith("/") or ".." in normalized.split("/"):
            raise ValueError("Invalid storage key path traversal detected")
        return normalized

    def _resolve_key(self, storage_key: str) -> Path:
        cleaned = self._validate_storage_key(storage_key)
        target = (self.root_dir / cleaned).resolve()
        if self.root_dir not in target.parents and target != self.root_dir:
            raise ValueError("Invalid storage key path traversal detected")
        return target

    def _supabase_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        if not self.supabase_url or not self.supabase_service_role_key:
            raise RuntimeError("Supabase Storage is selected, but SUPABASE_URL or service key is missing.")
        headers = {
            "Authorization": f"Bearer {self.supabase_service_role_key}",
            "apikey": self.supabase_service_role_key,
        }
        if extra:
            headers.update(extra)
        return headers

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        if self._http_client is not None:
            return self._http_client.request(method, url, timeout=30.0, **kwargs)
        with httpx.Client(timeout=30.0) as client:
            return client.request(method, url, **kwargs)

    def save_bytes(self, user_id: uuid.UUID, extension: str, content: bytes) -> str:
        """Persist uploaded bytes under a randomized UUID key scoped to user_id."""
        safe_ext = extension if extension.startswith(".") else f".{extension}"
        storage_key = f"{user_id}/{uuid.uuid4()}{safe_ext}"
        cleaned_key = self._validate_storage_key(storage_key)

        if self.backend == "supabase":
            url = f"{self.supabase_url}/storage/v1/object/{self.supabase_bucket}/{cleaned_key}"
            resp = self._request(
                "POST",
                url,
                headers=self._supabase_headers(
                    {
                        "Content-Type": "application/octet-stream",
                        "x-upsert": "false",
                    }
                ),
                content=content,
            )
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Supabase Storage upload failed (HTTP {resp.status_code}): {resp.text[:200]}"
                )
            return cleaned_key

        target = self._resolve_key(cleaned_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return cleaned_key

    def read_path(self, storage_key: str) -> Path:
        """Return safe absolute local path for an existing stored file (local backend only)."""
        return self._resolve_key(storage_key)

    def read_bytes(self, storage_key: str) -> bytes:
        """Read raw bytes from local disk or private Supabase Storage object."""
        cleaned = self._validate_storage_key(storage_key)
        if self.backend == "supabase":
            url = f"{self.supabase_url}/storage/v1/object/authenticated/{self.supabase_bucket}/{cleaned}"
            resp = self._request("GET", url, headers=self._supabase_headers())
            if resp.status_code >= 400:
                raise FileNotFoundError(
                    f"Could not read object from Supabase Storage (HTTP {resp.status_code})."
                )
            return resp.content
        return self._resolve_key(cleaned).read_bytes()

    @contextmanager
    def open_local_copy(self, storage_key: str) -> Iterator[Path]:
        """Yield a local filesystem Path for extraction, cleaning up temporary downloads."""
        cleaned = self._validate_storage_key(storage_key)
        if self.backend != "supabase":
            yield self._resolve_key(cleaned)
            return

        data = self.read_bytes(cleaned)
        suffix = Path(cleaned).suffix
        tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        tmp_path = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.close()
            yield tmp_path
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    def delete_file(self, storage_key: str) -> None:
        """Delete a stored file if it exists without raising if already removed."""
        cleaned = self._validate_storage_key(storage_key)
        if self.backend == "supabase":
            url = f"{self.supabase_url}/storage/v1/object/{self.supabase_bucket}/{cleaned}"
            resp = self._request("DELETE", url, headers=self._supabase_headers())
            if resp.status_code >= 400 and resp.status_code != 404:
                raise RuntimeError(
                    f"Supabase Storage delete failed (HTTP {resp.status_code}): {resp.text[:200]}"
                )
            return

        target = self._resolve_key(cleaned)
        if target.exists() and target.is_file():
            target.unlink()
