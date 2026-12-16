import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


QuestionTypeLiteral = Literal[
    "mcq",
    "true_false",
    "fill_blank",
    "short_answer",
    "long_descriptive",
    "numerical",
    "application",
    "problem_solving",
    "coding",
]


class QuestionValidationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question_id: uuid.UUID
    status: str
    grounded_in_source: bool
    answer_key_verified: bool
    ambiguity_score: float
    duplicate_similarity: float
    validator_notes: str | None
    validated_at: datetime


class QuestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    concept_id: uuid.UUID
    concept_name: str | None = None
    prerequisite_concept_id: uuid.UUID | None
    learning_objective_id: uuid.UUID | None
    source_document_id: uuid.UUID
    subject: str | None
    topic_name: str | None
    subtopic_name: str | None
    question_type: str
    bloom_level: int
    difficulty: int
    prompt_text: str
    options_json: list[str]
    correct_answer_json: dict[str, Any]
    numeric_tolerance: float | None
    explanation: str
    evaluation_rubric_json: dict[str, Any]
    source_page_ref: str | None
    generation_mode: str
    is_active: bool
    created_at: datetime
    validation: QuestionValidationResponse | None = None


class QuestionBankGenerateRequest(BaseModel):
    document_id: uuid.UUID | None = None
    subject: str | None = Field(default=None, max_length=120)
    concept_ids: list[uuid.UUID] = Field(default_factory=list)
    questions_per_concept: int = Field(default=3, ge=1, le=8)
    question_types: list[QuestionTypeLiteral] = Field(
        default_factory=lambda: ["mcq", "true_false", "short_answer"]
    )
    bloom_levels: list[int] = Field(default_factory=lambda: [1, 2, 3])


class DynamicQuestionGenerateRequest(BaseModel):
    concept_id: uuid.UUID
    count: int = Field(default=2, ge=1, le=5)
    question_types: list[QuestionTypeLiteral] = Field(
        default_factory=lambda: ["mcq", "application", "short_answer"]
    )
    bloom_levels: list[int] = Field(default_factory=lambda: [2, 3, 4])


class QuestionUpdateRequest(BaseModel):
    prompt_text: str | None = Field(default=None, min_length=10, max_length=2500)
    options_json: list[str] | None = None
    correct_answer_json: dict[str, Any] | None = None
    explanation: str | None = Field(default=None, min_length=5, max_length=2000)
    is_active: bool | None = None


class QuestionGenerationBatchResponse(BaseModel):
    total_generated: int
    passed_count: int
    failed_count: int
    questions: list[QuestionResponse] = Field(default_factory=list)
