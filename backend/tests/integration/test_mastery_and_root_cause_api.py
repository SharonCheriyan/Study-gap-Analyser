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
        json={"email": email, "password": "Password123", "full_name": "RCA Tester"},
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


ORIG_LLM_INIT = LLMClient.__init__


def _generate_mcqs(
    client: TestClient,
    headers: dict[str, str],
    concept_id: str,
    prompts_and_answers: list[tuple[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {
        "questions": [
            {
                "question_type": "mcq",
                "bloom_level": 2,
                "difficulty": 2,
                "prompt_text": prompt,
                "options": [ans, "Wrong Option X", "Wrong Option Y"],
                "correct_answer": ans,
                "numeric_tolerance": None,
                "explanation": f"Grounded explanation for {ans}.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            }
            for prompt, ans in prompts_and_answers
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
        json={
            "concept_ids": [concept_id],
            "questions_per_concept": len(prompts_and_answers),
            "question_types": ["mcq"],
        },
    )
    assert res.status_code == 201
    assert res.json()["passed_count"] == len(prompts_and_answers)


def test_mastery_history_and_multi_observation_root_cause_confirmation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers_a = _auth_headers(client, "rca_a@uni.edu")
    headers_b = _auth_headers(client, "rca_b@uni.edu")

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Chain Rule and Backpropagation", fontsize=18)
    page.insert_text(
        (72, 110),
        "Chain rule computes composite derivatives. Backpropagation propagates gradients via chain rule.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    doc_id = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("notes.pdf", pdf_bytes, "application/pdf")},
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

    c_bp = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc_id,
            "subject": "Deep Learning",
            "name": "Backpropagation",
            "description": "Propagates gradients through layers using the chain rule.",
            "difficulty_level": 3,
        },
    ).json()

    client.post(
        "/api/v1/graph/relationships",
        headers=headers_a,
        json={
            "source_concept_id": c_chain["id"],
            "target_concept_id": c_bp["id"],
            "relation_type": "prerequisite",
        },
    )

    _generate_mcqs(
        client,
        headers_a,
        c_chain["id"],
        [
            ("What does the chain rule differentiate?", "Composite functions"),
            ("In the chain rule, f(g(x)) differentiates to what?", "f'(g(x)) * g'(x)"),
        ],
        monkeypatch,
    )
    _generate_mcqs(
        client,
        headers_a,
        c_bp["id"],
        [("How does backpropagation compute gradients?", "Using the chain rule")],
        monkeypatch,
    )

    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    # 1. Fail Backpropagation once -> creates unconfirmed HYPOTHESIS for Chain Rule
    assess = client.post(
        "/api/v1/assessments",
        headers=headers_a,
        json={"mode": "adaptive", "target_concept_ids": [c_bp["id"]]},
    ).json()
    q1 = client.get(f"/api/v1/assessments/{assess['id']}/next-question", headers=headers_a).json()["question"]
    client.post(
        f"/api/v1/assessments/{assess['id']}/responses",
        headers=headers_a,
        json={"question_id": q1["id"], "answer": "Wrong Option X"},
    )

    rc1 = client.get("/api/v1/root-cause/findings", headers=headers_a).json()
    assert len(rc1["confirmed_findings"]) == 0
    assert len(rc1["hypotheses"]) == 1
    hyp_id = rc1["hypotheses"][0]["id"]
    assert rc1["hypotheses"][0]["root_cause_concept_name"] == "Chain Rule"

    # 2. Fail Chain Rule ONCE -> STILL a hypothesis (never confirm from 1 wrong answer!)
    q2 = client.get(f"/api/v1/assessments/{assess['id']}/next-question", headers=headers_a).json()["question"]
    assert q2["concept_id"] == c_chain["id"]
    client.post(
        f"/api/v1/assessments/{assess['id']}/responses",
        headers=headers_a,
        json={"question_id": q2["id"], "answer": "Wrong Option X"},
    )

    rc2 = client.get("/api/v1/root-cause/findings", headers=headers_a).json()
    assert len(rc2["confirmed_findings"]) == 0
    assert len(rc2["hypotheses"]) == 1

    # 3. Launch targeted probe on Chain Rule & fail a SECOND Chain Rule question -> CONFIRMED!
    probe = client.post(f"/api/v1/root-cause/findings/{hyp_id}/probe", headers=headers_a)
    assert probe.status_code == 201
    probe_id = probe.json()["id"]
    q3 = client.get(f"/api/v1/assessments/{probe_id}/next-question", headers=headers_a).json()["question"]
    assert q3["concept_id"] == c_chain["id"]
    client.post(
        f"/api/v1/assessments/{probe_id}/responses",
        headers=headers_a,
        json={"question_id": q3["id"], "answer": "Wrong Option Y"},
    )

    rc3 = client.get("/api/v1/root-cause/findings", headers=headers_a).json()
    assert len(rc3["confirmed_findings"]) == 1
    assert len(rc3["hypotheses"]) == 0
    assert rc3["confirmed_findings"][0]["root_cause_concept_name"] == "Chain Rule"
    assert rc3["confirmed_findings"][0]["evidence_count"] >= 3

    # Verify append-only mastery history has 2 snapshots for Chain Rule
    history = client.get(
        f"/api/v1/mastery/concepts/{c_chain['id']}/history",
        headers=headers_a,
    ).json()
    assert len(history) == 2

    # Verify dashboard reflects real overall_mastery and confirmed_root_causes_count == 1
    dash = client.get("/api/v1/dashboard/summary", headers=headers_a).json()
    assert dash["overall_mastery"] is not None
    assert dash["confirmed_root_causes_count"] == 1

    # Student B isolation
    assert client.get("/api/v1/mastery", headers=headers_b).json() == []
    assert client.get("/api/v1/root-cause/findings", headers=headers_b).json()["confirmed_findings"] == []
    assert client.post(f"/api/v1/root-cause/findings/{hyp_id}/probe", headers=headers_b).status_code == 404

    get_settings.cache_clear()
