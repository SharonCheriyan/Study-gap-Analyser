import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AssessmentCreateRequest(BaseModel):
    subject: str | None = Field(default=None, max_length=120)
    mode: Literal["diagnostic", "adaptive", "reassessment"] = "adaptive"
    target_concept_ids: list[uuid.UUID] = Field(default_factory=list)


class AssessmentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject: str | None
    mode: str
    status: str
    current_difficulty: int
    response_count: int = 0
    average_score: float | None = None
    started_at: datetime
    completed_at: datetime | None


class AssessmentQuestionDeliveryResponse(BaseModel):
    """Question DTO delivered during active assessment without leaking answer keys."""

    id: uuid.UUID
    concept_id: uuid.UUID
    concept_name: str | None = None
    subject: str | None
    topic_name: str | None
    subtopic_name: str | None
    question_type: str
    bloom_level: int
    difficulty: int
    prompt_text: str
    options_json: list[str]
    source_page_ref: str | None


class NextQuestionResponse(BaseModel):
    has_next: bool
    adaptation_reason: str
    target_difficulty: int
    question: AssessmentQuestionDeliveryResponse | None = None


class SubmitResponseRequest(BaseModel):
    question_id: uuid.UUID
    answer: Any = None
    code: str | None = None
    response_time_seconds: int | None = Field(default=None, ge=0, le=7200)


class EvaluationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    response_id: uuid.UUID
    grading_method: str
    is_correct: bool
    score: float
    correct_criteria_json: list[str]
    missing_criteria_json: list[str]
    detected_misconceptions_json: list[str]
    supporting_explanation: str
    confidence_level: float
    evaluated_at: datetime


class SubmitResponseResult(BaseModel):
    response_id: uuid.UUID
    question_id: uuid.UUID
    concept_id: uuid.UUID
    concept_name: str | None = None
    updated_difficulty: int
    evaluation: EvaluationResultResponse


class AssessmentResponseDetail(BaseModel):
    response_id: uuid.UUID
    question_id: uuid.UUID
    concept_id: uuid.UUID
    concept_name: str | None = None
    prompt_text: str
    question_type: str
    bloom_level: int
    difficulty: int
    response_payload_json: dict[str, Any]
    submitted_at: datetime
    evaluation: EvaluationResultResponse | None = None


class AssessmentDetailResponse(BaseModel):
    assessment: AssessmentSummaryResponse
    responses: list[AssessmentResponseDetail] = Field(default_factory=list)
