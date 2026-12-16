import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.llm.client import LLMClient

ORIG_LLM_INIT = LLMClient.__init__
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _register_and_get_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123",
            "full_name": "Feature Tester",
        },
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_fixtures_semantic_search_tfidf_and_isolation(client: TestClient) -> None:
    headers_a = _register_and_get_headers(client, "search_a@uni.edu")
    headers_b = _register_and_get_headers(client, "search_b@uni.edu")

    pdf_path = FIXTURES_DIR / "cs301_calculus_backprop_notes.pdf"
    pptx_path = FIXTURES_DIR / "cs301_neural_networks_slides.pptx"
    md_path = FIXTURES_DIR / "cs301_course_syllabus.md"

    for fname, fpath, mime in [
        ("cs301_calculus_backprop_notes.pdf", pdf_path, "application/pdf"),
        (
            "cs301_neural_networks_slides.pptx",
            pptx_path,
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ),
        ("cs301_course_syllabus.md", md_path, "text/markdown"),
    ]:
        up = client.post(
            "/api/v1/documents/upload",
            headers=headers_a,
            files={"file": (fname, fpath.read_bytes(), mime)},
            data={"subject": "CS301"},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]
        status_resp = client.get(f"/api/v1/documents/{doc_id}", headers=headers_a)
        assert status_resp.status_code == 200
        assert status_resp.json()["processing_status"] in ("completed", "partial")

    # Search with TF-IDF fallback (no LLM key configured)
    search_resp = client.get(
        "/api/v1/documents/search",
        headers=headers_a,
        params={"q": "vanishing gradients sigmoid", "limit": 5},
    )
    assert search_resp.status_code == 200
    hits = search_resp.json()
    assert len(hits) >= 1
    assert hits[0]["search_mode"] == "tfidf"
    assert "sigmoid" in hits[0]["content"].lower() or "vanishing" in hits[0]["content"].lower()

    # Cross-student isolation: Student B sees no hits
    other_resp = client.get(
        "/api/v1/documents/search",
        headers=headers_b,
        params={"q": "vanishing gradients sigmoid"},
    )
    assert other_resp.status_code == 200
    assert other_resp.json() == []


def test_vector_embeddings_search_and_topic_curation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers_a = _register_and_get_headers(client, "vector_a@uni.edu")
    headers_b = _register_and_get_headers(client, "vector_b@uni.edu")

    fake_concepts = {
        "concepts": [
            {
                "name": "Chain Rule",
                "topic_name": "Lecture 1: Chain Rule and Partial Derivatives",
                "subtopic": "Multivariable Calculus",
                "description": "Derivative of composite functions.",
                "definitions": ["dL/dw = (df/dg)*(dg/dw)"],
                "formulas": ["dL/dw = df/dg * dg/dw"],
                "examples": [],
                "difficulty_level": 2,
                "source_page_ref": "Page 1",
                "source_excerpt": "For composite function L(w) = f(g(w))",
                "learning_objectives": [],
                "related_concepts": [],
            }
        ],
        "prerequisite_relationships": [],
    }

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "batchEmbedContents" in url:
            body = json.loads(request.content.decode("utf-8"))
            embeddings = []
            for req_item in body.get("requests", []):
                text = req_item["content"]["parts"][0]["text"].lower()
                if "vanishing" in text or "sigmoid" in text:
                    embeddings.append({"values": [0.95, 0.05, 0.0, 0.0]})
                else:
                    embeddings.append({"values": [0.05, 0.95, 0.0, 0.0]})
            return httpx.Response(200, json={"embeddings": embeddings})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(fake_concepts)}]}}
                ]
            },
        )

    transport = httpx.MockTransport(_mock_handler)
    monkeypatch.setenv("LLM_API_KEY", "test-api-key")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    get_settings.cache_clear()

    def _patched_init(self, settings=None, http_client=None):
        ORIG_LLM_INIT(self, settings=settings, http_client=httpx.Client(transport=transport))

    monkeypatch.setattr(LLMClient, "__init__", _patched_init)

    try:
        pdf_bytes = (FIXTURES_DIR / "cs301_calculus_backprop_notes.pdf").read_bytes()
        up = client.post(
            "/api/v1/documents/upload",
            headers=headers_a,
            files={"file": ("cs301_calculus_backprop_notes.pdf", pdf_bytes, "application/pdf")},
            data={"subject": "CS301"},
        )
        assert up.status_code == 201
        doc_id = up.json()["id"]

        # Vector semantic search hits stored embeddings
        search_resp = client.get(
            "/api/v1/documents/search",
            headers=headers_a,
            params={"q": "vanishing sigmoid", "limit": 3},
        )
        assert search_resp.status_code == 200
        hits = search_resp.json()
        assert len(hits) >= 1
        assert hits[0]["search_mode"] == "vector"
        assert hits[0]["similarity"] > 0.9

        # Topic curation: inspect extracted topics, verify one, rename it, test isolation, then delete
        extracted = client.get(f"/api/v1/documents/{doc_id}/extracted", headers=headers_a).json()
        assert len(extracted["topics"]) >= 1
        topic_id = extracted["topics"][0]["id"]

        patch_resp = client.patch(
            f"/api/v1/concepts/topics/{topic_id}",
            headers=headers_a,
            json={"name": "Verified Chain Rule Topic", "review_status": "verified"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["name"] == "Verified Chain Rule Topic"
        assert patch_resp.json()["review_status"] == "verified"

        # Student B cannot edit or delete Student A's topic
        assert (
            client.patch(
                f"/api/v1/concepts/topics/{topic_id}",
                headers=headers_b,
                json={"review_status": "rejected"},
            ).status_code
            == 404
        )
        assert client.delete(f"/api/v1/concepts/topics/{topic_id}", headers=headers_b).status_code == 404

        # Student A deletes the topic cleanly without breaking linked concepts
        del_resp = client.delete(f"/api/v1/concepts/topics/{topic_id}", headers=headers_a)
        assert del_resp.status_code == 200
        extracted_after = client.get(f"/api/v1/documents/{doc_id}/extracted", headers=headers_a).json()
        assert all(t["id"] != topic_id for t in extracted_after["topics"])
    finally:
        get_settings.cache_clear()


def test_coding_question_type_accepted_in_generation_request(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _register_and_get_headers(client, "coding_q@uni.edu")
    md_bytes = (FIXTURES_DIR / "cs301_course_syllabus.md").read_bytes()
    doc = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("cs301_course_syllabus.md", md_bytes, "text/markdown")},
        data={"subject": "CS301"},
    ).json()

    concept = client.post(
        "/api/v1/concepts",
        headers=headers,
        json={
            "source_document_id": doc["id"],
            "subject": "CS301",
            "name": "Gradient Descent Update",
            "description": "Python implementation of iterative gradient descent step.",
            "formulas_json": ["w = w - lr * grad"],
        },
    ).json()

    fake_batch = {
        "questions": [
            {
                "question_type": "coding",
                "bloom_level": 3,
                "difficulty": 2,
                "prompt_text": "Write a Python function `gd_step(w, grad, lr)` returning the Gradient Descent Update.",
                "options": [],
                "correct_answer": "def gd_step(w, grad, lr): return w - lr * grad",
                "explanation": "Gradient Descent Update subtracts lr * grad from w.",
                "rubric_criteria": [{"criterion": "Implements w - lr * grad", "points": 1.0}],
                "source_page_ref": "Section 2",
            }
        ]
    }
    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(fake_batch)}]}}]},
        )
    )
    monkeypatch.setenv("LLM_API_KEY", "test-api-key")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    get_settings.cache_clear()

    def _patched_init(self, settings=None, http_client=None):
        ORIG_LLM_INIT(self, settings=settings, http_client=httpx.Client(transport=transport))

    monkeypatch.setattr(LLMClient, "__init__", _patched_init)
    try:
        gen = client.post(
            "/api/v1/questions/generate",
            headers=headers,
            json={
                "concept_id": concept["id"],
                "count": 1,
                "question_types": ["coding"],
            },
        )
        assert gen.status_code == 201, gen.text
        body = gen.json()
        assert body["passed_count"] == 1
        assert body["questions"][0]["question_type"] == "coding"
    finally:
        get_settings.cache_clear()
