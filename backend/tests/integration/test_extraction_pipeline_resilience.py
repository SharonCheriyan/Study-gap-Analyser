import io
import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from app.core.config import get_settings
from app.services.llm.client import LLMClient

ORIG_LLM_INIT = LLMClient.__init__


def _register_and_get_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123",
            "full_name": "Pipeline Tester",
        },
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _build_multi_slide_pptx(slide_count: int = 16) -> bytes:
    prs = Presentation()
    for idx in range(slide_count):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"Cloud Virtualization Module {idx + 1}"
        slide.placeholders[1].text = (
            f"Hypervisor architecture slide {idx + 1} covers VM isolation, memory virtualization, "
            f"and hardware abstraction details for segment {idx + 1}."
        )
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_duplicate_upload_prevented_and_reprocess_preserves_concepts(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _register_and_get_headers(client, "dup_guard@uni.edu")
    pptx_bytes = _build_multi_slide_pptx(22)

    phase = {"mode": "partial_fail_batch2"}

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "batchEmbedContents" in url:
            body = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json={"embeddings": [{"values": [0.1] * 8} for _ in body.get("requests", [])]},
            )

        body = json.loads(request.content.decode("utf-8"))
        user_text = body["contents"][0]["parts"][0]["text"]
        is_batch_1 = "Segment Batch: 1 of" in user_text

        if phase["mode"] == "all_fail":
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "{malformed json"}]}}]},
            )
        if phase["mode"] == "partial_fail_batch2" and not is_batch_1:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "truncated {"}]}}]},
            )

        if is_batch_1:
            payload = {
                "concepts": [
                    {
                        "name": "Hardware Abstraction",
                        "topic_name": "Cloud Virtualization Module 1",
                        "description": "Abstraction of physical server hardware.",
                        "definitions": ["Decouples OS from hardware."],
                        "formulas": [],
                        "examples": [],
                        "difficulty_level": 2,
                        "source_page_ref": "Slide 1",
                        "source_excerpt": "Hypervisor architecture slide 1 covers VM isolation",
                        "learning_objectives": [],
                        "prerequisite_concepts": [],
                        "related_concepts": [],
                    }
                ],
                "prerequisite_relationships": [],
            }
        else:
            payload = {
                "concepts": [
                    {
                        "name": "Memory Virtualization",
                        "topic_name": "Cloud Virtualization Module 19",
                        "description": "Maps guest virtual pages to host physical frames.",
                        "definitions": ["Two-level address translation."],
                        "formulas": [],
                        "examples": [],
                        "difficulty_level": 3,
                        "source_page_ref": "Slide 19",
                        "source_excerpt": "memory virtualization, and hardware abstraction details for segment 19",
                        "learning_objectives": [],
                        "prerequisite_concepts": ["Hardware Abstraction"],
                        "related_concepts": [],
                    }
                ],
                "prerequisite_relationships": [],
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    transport = httpx.MockTransport(_mock_handler)
    monkeypatch.setenv("LLM_API_KEY", "test-api-key")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    get_settings.cache_clear()

    def _patched_init(self, settings=None, http_client=None):
        ORIG_LLM_INIT(self, settings=settings, http_client=httpx.Client(transport=transport))

    monkeypatch.setattr(LLMClient, "__init__", _patched_init)

    try:
        # 1) Initial upload -> Batch 1 succeeds, Batch 2 fails -> partial with 1 concept saved
        up1 = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={
                "file": (
                    "cloud_unit2.pptx",
                    pptx_bytes,
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                )
            },
            data={"subject": "Cloud Computing"},
        )
        assert up1.status_code == 201
        doc_id = up1.json()["id"]

        ext1 = client.get(f"/api/v1/documents/{doc_id}/extracted", headers=headers).json()
        assert ext1["document"]["processing_status"] == "partial"
        assert ext1["document"]["concept_count"] == 1
        assert ext1["batch_summary"]["completed_batches"] == 1
        assert ext1["batch_summary"]["failed_batches"] == 1

        # 2) Identical re-upload -> returns existing doc without creating duplicate row
        up_dup = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={
                "file": (
                    "cloud_unit2_copy.pptx",
                    pptx_bytes,
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                )
            },
            data={"subject": "Cloud Computing"},
        )
        assert up_dup.status_code == 201
        assert up_dup.json()["id"] == doc_id
        assert up_dup.json()["duplicate_detected"] is True
        assert len(client.get("/api/v1/documents", headers=headers).json()) == 1

        # 3) Retry failed batches only -> Batch 2 succeeds and merges without duplicating Batch 1
        phase["mode"] = "all_ok"
        retry = client.post(
            f"/api/v1/documents/{doc_id}/reprocess",
            headers=headers,
            params={"retry_failed_only": "true"},
        )
        assert retry.status_code == 200
        ext2 = client.get(f"/api/v1/documents/{doc_id}/extracted", headers=headers).json()
        assert ext2["document"]["processing_status"] == "completed"
        assert [c["name"] for c in ext2["concepts"]] == [
            "Hardware Abstraction",
            "Memory Virtualization",
        ]
        assert ext2["batch_summary"]["completed_batches"] == 2
        assert ext2["batch_summary"]["failed_batches"] == 0
        mem_concept = ext2["concepts"][1]
        assert len(mem_concept["prerequisite_concept_ids"]) == 1

        # 4) If a subsequent full reprocess fails completely, existing 2 concepts are preserved
        phase["mode"] = "all_fail"
        reproc_fail = client.post(f"/api/v1/documents/{doc_id}/reprocess", headers=headers)
        assert reproc_fail.status_code == 200
        ext3 = client.get(f"/api/v1/documents/{doc_id}/extracted", headers=headers).json()
        assert ext3["document"]["concept_count"] == 2
        assert "Preserved 2 existing concept(s)" in (ext3["document"]["processing_error"] or "")

        # 5) Manual concept creation validates missing prerequisite_concept_ids
        bad_concept = client.post(
            "/api/v1/concepts",
            headers=headers,
            json={
                "source_document_id": doc_id,
                "name": "Invalid Prereq Test",
                "description": "Concept referencing non-existent prerequisite UUID.",
                "prerequisite_concept_ids": [str(uuid.uuid4())],
            },
        )
        assert bad_concept.status_code == 400
    finally:
        get_settings.cache_clear()
