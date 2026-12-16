import json

import fitz
import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.llm.client import LLMClient

ORIG_LLM_INIT = LLMClient.__init__


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123", "full_name": "Roadmap Tester"},
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_question(
    client: TestClient,
    headers: dict[str, str],
    concept_id: str,
    prompt: str,
    answer: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {
        "questions": [
            {
                "question_type": "mcq",
                "bloom_level": 2,
                "difficulty": 2,
                "prompt_text": prompt,
                "options": [answer, "Distractor 1", "Distractor 2"],
                "correct_answer": answer,
                "numeric_tolerance": None,
                "explanation": f"Explanation for {answer}.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            }
        ]
    }
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    get_settings.cache_clear()
    monkeypatch.setattr(
        LLMClient,
        "__init__",
        lambda self, settings=None, http_client=None: ORIG_LLM_INIT(
            self,
            settings=settings,
            http_client=httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(
                        200,
                        json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
                    )
                )
            ),
        ),
    )
    res = client.post(
        "/api/v1/questions/generate",
        headers=headers,
        json={"concept_ids": [concept_id], "questions_per_concept": 1, "question_types": ["mcq"]},
    )
    assert res.status_code == 201
    assert res.json()["passed_count"] == 1


def test_prerequisite_first_roadmap_and_full_dashboard_analytics(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers_a = _auth_headers(client, "road_a@uni.edu")
    headers_b = _auth_headers(client, "road_b@uni.edu")

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Unit 1: Calculus to Backpropagation", fontsize=18)
    page.insert_text(
        (72, 110),
        "Derivatives lead to Chain Rule which powers Backpropagation in neural networks.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    doc_id = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("ml.pdf", pdf_bytes, "application/pdf")},
        data={"subject": "Machine Learning"},
    ).json()["id"]

    c_deriv = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc_id,
            "subject": "Machine Learning",
            "name": "Derivatives",
            "description": "Derivatives measure rate of change.",
            "difficulty_level": 1,
        },
    ).json()
    c_chain = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc_id,
            "subject": "Machine Learning",
            "name": "Chain Rule",
            "description": "Chain rule differentiates composite functions.",
            "difficulty_level": 2,
        },
    ).json()
    c_bp = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc_id,
            "subject": "Machine Learning",
            "name": "Backpropagation",
            "description": "Backpropagation computes neural network gradients.",
            "difficulty_level": 3,
        },
    ).json()

    # Chain: Derivatives -> Chain Rule -> Backpropagation
    client.post(
        "/api/v1/graph/relationships",
        headers=headers_a,
        json={
            "source_concept_id": c_deriv["id"],
            "target_concept_id": c_chain["id"],
            "relation_type": "prerequisite",
        },
    )
    client.post(
        "/api/v1/graph/relationships",
        headers=headers_a,
        json={
            "source_concept_id": c_chain["id"],
            "target_concept_id": c_bp["id"],
            "relation_type": "prerequisite",
        },
    )

    _seed_question(client, headers_a, c_chain["id"], "What does the chain rule compute?", "Composite derivatives", monkeypatch)
    _seed_question(client, headers_a, c_bp["id"], "How does backpropagation compute layer gradients?", "Via chain rule", monkeypatch)

    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    # Take an assessment and miss Backpropagation + Chain Rule
    a1 = client.post(
        "/api/v1/assessments",
        headers=headers_a,
        json={"mode": "adaptive", "target_concept_ids": [c_bp["id"]]},
    ).json()
    q_bp = client.get(f"/api/v1/assessments/{a1['id']}/next-question", headers=headers_a).json()["question"]
    client.post(
        f"/api/v1/assessments/{a1['id']}/responses",
        headers=headers_a,
        json={"question_id": q_bp["id"], "answer": "Distractor 1"},
    )
    q_chain = client.get(f"/api/v1/assessments/{a1['id']}/next-question", headers=headers_a).json()["question"]
    client.post(
        f"/api/v1/assessments/{a1['id']}/responses",
        headers=headers_a,
        json={"question_id": q_chain["id"], "answer": "Distractor 2"},
    )
    client.post(f"/api/v1/assessments/{a1['id']}/complete", headers=headers_a)

    # Fetch roadmap -> must sequence prerequisites BEFORE Backpropagation!
    roadmap = client.get("/api/v1/roadmap", headers=headers_a).json()
    assert roadmap["total_items"] == 3
    ranks = {item["concept_name"]: item["priority_rank"] for item in roadmap["items"]}
    assert ranks["Derivatives"] < ranks["Chain Rule"] < ranks["Backpropagation"]

    chain_item = next(i for i in roadmap["items"] if i["concept_name"] == "Chain Rule")
    assert chain_item["is_prerequisite"] is True
    assert len(chain_item["suggested_questions"]) == 1
    assert chain_item["estimated_study_minutes"] > 0

    # Mark Chain Rule in_progress and launch reassessment
    upd = client.patch(
        f"/api/v1/roadmap/items/{chain_item['id']}",
        headers=headers_a,
        json={"status": "in_progress"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "in_progress"

    reassess = client.post(
        f"/api/v1/roadmap/items/{chain_item['id']}/reassess",
        headers=headers_a,
    )
    assert reassess.status_code == 201
    assert reassess.json()["mode"] == "reassessment"

    # Regenerate increments version
    regen = client.post("/api/v1/roadmap/regenerate", headers=headers_a).json()
    assert regen["roadmap_version"] > roadmap["roadmap_version"]

    # Dashboard summary contains rich Phase 7 analytics
    dash = client.get("/api/v1/dashboard/summary", headers=headers_a).json()
    assert dash["overall_mastery"] is not None
    assert len(dash["subject_mastery"]) == 1
    assert dash["subject_mastery"][0]["subject"] == "Machine Learning"
    assert len(dash["weak_concepts"]) >= 1
    assert len(dash["recent_assessments"]) >= 1
    assert len(dash["upcoming_revisions"]) >= 1
    assert len(dash["mastery_progress"]) >= 2

    # Student B isolation
    assert client.get("/api/v1/roadmap", headers=headers_b).json()["total_items"] == 0
    assert (
        client.patch(
            f"/api/v1/roadmap/items/{chain_item['id']}",
            headers=headers_b,
            json={"status": "completed"},
        ).status_code
        == 404
    )

    get_settings.cache_clear()
