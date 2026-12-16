import hashlib
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, status

ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".txt", ".md"}
ALLOWED_DOC_TYPES = {"notes", "ppt", "syllabus", "study_material", "past_paper"}


@dataclass(frozen=True)
class ValidatedUpload:
    """Validated file metadata and normalized payload ready for private storage."""

    original_filename: str
    extension: str
    mime_type: str
    doc_type: str
    file_size_bytes: int
    sha256_hash: str
    content: bytes


def sanitize_filename(filename: str | None) -> str:
    """Strip directory components and unsafe characters from uploaded filenames."""
    base = Path(filename or "uploaded_document").name
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_", ".", " ") else "_" for ch in base)
    return cleaned.strip()[:200] or "uploaded_document"


def infer_doc_type(extension: str, requested_doc_type: str | None) -> str:
    """Normalize or infer document type from extension."""
    if requested_doc_type:
        normalized = requested_doc_type.strip().lower()
        if normalized not in ALLOWED_DOC_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unsupported doc_type '{requested_doc_type}'. Allowed: {sorted(ALLOWED_DOC_TYPES)}",
            )
        return normalized
    if extension == ".pptx":
        return "ppt"
    if extension in (".txt", ".md"):
        return "syllabus"
    return "notes"


def _validate_pdf_bytes(content: bytes) -> str:
    header = content[:1024].lstrip()
    if not header.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match a valid PDF header (%PDF-).",
        )
    return "application/pdf"


def _validate_pptx_bytes(content: bytes) -> str:
    if not content.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match a valid PPTX (ZIP/OOXML) signature.",
        )
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
            if "[Content_Types].xml" not in names or not any(
                name.startswith("ppt/") for name in names
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Uploaded archive is not a valid PowerPoint (.pptx) presentation.",
                )
    except zipfile.BadZipFile:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PPTX file is corrupted or unreadable.",
        )
    return "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _validate_text_bytes(content: bytes, extension: str) -> str:
    if b"\x00" in content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Text/syllabus file contains binary null bytes and was rejected.",
        )
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        try:
            content.decode("latin-1")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Syllabus text file is not valid UTF-8 or Latin-1 text.",
            )
    return "text/markdown" if extension == ".md" else "text/plain"


def validate_upload_bytes(
    filename: str | None,
    content: bytes,
    max_upload_size_mb: int,
    requested_doc_type: str | None = None,
) -> ValidatedUpload:
    """Validate file extension, size, non-emptiness, and magic bytes."""
    clean_name = sanitize_filename(filename)
    ext = Path(clean_name).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{ext or 'unknown'}'. Supported formats: PDF, PPTX, TXT, MD.",
        )

    size_bytes = len(content)
    if size_bytes == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    max_bytes = max_upload_size_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {max_upload_size_mb} MB.",
        )

    if ext == ".pdf":
        mime_type = _validate_pdf_bytes(content)
    elif ext == ".pptx":
        mime_type = _validate_pptx_bytes(content)
    else:
        mime_type = _validate_text_bytes(content, ext)

    doc_type = infer_doc_type(ext, requested_doc_type)
    digest = hashlib.sha256(content).hexdigest()

    return ValidatedUpload(
        original_filename=clean_name,
        extension=ext,
        mime_type=mime_type,
        doc_type=doc_type,
        file_size_bytes=size_bytes,
        sha256_hash=digest,
        content=content,
    )
