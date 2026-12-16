import io
import json
from pathlib import Path

import fitz
import httpx
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from app.core.config import get_settings
from app.services.llm.client import LLMClient


def _register_and_get_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123",
            "full_name": "Student Tester",
        },
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _build_pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Chapter 1: Gradient Descent", fontsize=18)
    page.insert_text(
        (72, 110),
        "Gradient descent minimizes a differentiable loss function by stepping opposite the gradient.\n"
        "Update rule: theta = theta - alpha * grad L(theta).",
        fontsize=11,
    )
    data = doc.tobytes()
    doc.close()
    return data


def _build_pptx_bytes() -> bytes:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Neural Network Layers"
    slide.placeholders[1].text = "Activation functions introduce non-linearity."
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_pdf_upload_extraction_dashboard_and_isolation(
    client: TestClient, storage_dir: Path
) -> None:
    headers_a = _register_and_get_headers(client, "alice@uni.edu")
    headers_b = _register_and_get_headers(client, "bob@uni.edu")

    pdf_bytes = _build_pdf_bytes()
    upload = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("gradient_notes.pdf", pdf_bytes, "application/pdf")},
        data={"subject": "Machine Learning", "doc_type": "notes"},
    )
    assert upload.status_code == 201
    doc_id = upload.json()["id"]

    # Background task completed synchronously in TestClient; verify status & persisted data
    listing = client.get("/api/v1/documents", headers=headers_a)
    assert listing.status_code == 200
    assert len(listing.json()) == 1
    doc_summary = listing.json()[0]
    assert doc_summary["processing_status"] == "partial"  # No LLM_API_KEY configured
    assert doc_summary["ai_concept_status"] == "skipped_no_api_key"
    assert doc_summary["topic_count"] >= 1
    assert doc_summary["page_count"] == 1

    # Verify extracted structure & chunks
    extracted = client.get(f"/api/v1/documents/{doc_id}/extracted", headers=headers_a)
    assert extracted.status_code == 200
    body = extracted.json()
    assert any("Gradient Descent" in t["name"] for t in body["topics"])
    assert len(body["chunks"]) >= 1
    assert "differentiable loss function" in body["chunks"][0]["content"]

    # Dashboard reflects real document & topic counts without fake mastery
    dash_a = client.get("/api/v1/dashboard/summary", headers=headers_a).json()
    assert dash_a["uploaded_documents_count"] == 1
    assert dash_a["processed_documents_count"] == 1
    assert dash_a["extracted_topics_count"] >= 1
    assert dash_a["overall_mastery"] is None
    assert dash_a["confirmed_root_causes_count"] == 0

    # Student B isolation check
    assert client.get("/api/v1/documents", headers=headers_b).json() == []
    assert client.get(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/documents/{doc_id}/extracted", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 404

    # Delete removes DB rows and file from disk
    stored_files_before = list(storage_dir.rglob("*.pdf"))
    assert len(stored_files_before) == 1

    deleted = client.delete(f"/api/v1/documents/{doc_id}", headers=headers_a)
    assert deleted.status_code == 200
    assert client.get("/api/v1/documents", headers=headers_a).json() == []
    assert list(storage_dir.rglob("*.pdf")) == []


def test_upload_with_llm_concept_extraction_and_pptx(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _register_and_get_headers(client, "llm_student@uni.edu")

    fake_response = {
        "concepts": [
            {
                "name": "Gradient Descent",
                "topic_name": "Chapter 1: Gradient Descent",
                "subtopic": "Optimization",
                "description": "Iterative first-order optimization algorithm.",
                "definitions": ["Steps opposite the gradient of the loss function."],
                "formulas": ["theta = theta - alpha * grad L(theta)"],
                "examples": [],
                "difficulty_level": 2,
                "source_page_ref": "Page 1",
                "source_excerpt": "Gradient descent minimizes a differentiable loss function",
                "learning_objectives": [
                    {
                        "objective_text": "Explain how the learning rate scales gradient updates.",
                        "bloom_level": 2,
                        "source_reference": "Page 1",
                    }
                ],
                "related_concepts": [],
            }
        ],
        "prerequisite_relationships": [],
    }
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(fake_response)}]}}
                ]
            },
        )
    )

    monkeypatch.setenv("LLM_API_KEY", "test-api-key")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    get_settings.cache_clear()

    orig_init = LLMClient.__init__

    def _patched_init(self, settings=None, http_client=None):
        orig_init(self, settings=settings, http_client=httpx.Client(transport=transport))

    monkeypatch.setattr(LLMClient, "__init__", _patched_init)

    upload = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("ml_notes.pdf", _build_pdf_bytes(), "application/pdf")},
        data={"subject": "ML"},
    )
    assert upload.status_code == 201
    doc_id = upload.json()["id"]

    status_resp = client.get(f"/api/v1/documents/{doc_id}", headers=headers).json()
    assert status_resp["processing_status"] == "completed"
    assert status_resp["concept_count"] == 1

    extracted = client.get(f"/api/v1/documents/{doc_id}/extracted", headers=headers).json()
    assert extracted["concepts"][0]["name"] == "Gradient Descent"
    assert extracted["concepts"][0]["formulas_json"] == ["theta = theta - alpha * grad L(theta)"]
    assert len(extracted["concepts"][0]["learning_objectives"]) == 1

    # Also test PPTX upload
    pptx_resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "slides.pptx",
                _build_pptx_bytes(),
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
        },
    )
    assert pptx_resp.status_code == 201
    pptx_id = pptx_resp.json()["id"]
    pptx_data = client.get(f"/api/v1/documents/{pptx_id}/extracted", headers=headers).json()
    assert pptx_data["document"]["doc_type"] == "ppt"
    assert any("Neural Network Layers" in t["name"] for t in pptx_data["topics"])

    get_settings.cache_clear()


def test_invalid_files_and_corrupt_pdf_reporting(client: TestClient) -> None:
    headers = _register_and_get_headers(client, "invalid@uni.edu")

    # Unsupported extension
    bad_ext = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("malware.exe", b"MZ123", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    # Spoofed PDF magic bytes
    spoof_pdf = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("fake.pdf", b"Not a real PDF file", "application/pdf")},
    )
    assert spoof_pdf.status_code == 400

    # Empty file
    empty_txt = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert empty_txt.status_code == 400

    # Valid PDF header but corrupted internal structure -> fails cleanly during processing
    corrupt_pdf = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("corrupt.pdf", b"%PDF-1.4\n%%EOFcorrupted", "application/pdf")},
    )
    assert corrupt_pdf.status_code == 201
    doc_id = corrupt_pdf.json()["id"]
    status_resp = client.get(f"/api/v1/documents/{doc_id}", headers=headers).json()
    assert status_resp["processing_status"] == "failed"
    assert status_resp["processing_error"] is not None
