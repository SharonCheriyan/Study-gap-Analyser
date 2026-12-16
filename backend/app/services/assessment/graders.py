import json
import math
import re
import shutil
import subprocess
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.models.question import Question
from app.services.llm.client import LLMClient


class SandboxUnavailableError(Exception):
    """Raised when coding evaluation is requested without an isolated Docker sandbox."""


@dataclass
class GradedEvaluation:
    grading_method: str
    is_correct: bool
    score: float
    correct_criteria: list[str] = field(default_factory=list)
    missing_criteria: list[str] = field(default_factory=list)
    detected_misconceptions: list[str] = field(default_factory=list)
    supporting_explanation: str = ""
    confidence_level: float = 1.0


class LLMRubricResponse(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    is_correct: bool
    correct_criteria: list[str] = Field(default_factory=list)
    missing_criteria: list[str] = Field(default_factory=list)
    misconceptions: list[str] = Field(default_factory=list)
    supporting_explanation: str = Field(min_length=5, max_length=2500)
    confidence_level: float = Field(ge=0.0, le=1.0)


RUBRIC_SYSTEM_PROMPT = """You are a rigorous university academic evaluator.
Grade the student's descriptive or problem-solving answer strictly against the provided
evaluation rubric and reference answer.

Rules:
1. NEVER rely on simple keyword matching; evaluate conceptual accuracy and reasoning.
2. Score strictly between 0.0 and 1.0 based on the rubric criteria satisfied.
3. Explicitly list satisfied criteria in correct_criteria and unsatisfied criteria in missing_criteria.
4. Identify any conceptual errors or false assumptions in misconceptions (empty list if none).
5. Return strictly valid JSON matching:
{
  "score": 0.75,
  "is_correct": true,
  "correct_criteria": ["string"],
  "missing_criteria": ["string"],
  "misconceptions": ["string"],
  "supporting_explanation": "string",
  "confidence_level": 0.9
}"""


def _normalize_text(val: object) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip().lower())


def _parse_bool(val: object) -> bool | None:
    if isinstance(val, bool):
        return val
    norm = _normalize_text(val)
    if norm in ("true", "t", "yes", "1"):
        return True
    if norm in ("false", "f", "no", "0"):
        return False
    return None


def _parse_float(val: object) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        num = float(val)
        return num if math.isfinite(num) else None
    text = str(val or "").strip()
    match = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", text)
    if not match:
        return None
    try:
        num = float(match.group(0))
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def build_docker_sandbox_command(image: str, script: str) -> list[str]:
    """Build a locked-down Docker CLI command with no network, read-only rootfs, and strict caps."""
    return [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=128m",
        "--cpus=0.5",
        "--pids-limit=32",
        image,
        "python",
        "-I",
        "-c",
        script,
    ]


def _grade_coding_sandbox(question: Question, student_code: str) -> GradedEvaluation:
    settings = get_settings()
    if not shutil.which("docker"):
        raise SandboxUnavailableError(
            "Isolated Docker code sandbox is unavailable on this host; student code is never executed unsandboxed."
        )

    cases = question.test_cases_json or []
    harness = (
        "import json\n"
        f"{student_code}\n"
        f"cases = {json.dumps(cases)}\n"
        "passed = 0\n"
        "for case in cases:\n"
        "    fn = globals().get(case.get('entry', 'solve'))\n"
        "    if callable(fn) and fn(*case.get('args', [])) == case.get('expected'):\n"
        "        passed += 1\n"
        "print(json.dumps({'passed': passed, 'total': len(cases)}))\n"
    )
    cmd = build_docker_sandbox_command(settings.docker_sandbox_image, harness)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=False)
    except subprocess.TimeoutExpired:
        return GradedEvaluation(
            grading_method="code_sandbox",
            is_correct=False,
            score=0.0,
            missing_criteria=["Execution timed out inside isolated sandbox."],
            supporting_explanation="Code exceeded the 8-second execution limit.",
            confidence_level=1.0,
        )

    if proc.returncode != 0:
        return GradedEvaluation(
            grading_method="code_sandbox",
            is_correct=False,
            score=0.0,
            missing_criteria=["Code exited with runtime or syntax error."],
            supporting_explanation=proc.stderr.strip()[:400] or "Sandbox execution failed.",
            confidence_level=1.0,
        )

    try:
        res = json.loads(proc.stdout.strip().splitlines()[-1])
        total = max(1, int(res["total"]))
        passed = int(res["passed"])
        score = round(passed / total, 4)
        return GradedEvaluation(
            grading_method="code_sandbox",
            is_correct=passed == total,
            score=score,
            correct_criteria=[f"Passed {passed}/{total} sandboxed test cases."],
            missing_criteria=[] if passed == total else [f"Failed {total - passed} test case(s)."],
            supporting_explanation=f"Executed inside isolated Docker container ({passed}/{total} cases passed).",
            confidence_level=1.0,
        )
    except Exception:
        return GradedEvaluation(
            grading_method="code_sandbox",
            is_correct=False,
            score=0.0,
            missing_criteria=["Unable to parse test harness output."],
            supporting_explanation="Program output did not match test harness contract.",
            confidence_level=1.0,
        )


def evaluate_student_response(
    question: Question,
    response_payload: dict,
    llm_client: LLMClient | None = None,
) -> GradedEvaluation:
    """Evaluate a student response using deterministic checks first, or structured LLM rubric."""
    q_type = question.question_type
    raw_answer = response_payload.get("answer")
    expected_val = (question.correct_answer_json or {}).get("value")

    if q_type == "mcq":
        correct = _normalize_text(raw_answer) == _normalize_text(expected_val)
        return GradedEvaluation(
            grading_method="deterministic",
            is_correct=correct,
            score=1.0 if correct else 0.0,
            correct_criteria=["Selected the verified answer key."] if correct else [],
            missing_criteria=[] if correct else [f"Expected option: {expected_val}"],
            detected_misconceptions=[] if correct else [f"Selected '{raw_answer}' instead of '{expected_val}'."],
            supporting_explanation=question.explanation,
            confidence_level=1.0,
        )

    if q_type == "true_false":
        student_bool = _parse_bool(raw_answer)
        expected_bool = _parse_bool(expected_val)
        correct = student_bool is not None and student_bool == expected_bool
        return GradedEvaluation(
            grading_method="deterministic",
            is_correct=correct,
            score=1.0 if correct else 0.0,
            correct_criteria=["Correct True/False judgment."] if correct else [],
            missing_criteria=[] if correct else [f"Expected {expected_bool}."],
            detected_misconceptions=[] if correct else [f"Answered {raw_answer} instead of {expected_bool}."],
            supporting_explanation=question.explanation,
            confidence_level=1.0,
        )

    if q_type == "fill_blank":
        acceptable = {_normalize_text(expected_val)}
        for alt in (question.correct_answer_json or {}).get("acceptable_answers", []):
            acceptable.add(_normalize_text(alt))
        correct = _normalize_text(raw_answer) in acceptable and bool(_normalize_text(raw_answer))
        return GradedEvaluation(
            grading_method="deterministic",
            is_correct=correct,
            score=1.0 if correct else 0.0,
            correct_criteria=["Matched expected terminology."] if correct else [],
            missing_criteria=[] if correct else [f"Expected term: {expected_val}"],
            detected_misconceptions=[] if correct else [f"Provided '{raw_answer}' instead of '{expected_val}'."],
            supporting_explanation=question.explanation,
            confidence_level=1.0,
        )

    if q_type == "numerical":
        student_num = _parse_float(raw_answer)
        expected_num = _parse_float(expected_val)
        tol = question.numeric_tolerance if question.numeric_tolerance is not None else 1e-4
        if student_num is None or expected_num is None:
            return GradedEvaluation(
                grading_method="numeric",
                is_correct=False,
                score=0.0,
                missing_criteria=["Response did not contain a valid numeric value."],
                detected_misconceptions=["Non-numeric response submitted for numerical problem."],
                supporting_explanation=f"Expected {expected_num} (±{tol}). {question.explanation}",
                confidence_level=1.0,
            )
        diff = abs(student_num - expected_num)
        correct = diff <= tol
        return GradedEvaluation(
            grading_method="numeric",
            is_correct=correct,
            score=1.0 if correct else 0.0,
            correct_criteria=[f"Numeric answer {student_num} within tolerance ±{tol}."] if correct else [],
            missing_criteria=[] if correct else [f"Expected {expected_num} ±{tol}, got {student_num} (delta {diff:.4g})."],
            detected_misconceptions=[] if correct else [f"Numerical value {student_num} deviates from {expected_num} by {diff:.4g}."],
            supporting_explanation=question.explanation,
            confidence_level=1.0,
        )

    if q_type == "coding":
        code = str(response_payload.get("code") or raw_answer or "")
        return _grade_coding_sandbox(question, code)

    # Descriptive / application / problem-solving: structured LLM rubric evaluation
    student_text = str(raw_answer or "").strip()
    if not student_text:
        return GradedEvaluation(
            grading_method="llm_rubric",
            is_correct=False,
            score=0.0,
            missing_criteria=["No answer provided."],
            supporting_explanation="Student submitted an empty response.",
            confidence_level=1.0,
        )

    client = llm_client or LLMClient()
    rubric_criteria = (question.evaluation_rubric_json or {}).get("criteria", [])
    user_prompt = (
        f"Question ({q_type}, Bloom Level {question.bloom_level}): {question.prompt_text}\n"
        f"Reference Answer: {expected_val}\n"
        f"Explanation: {question.explanation}\n"
        f"Evaluation Rubric Criteria: {json.dumps(rubric_criteria)}\n"
        f"Student Answer: {student_text}\n"
    )
    rubric_eval = client.generate_structured(
        system_prompt=RUBRIC_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=LLMRubricResponse,
    )
    return GradedEvaluation(
        grading_method="llm_rubric",
        is_correct=rubric_eval.score >= 0.7 and rubric_eval.is_correct,
        score=round(rubric_eval.score, 4),
        correct_criteria=rubric_eval.correct_criteria,
        missing_criteria=rubric_eval.missing_criteria,
        detected_misconceptions=rubric_eval.misconceptions,
        supporting_explanation=rubric_eval.supporting_explanation,
        confidence_level=rubric_eval.confidence_level,
    )
