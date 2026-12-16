import json

import fitz
import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.llm.client import LLMClient


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123", "full_name": "Assessment Tester"},
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_adaptive_assessment_prerequisite_drilldown_and_isolation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers_a = _auth_headers(client, "assess_a@uni.edu")
    headers_b = _auth_headers(client, "assess_b@uni.edu")

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Chain Rule and Backpropagation", fontsize=18)
    page.insert_text(
        (72, 110),
        "Chain rule computes composite derivatives f'(g(x))*g'(x). "
        "Backpropagation applies the chain rule to train neural networks.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    doc_id = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("dl.pdf", pdf_bytes, "application/pdf")},
        data={"subject": "Deep Learning"},
    ).json()["id"]

    c_chain = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc_id,
            "subject": "Deep Learning",
            "name": "Chain Rule",
            "description": "Composite derivative rule f'(g(x))*g'(x).",
            "difficulty_level": 2,
        },
    ).json()

    c_backprop = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc_id,
            "subject": "Deep Learning",
            "name": "Backpropagation",
            "description": "Neural network gradient algorithm using the chain rule.",
            "difficulty_level": 3,
        },
    ).json()

    # Prerequisite edge: Chain Rule -> Backpropagation
    client.post(
        "/api/v1/graph/relationships",
        headers=headers_a,
        json={
            "source_concept_id": c_chain["id"],
            "target_concept_id": c_backprop["id"],
            "relation_type": "prerequisite",
        },
    )

    # Seed validated questions for each concept via MockTransport
    orig_init = LLMClient.__init__
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    get_settings.cache_clear()

    chain_q_payload = {
        "questions": [
            {
                "question_type": "numerical",
                "bloom_level": 3,
                "difficulty": 2,
                "prompt_text": "If f'(g(1))=4 and g'(1)=3, what is the chain rule derivative?",
                "options": [],
                "correct_answer": 12.0,
                "numeric_tolerance": 0.01,
                "explanation": "4 * 3 = 12 using the chain rule.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            }
        ]
    }
    monkeypatch.setattr(
        LLMClient,
        "__init__",
        lambda self, settings=None, http_client=None: orig_init(
            self,
            settings=settings,
            http_client=httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(
                        200,
                        json={"candidates": [{"content": {"parts": [{"text": json.dumps(chain_q_payload)}]}}]},
                    )
                )
            ),
        ),
    )
    assert (
        client.post(
            "/api/v1/questions/generate",
            headers=headers_a,
            json={"concept_ids": [c_chain["id"]], "questions_per_concept": 1, "question_types": ["numerical"]},
        ).status_code
        == 201
    )

    bp_q_payload = {
        "questions": [
            {
                "question_type": "mcq",
                "bloom_level": 2,
                "difficulty": 2,
                "prompt_text": "Which calculus rule does backpropagation rely on to compute layer gradients?",
                "options": ["Chain Rule", "Simpson's Rule", "Bayes Theorem", "Euler Method"],
                "correct_answer": "Chain Rule",
                "numeric_tolerance": None,
                "explanation": "Backpropagation applies the chain rule across layers.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            }
        ]
    }
    monkeypatch.setattr(
        LLMClient,
        "__init__",
        lambda self, settings=None, http_client=None: orig_init(
            self,
            settings=settings,
            http_client=httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(
                        200,
                        json={"candidates": [{"content": {"parts": [{"text": json.dumps(bp_q_payload)}]}}]},
                    )
                )
            ),
        ),
    )
    assert (
        client.post(
            "/api/v1/questions/generate",
            headers=headers_a,
            json={"concept_ids": [c_backprop["id"]], "questions_per_concept": 1, "question_types": ["mcq"]},
        ).status_code
        == 201
    )

    # Clear LLM_API_KEY so adaptive selector deterministically uses pre-generated bank
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    # Start adaptive assessment targeting Backpropagation
    assess = client.post(
        "/api/v1/assessments",
        headers=headers_a,
        json={"mode": "adaptive", "target_concept_ids": [c_backprop["id"]]},
    )
    assert assess.status_code == 201
    a_id = assess.json()["id"]

    # Step 1: Next question delivers Backpropagation MCQ WITHOUT leaking answer key
    next1 = client.get(f"/api/v1/assessments/{a_id}/next-question", headers=headers_a).json()
    assert next1["has_next"] is True
    assert next1["question"]["concept_id"] == c_backprop["id"]
    assert "correct_answer_json" not in next1["question"]

    # Submit WRONG answer on Backpropagation
    sub1 = client.post(
        f"/api/v1/assessments/{a_id}/responses",
        headers=headers_a,
        json={"question_id": next1["question"]["id"], "answer": "Bayes Theorem"},
    )
    assert sub1.status_code == 200
    assert sub1.json()["evaluation"]["is_correct"] is False
    assert sub1.json()["updated_difficulty"] == 1

    # Step 2: Adaptive engine investigates prerequisite 'Chain Rule'
    next2 = client.get(f"/api/v1/assessments/{a_id}/next-question", headers=headers_a).json()
    assert next2["has_next"] is True
    assert next2["question"]["concept_id"] == c_chain["id"]
    assert "Chain Rule" in next2["adaptation_reason"]

    # Submit CORRECT numerical answer on Chain Rule
    sub2 = client.post(
        f"/api/v1/assessments/{a_id}/responses",
        headers=headers_a,
        json={"question_id": next2["question"]["id"], "answer": "12.0"},
    )
    assert sub2.status_code == 200
    assert sub2.json()["evaluation"]["is_correct"] is True
    assert sub2.json()["updated_difficulty"] == 2

    # Complete assessment & inspect summary
    comp = client.post(f"/api/v1/assessments/{a_id}/complete", headers=headers_a)
    assert comp.status_code == 200
    assert comp.json()["status"] == "completed"
    assert comp.json()["average_score"] == 0.5

    detail = client.get(f"/api/v1/assessments/{a_id}", headers=headers_a).json()
    assert len(detail["responses"]) == 2

    # Student B isolation
    assert client.get("/api/v1/assessments", headers=headers_b).json() == []
    assert client.get(f"/api/v1/assessments/{a_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/assessments/{a_id}/next-question", headers=headers_b).status_code == 404

    get_settings.cache_clear()
