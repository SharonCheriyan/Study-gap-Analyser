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
        json={"email": email, "password": "Password123", "full_name": "Question Tester"},
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_doc_and_concept(client: TestClient, headers: dict[str, str]) -> str:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Unit 1: Chain Rule", fontsize=18)
    page.insert_text(
        (72, 110),
        "The chain rule computes the derivative of a composite function f(g(x)) = f'(g(x)) * g'(x). "
        "Backpropagation uses the chain rule to compute neural network weight gradients.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("chain_rule.pdf", pdf_bytes, "application/pdf")},
        data={"subject": "Deep Learning"},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    c = client.post(
        "/api/v1/concepts",
        headers=headers,
        json={
            "source_document_id": doc_id,
            "subject": "Deep Learning",
            "name": "Chain Rule",
            "subtopic": "Composite Derivatives",
            "description": "Derivative rule for composite functions f(g(x)) used in backpropagation.",
            "formulas_json": ["d/dx f(g(x)) = f'(g(x)) * g'(x)"],
            "difficulty_level": 2,
            "source_page_ref": "Page 1",
            "learning_objectives": ["Apply the chain rule to composite functions"],
        },
    )
    assert c.status_code == 201
    return c.json()["id"]


def test_question_bank_and_dynamic_generation_validation_and_isolation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers_a = _auth_headers(client, "q_student_a@uni.edu")
    headers_b = _auth_headers(client, "q_student_b@uni.edu")
    concept_id = _seed_doc_and_concept(client, headers_a)

    no_key = client.post(
        "/api/v1/questions/generate",
        headers=headers_a,
        json={"concept_ids": [concept_id], "questions_per_concept": 2},
    )
    assert no_key.status_code == 503

    llm_payload = {
        "questions": [
            {
                "question_type": "mcq",
                "bloom_level": 2,
                "difficulty": 2,
                "prompt_text": "What does the chain rule compute for composite function f(g(x))?",
                "options": [
                    "f'(g(x)) * g'(x)",
                    "f(x) + g(x)",
                    "f'(x) / g'(x)",
                    "g(f(x))",
                ],
                "correct_answer": "f'(g(x)) * g'(x)",
                "numeric_tolerance": None,
                "explanation": "The chain rule multiplies the outer derivative evaluated at g(x) by g'(x).",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            },
            {
                "question_type": "numerical",
                "bloom_level": 3,
                "difficulty": 3,
                "prompt_text": "If f'(g(1)) = 5 and g'(1) = 2, compute the chain rule derivative at x = 1.",
                "options": [],
                "correct_answer": 10.0,
                "numeric_tolerance": 0.01,
                "explanation": "Multiply 5 * 2 = 10 using the chain rule.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            },
            {
                "question_type": "mcq",
                "bloom_level": 1,
                "difficulty": 1,
                "prompt_text": "Which statement describes the chain rule in composite functions?",
                "options": ["Option A", "Option B"],
                "correct_answer": "Nonexistent Option C",
                "numeric_tolerance": None,
                "explanation": "Invalid key check.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            },
        ]
    }
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(llm_payload)}]}}]},
        )
    )
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    get_settings.cache_clear()

    orig_init = LLMClient.__init__
    monkeypatch.setattr(
        LLMClient,
        "__init__",
        lambda self, settings=None, http_client=None: orig_init(
            self, settings=settings, http_client=httpx.Client(transport=transport)
        ),
    )

    gen = client.post(
        "/api/v1/questions/generate",
        headers=headers_a,
        json={
            "concept_ids": [concept_id],
            "questions_per_concept": 3,
            "question_types": ["mcq", "numerical"],
            "bloom_levels": [1, 2, 3],
        },
    )
    assert gen.status_code == 201
    data = gen.json()
    assert data["total_generated"] == 3
    assert data["passed_count"] == 2
    assert data["failed_count"] == 1

    active_list = client.get("/api/v1/questions", headers=headers_a).json()
    assert len(active_list) == 2

    all_list = client.get("/api/v1/questions?include_inactive=true", headers=headers_a).json()
    assert len(all_list) == 3
    failed_item = next(q for q in all_list if not q["is_active"])
    assert failed_item["validation"]["status"] == "failed"
    assert failed_item["validation"]["answer_key_verified"] is False

    dyn_payload = {
        "questions": [
            {
                "question_type": "short_answer",
                "bloom_level": 4,
                "difficulty": 3,
                "prompt_text": "Analyze why backpropagation depends on the chain rule for multi-layer networks.",
                "options": [],
                "correct_answer": "Each layer forms a composite function whose gradient is the product of local Jacobians.",
                "numeric_tolerance": None,
                "explanation": "Backpropagation applies the chain rule recursively.",
                "rubric_criteria": [
                    {"criterion": "Identifies composite function structure", "points": 2.0}
                ],
                "source_page_ref": "Page 1",
            }
        ]
    }
    dyn_transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(dyn_payload)}]}}]},
        )
    )
    monkeypatch.setattr(
        LLMClient,
        "__init__",
        lambda self, settings=None, http_client=None: orig_init(
            self, settings=settings, http_client=httpx.Client(transport=dyn_transport)
        ),
    )

    dyn = client.post(
        "/api/v1/questions/generate-dynamic",
        headers=headers_a,
        json={
            "concept_id": concept_id,
            "count": 1,
            "question_types": ["short_answer"],
            "bloom_levels": [4],
        },
    )
    assert dyn.status_code == 201
    assert dyn.json()["passed_count"] == 1
    assert dyn.json()["questions"][0]["generation_mode"] == "dynamic"

    q_id = active_list[0]["id"]
    assert client.get("/api/v1/questions", headers=headers_b).json() == []
    assert client.get(f"/api/v1/questions/{q_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/questions/{q_id}", headers=headers_b).status_code == 404

    get_settings.cache_clear()
