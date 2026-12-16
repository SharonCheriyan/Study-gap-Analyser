import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.document import LearningObjectiveResponse


class ConceptCreateRequest(BaseModel):
    source_document_id: uuid.UUID
    topic_id: uuid.UUID | None = None
    subject: str | None = Field(default=None, max_length=120)
    name: str = Field(min_length=2, max_length=255)
    subtopic: str | None = Field(default=None, max_length=255)
    description: str = Field(min_length=4, max_length=4000)
    definitions_json: list[str] = Field(default_factory=list)
    formulas_json: list[str] = Field(default_factory=list)
    examples_json: list[str] = Field(default_factory=list)
    difficulty_level: int = Field(default=2, ge=1, le=5)
    source_page_ref: str | None = Field(default=None, max_length=100)
    source_excerpt: str | None = Field(default=None, max_length=1000)
    learning_objectives: list[str] = Field(default_factory=list)
    prerequisite_concept_ids: list[uuid.UUID] = Field(default_factory=list)


class ConceptUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    subject: str | None = Field(default=None, max_length=120)
    subtopic: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, min_length=4, max_length=4000)
    definitions_json: list[str] | None = None
    formulas_json: list[str] | None = None
    examples_json: list[str] | None = None
    difficulty_level: int | None = Field(default=None, ge=1, le=5)
    source_page_ref: str | None = Field(default=None, max_length=100)
    is_verified: bool | None = None


class ConceptMergeRequest(BaseModel):
    target_concept_id: uuid.UUID


class ConceptDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    topic_id: uuid.UUID | None
    topic_name: str | None = None
    source_document_id: uuid.UUID
    source_document_title: str | None = None
    subject: str | None
    name: str
    subtopic: str | None
    description: str
    definitions_json: list[str]
    formulas_json: list[str]
    examples_json: list[str]
    difficulty_level: int
    source_page_ref: str | None
    source_excerpt: str | None
    is_verified: bool
    prerequisite_concept_ids: list[uuid.UUID] = Field(default_factory=list)
    learning_objectives: list[LearningObjectiveResponse] = Field(default_factory=list)


class DuplicateTopicResponse(BaseModel):
    topic_a_id: uuid.UUID
    topic_a_name: str
    topic_a_document_id: uuid.UUID
    topic_b_id: uuid.UUID
    topic_b_name: str
    topic_b_document_id: uuid.UUID
    similarity: float


class DuplicateConceptResponse(BaseModel):
    concept_a_id: uuid.UUID
    concept_a_name: str
    concept_a_document_id: uuid.UUID
    concept_b_id: uuid.UUID
    concept_b_name: str
    concept_b_document_id: uuid.UUID
    similarity: float


class ConflictingMaterialResponse(BaseModel):
    concept_a_id: uuid.UUID
    concept_a_name: str
    concept_a_document_id: uuid.UUID
    concept_a_summary: str
    concept_b_id: uuid.UUID
    concept_b_name: str
    concept_b_document_id: uuid.UUID
    concept_b_summary: str
    conflict_reason: str


class CurriculumAnalysisResponse(BaseModel):
    duplicate_topics: list[DuplicateTopicResponse] = Field(default_factory=list)
    duplicate_concepts: list[DuplicateConceptResponse] = Field(default_factory=list)
    conflicting_concepts: list[ConflictingMaterialResponse] = Field(default_factory=list)


class RelationshipCreateRequest(BaseModel):
    source_concept_id: uuid.UUID
    target_concept_id: uuid.UUID
    relation_type: Literal["prerequisite", "related"] = "prerequisite"
    confidence_score: float = Field(default=1.0, ge=0.0, le=1.0)


class RelationshipUpdateRequest(BaseModel):
    validation_status: Literal["validated", "rejected", "pending"]
    validation_reason: str | None = Field(default=None, max_length=500)


class GraphNodeResponse(BaseModel):
    id: uuid.UUID
    name: str
    subject: str | None
    topic_name: str | None
    subtopic: str | None
    description: str
    difficulty_level: int
    source_page_ref: str | None
    is_verified: bool
    layer: int
    order_in_layer: int
    prerequisite_count: int
    dependent_count: int


class GraphEdgeResponse(BaseModel):
    id: uuid.UUID
    source_concept_id: uuid.UUID
    source_concept_name: str
    target_concept_id: uuid.UUID
    target_concept_name: str
    relation_type: str
    confidence_score: float
    validation_status: str
    validation_reason: str | None
    created_by: str


class GraphValidationSummaryResponse(BaseModel):
    is_acyclic: bool
    validated_count: int
    pending_count: int
    rejected_count: int
    warnings: list[str] = Field(default_factory=list)
    topological_order: list[uuid.UUID] = Field(default_factory=list)


class KnowledgeGraphResponse(BaseModel):
    subjects: list[str] = Field(default_factory=list)
    nodes: list[GraphNodeResponse] = Field(default_factory=list)
    edges: list[GraphEdgeResponse] = Field(default_factory=list)
    validation: GraphValidationSummaryResponse


class ConceptAncestorsResponse(BaseModel):
    concept_id: uuid.UUID
    concept_name: str
    ordered_prerequisites: list[ConceptDetailResponse] = Field(default_factory=list)
    direct_prerequisites: list[ConceptDetailResponse] = Field(default_factory=list)
    dependents: list[ConceptDetailResponse] = Field(default_factory=list)


class TopicUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    subject: str | None = Field(default=None, max_length=120)
    review_status: Literal["extracted", "verified", "rejected"] | None = None

