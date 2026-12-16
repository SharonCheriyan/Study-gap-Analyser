import json
import uuid

import httpx
import pytest

from app.core.config import Settings
from app.models.question import Question
from app.services.assessment.graders import (
    SandboxUnavailableError,
    build_docker_sandbox_command,
    evaluate_student_response,
)
from app.services.llm.client import LLMClient, LLMNotConfiguredError


def _make_question(
    q_type: str,
    correct_val: object,
    tolerance: float | None = None,
    rubric: dict | None = None,
) -> Question:
    return Question(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        concept_id=uuid.uuid4(),
        source_document_id=uuid.uuid4(),
        question_type=q_type,
        bloom_level=2,
        difficulty=2,
        prompt_text="Sample question prompt?",
        options_json=["Opt A", "Opt B"] if q_type == "mcq" else [],
        correct_answer_json={"value": correct_val},
        numeric_tolerance=tolerance,
        test_cases_json=[{"entry": "add", "args": [2, 3], "expected": 5}],
        explanation="Detailed explanation.",
        evaluation_rubric_json=rubric or {},
        is_active=True,
    )


def test_deterministic_mcq_true_false_fill_blank_and_numerical() -> None:
    mcq = _make_question("mcq", "Opt A")
    assert evaluate_student_response(mcq, {"answer": " opt a "}).is_correct is True
    assert evaluate_student_response(mcq, {"answer": "Opt B"}).is_correct is False

    tf = _make_question("true_false", True)
    assert evaluate_student_response(tf, {"answer": "true"}).is_correct is True
    assert evaluate_student_response(tf, {"answer": False}).is_correct is False

    blank = _make_question("fill_blank", "Chain Rule")
    assert evaluate_student_response(blank, {"answer": "chain rule"}).is_correct is True
    assert evaluate_student_response(blank, {"answer": "Product Rule"}).is_correct is False

    num = _make_question("numerical", 3.14, tolerance=0.02)
    assert evaluate_student_response(num, {"answer": "3.15"}).is_correct is True
    assert evaluate_student_response(num, {"answer": 3.20}).is_correct is False
    assert evaluate_student_response(num, {"answer": "not a number"}).is_correct is False


def test_coding_sandbox_command_and_unavailable_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    cmd = build_docker_sandbox_command("study-gap-python-sandbox:latest", "print(1)")
    assert "--network=none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop=ALL" in cmd

    monkeypatch.setattr("app.services.assessment.graders.shutil.which", lambda _: None)
    coding_q = _make_question("coding", "def add(a,b): return a+b")
    with pytest.raises(SandboxUnavailableError):
        evaluate_student_response(coding_q, {"code": "def add(a, b): return a + b"})


def test_descriptive_llm_rubric_grading_and_missing_key_error() -> None:
    desc_q = _make_question(
        "short_answer",
        "Backpropagation uses the chain rule to propagate loss gradients backward.",
        rubric={"criteria": [{"criterion": "Mentions chain rule", "points": 2.0}]},
    )

    no_key_client = LLMClient(settings=Settings(llm_api_key="", jwt_secret_key="x" * 32))
    with pytest.raises(LLMNotConfiguredError):
        evaluate_student_response(desc_q, {"answer": "Some answer"}, llm_client=no_key_client)

    rubric_json = {
        "score": 0.5,
        "is_correct": False,
        "correct_criteria": ["Identifies backward gradient flow"],
        "missing_criteria": ["Did not mention the chain rule"],
        "misconceptions": ["Confused gradient descent step with activation function"],
        "supporting_explanation": "Partial understanding; missing chain rule derivation.",
        "confidence_level": 0.88,
    }
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(rubric_json)}]}}]},
        )
    )
    client = LLMClient(
        settings=Settings(llm_provider="gemini", llm_api_key="k", jwt_secret_key="x" * 32),
        http_client=httpx.Client(transport=transport),
    )
    res = evaluate_student_response(
        desc_q,
        {"answer": "It pushes errors backward using ReLU."},
        llm_client=client,
    )
    assert res.grading_method == "llm_rubric"
    assert res.score == 0.5
    assert res.is_correct is False
    assert res.missing_criteria == ["Did not mention the chain rule"]
    assert len(res.detected_misconceptions) == 1
    assert res.confidence_level == 0.88
