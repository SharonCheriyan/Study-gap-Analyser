import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExtractionBatchStatusResponse(BaseModel):
    batch_index: int
    chunk_start: int
    chunk_end: int
    page_start: int
    page_end: int
    status: str
    concept_count: int = 0
    error: str | None = None


class BatchSummaryResponse(BaseModel):
    total_batches: int = 0
    completed_batches: int = 0
    failed_batches: int = 0


class DocumentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject: str | None
    title: str
    doc_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    page_count: int
    ocr_used: bool
    processing_status: str
    processing_error: str | None
    topic_count: int = 0
    concept_count: int = 0
    ai_concept_status: str | None = None
    duplicate_detected: bool = False
    duplicate_message: str | None = None
    batch_summary: BatchSummaryResponse | None = None
    created_at: datetime
    updated_at: datetime


class ExtractedTopicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    subject: str | None
    page_start: int | None
    page_end: int | None
    review_status: str
    concept_count: int = 0


class LearningObjectiveResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    objective_text: str
    bloom_level: int
    source_reference: str | None


class ExtractedConceptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    topic_id: uuid.UUID | None
    topic_name: str | None = None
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


class ConceptRelationshipResponse(BaseModel):
    id: uuid.UUID
    source_concept_id: uuid.UUID
    source_concept_name: str
    target_concept_id: uuid.UUID
    target_concept_name: str
    relation_type: str
    confidence_score: float
    validation_status: str
    validation_reason: str | None = None


class DocumentChunkPreviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    page_or_slide_number: int
    section_heading: str | None
    chunk_index: int
    content: str
    content_type: str


class DocumentExtractedContentResponse(BaseModel):
    document: DocumentSummaryResponse
    headings: list[str] = Field(default_factory=list)
    chapters: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    extraction_batches: list[ExtractionBatchStatusResponse] = Field(default_factory=list)
    batch_summary: BatchSummaryResponse | None = None
    topics: list[ExtractedTopicResponse] = Field(default_factory=list)
    concepts: list[ExtractedConceptResponse] = Field(default_factory=list)
    relationships: list[ConceptRelationshipResponse] = Field(default_factory=list)
    chunks: list[DocumentChunkPreviewResponse] = Field(default_factory=list)


class SubjectMasteryItem(BaseModel):
    subject: str
    average_mastery: float
    concept_count: int


class TopicMasteryItem(BaseModel):
    topic_name: str
    average_mastery: float
    concept_count: int


class ConceptMasteryBrief(BaseModel):
    concept_id: uuid.UUID
    concept_name: str
    bkt_p_mastery: float
    total_attempts: int


class DashboardSummaryResponse(BaseModel):
    uploaded_documents_count: int
    processed_documents_count: int
    partial_or_failed_documents_count: int
    extracted_topics_count: int
    extracted_concepts_count: int
    overall_mastery: float | None = None
    confirmed_root_causes_count: int = 0
    recent_documents: list[DocumentSummaryResponse] = Field(default_factory=list)
    available_topics: list[ExtractedTopicResponse] = Field(default_factory=list)
    subject_mastery: list[SubjectMasteryItem] = Field(default_factory=list)
    topic_mastery: list[TopicMasteryItem] = Field(default_factory=list)
    strong_concepts: list[ConceptMasteryBrief] = Field(default_factory=list)
    weak_concepts: list[ConceptMasteryBrief] = Field(default_factory=list)
    recent_assessments: list[dict[str, Any]] = Field(default_factory=list)
    root_cause_highlights: list[dict[str, Any]] = Field(default_factory=list)
    upcoming_revisions: list[dict[str, Any]] = Field(default_factory=list)
    mastery_progress: list[dict[str, Any]] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)


class DocumentSearchHitResponse(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_or_slide_number: int
    section_heading: str | None
    content: str
    similarity: float
    search_mode: str

