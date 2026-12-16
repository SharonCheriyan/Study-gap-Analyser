import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SuggestedQuestionPreview(BaseModel):
    id: uuid.UUID
    question_type: str
    bloom_level: int
    difficulty: int
    prompt_text: str


class RoadmapItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    roadmap_version: int
    concept_id: uuid.UUID
    concept_name: str
    subject: str | None = None
    topic_name: str | None = None
    bkt_p_mastery: float | None = None
    priority_rank: int
    priority_level: str
    is_prerequisite: bool
    reason: str
    recommended_action: str
    suggested_question_ids_json: list[str]
    suggested_questions: list[SuggestedQuestionPreview] = Field(default_factory=list)
    estimated_study_minutes: int
    reassessment_due_at: datetime
    status: str


class RoadmapSummaryResponse(BaseModel):
    roadmap_version: int
    total_items: int
    total_estimated_minutes: int
    critical_count: int
    completed_count: int
    items: list[RoadmapItemResponse] = Field(default_factory=list)


class RoadmapItemUpdateRequest(BaseModel):
    status: Literal["pending", "in_progress", "completed"]
