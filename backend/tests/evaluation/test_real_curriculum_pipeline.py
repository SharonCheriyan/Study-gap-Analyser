import io
import json
from pathlib import Path

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from app.core.config import get_settings
from app.services.llm.client import LLMClient

ORIG_LLM_INIT = LLMClient.__init__


def _build_calculus_ml_pdf() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Chapter 1: Differential Calculus for ML", fontsize=18)
    p1.insert_text(
        (72, 110),
        "Derivatives represent the instantaneous rate of change of a function f'(x) = df/dx.\n"
        "The Chain Rule states that for h(x) = f(g(x)), h'(x) = f'(g(x)) * g'(x).",
        fontsize=11,
    )
    p2 = doc.new_page()
    p2.insert_text((72, 72), "Chapter 2: Backpropagation in Neural Networks", fontsize=18)
    p2.insert_text(
        (72, 110),
        "Backpropagation applies the chain rule recursively from the output loss L backward\n"
        "to compute weight gradients dL/dw for gradient descent optimization.",
        fontsize=11,
    )
    data = doc.tobytes()
    doc.close()
    return data


def _build_nn_pptx() -> bytes:
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Backpropagation & Gradient Flow"
    s1.placeholders[1].text = "Loss gradients propagate backward using local Jacobian products."
    s1.notes_slide.notes_text_frame.text = "Remind students that Chain Rule mastery is required."
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_end_to_end_academic_curriculum_diagnostic_and_improvement(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Register student
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "eval_student@uni.edu",
            "password": "Password123",
            "full_name": "Evaluation Student",
            "university": "University of Science",
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # 2. Upload real PDF, PPTX, and Syllabus Markdown
    pdf_resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("calc_ml.pdf", _build_calculus_ml_pdf(), "application/pdf")},
        data={"subject": "Deep Learning"},
    )
    pptx_resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "nn_slides.pptx",
                _build_nn_pptx(),
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
        },
        data={"subject": "Deep Learning"},
    )
    md_resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "syllabus.md",
                b"# CS301 Deep Learning\n\n## Unit 1: Derivatives\n## Unit 2: Chain Rule\n## Unit 3: Backpropagation\n",
                "text/markdown",
            )
        },
        data={"subject": "Deep Learning", "doc_type": "syllabus"},
    )
    assert pdf_resp.status_code == 201
    assert pptx_resp.status_code == 201
    assert md_resp.status_code == 201

    pdf_id = pdf_resp.json()["id"]
    pdf_ext = client.get(f"/api/v1/documents/{pdf_id}/extracted", headers=headers).json()
    assert len(pdf_ext["chapters"]) >= 2
    assert len(pdf_ext["chunks"]) >= 2

    # 3. Map prerequisite chain: Derivatives -> Chain Rule -> Backpropagation
    c_deriv = client.post(
        "/api/v1/concepts",
        headers=headers,
        json={
            "source_document_id": pdf_id,
            "subject": "Deep Learning",
            "name": "Derivatives",
            "description": "Instantaneous rate of change f'(x) = df/dx.",
            "formulas_json": ["f'(x) = df/dx"],
            "difficulty_level": 1,
            "source_page_ref": "Page 1",
        },
    ).json()
    c_chain = client.post(
        "/api/v1/concepts",
        headers=headers,
        json={
            "source_document_id": pdf_id,
            "subject": "Deep Learning",
            "name": "Chain Rule",
            "description": "Derivative of composite function h(x) = f(g(x)).",
            "formulas_json": ["h'(x) = f'(g(x)) * g'(x)"],
            "difficulty_level": 2,
            "source_page_ref": "Page 1",
        },
    ).json()
    c_bp = client.post(
        "/api/v1/concepts",
        headers=headers,
        json={
            "source_document_id": pdf_id,
            "subject": "Deep Learning",
            "name": "Backpropagation",
            "description": "Applies the chain rule backward to compute weight gradients dL/dw.",
            "difficulty_level": 3,
            "source_page_ref": "Page 2",
        },
    ).json()

    client.post(
        "/api/v1/graph/relationships",
        headers=headers,
        json={"source_concept_id": c_deriv["id"], "target_concept_id": c_chain["id"], "relation_type": "prerequisite"},
    )
    client.post(
        "/api/v1/graph/relationships",
        headers=headers,
        json={"source_concept_id": c_chain["id"], "target_concept_id": c_bp["id"], "relation_type": "prerequisite"},
    )

    # 4. Generate validated questions per concept (grounded in calc_ml.pdf)
    def _mock_gen(concept_id: str, questions: list[dict]) -> None:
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
                            json={"candidates": [{"content": {"parts": [{"text": json.dumps({"questions": questions})}]}}]},
                        )
                    )
                ),
            ),
        )
        res = client.post(
            "/api/v1/questions/generate",
            headers=headers,
            json={"concept_ids": [concept_id], "questions_per_concept": len(questions), "question_types": ["mcq", "numerical", "true_false"]},
        )
        assert res.status_code == 201
        assert res.json()["passed_count"] == len(questions)

    _mock_gen(
        c_chain["id"],
        [
            {
                "question_type": "numerical",
                "bloom_level": 3,
                "difficulty": 2,
                "prompt_text": "Given f'(g(2)) = 3 and g'(2) = 5, compute h'(2) using the chain rule.",
                "options": [],
                "correct_answer": 15.0,
                "numeric_tolerance": 0.01,
                "explanation": "Chain rule gives f'(g(2)) * g'(2) = 15.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            },
            {
                "question_type": "mcq",
                "bloom_level": 2,
                "difficulty": 2,
                "prompt_text": "What is the chain rule formula for h(x) = f(g(x))?",
                "options": ["f'(g(x)) * g'(x)", "f(x) + g(x)", "f'(x) - g'(x)"],
                "correct_answer": "f'(g(x)) * g'(x)",
                "numeric_tolerance": None,
                "explanation": "Derived from the Chain Rule on Page 1.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            },
            {
                "question_type": "true_false",
                "bloom_level": 1,
                "difficulty": 1,
                "prompt_text": "The chain rule differentiates composite functions f(g(x)).",
                "options": [],
                "correct_answer": True,
                "numeric_tolerance": None,
                "explanation": "Composite functions are differentiated via the chain rule.",
                "rubric_criteria": [],
                "source_page_ref": "Page 1",
            },
        ],
    )
    _mock_gen(
        c_bp["id"],
        [
            {
                "question_type": "mcq",
                "bloom_level": 2,
                "difficulty": 3,
                "prompt_text": "Which calculus rule does backpropagation apply recursively to compute weight gradients?",
                "options": ["Chain Rule", "Simpson's Rule", "Bayes Theorem"],
                "correct_answer": "Chain Rule",
                "numeric_tolerance": None,
                "explanation": "Backpropagation applies the chain rule backward from output loss.",
                "rubric_criteria": [],
                "source_page_ref": "Page 2",
            },
            {
                "question_type": "true_false",
                "bloom_level": 2,
                "difficulty": 2,
                "prompt_text": "Backpropagation computes weight gradients dL/dw backward from the output loss.",
                "options": [],
                "correct_answer": True,
                "numeric_tolerance": None,
                "explanation": "Gradients flow backward from the loss.",
                "rubric_criteria": [],
                "source_page_ref": "Page 2",
            },
        ],
    )
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    # 5. Initial diagnostic: struggle on Backpropagation + miss Chain Rule twice
    a1 = client.post("/api/v1/assessments", headers=headers, json={"mode": "adaptive", "target_concept_ids": [c_bp["id"]]}).json()
    q1 = client.get(f"/api/v1/assessments/{a1['id']}/next-question", headers=headers).json()["question"]
    client.post(f"/api/v1/assessments/{a1['id']}/responses", headers=headers, json={"question_id": q1["id"], "answer": "Bayes Theorem"})

    q2 = client.get(f"/api/v1/assessments/{a1['id']}/next-question", headers=headers).json()["question"]
    assert q2["concept_id"] == c_chain["id"]
    client.post(f"/api/v1/assessments/{a1['id']}/responses", headers=headers, json={"question_id": q2["id"], "answer": "999"})

    rc_mid = client.get("/api/v1/root-cause/findings", headers=headers).json()
    assert len(rc_mid["confirmed_findings"]) == 0
    hyp_id = rc_mid["hypotheses"][0]["id"]

    # Probe Chain Rule and fail a second time -> Confirmed root cause
    probe_id = client.post(f"/api/v1/root-cause/findings/{hyp_id}/probe", headers=headers).json()["id"]
    q3 = client.get(f"/api/v1/assessments/{probe_id}/next-question", headers=headers).json()["question"]
    client.post(f"/api/v1/assessments/{probe_id}/responses", headers=headers, json={"question_id": q3["id"], "answer": "f(x) + g(x)"})

    rc_confirmed = client.get("/api/v1/root-cause/findings", headers=headers).json()
    assert len(rc_confirmed["confirmed_findings"]) == 1

    mastery_before = {m["concept_name"]: m["bkt_p_mastery"] for m in client.get("/api/v1/mastery", headers=headers).json()}
    assert mastery_before["Chain Rule"] < 0.30

    # 6. Follow prerequisite-first roadmap -> reassess Chain Rule & Backpropagation and pass!
    roadmap = client.get("/api/v1/roadmap", headers=headers).json()
    chain_rec = next(i for i in roadmap["items"] if i["concept_name"] == "Chain Rule")
    bp_rec = next(i for i in roadmap["items"] if i["concept_name"] == "Backpropagation")
    assert chain_rec["priority_rank"] < bp_rec["priority_rank"]

    # Reassess Chain Rule (answer remaining question correctly + 2 fresh correct dynamic/bank answers)
    re_chain = client.post(f"/api/v1/roadmap/items/{chain_rec['id']}/reassess", headers=headers).json()
    q_re_c = client.get(f"/api/v1/assessments/{re_chain['id']}/next-question", headers=headers).json()["question"]
    ans_c = "true" if q_re_c["question_type"] == "true_false" else ("15.0" if q_re_c["question_type"] == "numerical" else "f'(g(x)) * g'(x)")
    client.post(f"/api/v1/assessments/{re_chain['id']}/responses", headers=headers, json={"question_id": q_re_c["id"], "answer": ans_c})

    re_bp = client.post(f"/api/v1/roadmap/items/{bp_rec['id']}/reassess", headers=headers).json()
    q_re_b = client.get(f"/api/v1/assessments/{re_bp['id']}/next-question", headers=headers).json()["question"]
    ans_b = "true" if q_re_b["question_type"] == "true_false" else "Chain Rule"
    client.post(f"/api/v1/assessments/{re_bp['id']}/responses", headers=headers, json={"question_id": q_re_b["id"], "answer": ans_b})

    mastery_after = {m["concept_name"]: m["bkt_p_mastery"] for m in client.get("/api/v1/mastery", headers=headers).json()}
    assert mastery_after["Chain Rule"] > mastery_before["Chain Rule"]
    assert mastery_after["Backpropagation"] > mastery_before["Backpropagation"]

    # Verify history preserved all observations
    chain_hist = client.get(f"/api/v1/mastery/concepts/{c_chain['id']}/history", headers=headers).json()
    assert len(chain_hist) == 3

    get_settings.cache_clear()
