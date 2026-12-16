import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConceptMasteryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    concept_id: uuid.UUID
    concept_name: str
    subject: str | None = None
    topic_name: str | None = None
    rule_based_score: float
    bkt_p_mastery: float
    bkt_p_init: float
    bkt_p_learn: float
    bkt_p_guess: float
    bkt_p_slip: float
    total_attempts: int
    correct_attempts: int
    mastery_band: str
    last_assessed_at: datetime | None


class MasteryHistoryPointResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    assessment_id: uuid.UUID
    response_id: uuid.UUID
    rule_based_score: float
    bkt_p_mastery: float
    bkt_params_json: dict[str, Any]
    evidence_weight: float
    recorded_at: datetime


class MisconceptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    concept_id: uuid.UUID
    concept_name: str
    description: str
    occurrence_count: int
    status: str
    first_seen_at: datetime
    last_seen_at: datetime


class RootCauseFindingResponse(BaseModel):
    id: uuid.UUID
    weak_concept_id: uuid.UUID
    weak_concept_name: str
    root_cause_concept_id: uuid.UUID
    root_cause_concept_name: str
    finding_status: str  # hypothesis | confirmed | dismissed
    evidence_count: int
    supporting_evidence_json: list[dict[str, Any]]
    confidence_level: float
    recommended_action: str
    updated_at: datetime


class RootCauseOverviewResponse(BaseModel):
    confirmed_findings: list[RootCauseFindingResponse] = Field(default_factory=list)
    hypotheses: list[RootCauseFindingResponse] = Field(default_factory=list)
    active_misconceptions: list[MisconceptionResponse] = Field(default_factory=list)
