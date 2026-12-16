import logging
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, field_validator

from app.services.documents.extractor import ExtractedChunkData
from app.services.llm.client import LLMClient, LLMNotConfiguredError, LLMRequestError

logger = logging.getLogger(__name__)


class ExtractedLearningObjectiveSchema(BaseModel):
    objective_text: str = Field(min_length=4, max_length=500)
    bloom_level: int = Field(default=2, ge=1, le=6)
    source_reference: str | None = Field(default=None, max_length=120)

    @field_validator("objective_text")
    @classmethod
    def _clean_objective(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 4:
            raise ValueError("Learning objective text is too short.")
        return cleaned


class ExtractedConceptSchema(BaseModel):
    name: str = Field(min_length=2, max_length=250)
    topic_name: str | None = Field(default=None, max_length=250)
    subtopic: str | None = Field(default=None, max_length=250)
    description: str = Field(min_length=5, max_length=2000)
    definitions: list[str] = Field(default_factory=list)
    formulas: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    difficulty_level: int = Field(default=2, ge=1, le=5)
    source_page_ref: str = Field(min_length=1, max_length=100)
    source_excerpt: str = Field(min_length=5, max_length=600)
    learning_objectives: list[ExtractedLearningObjectiveSchema] = Field(default_factory=list)
    prerequisite_concepts: list[str] = Field(default_factory=list)
    related_concepts: list[str] = Field(default_factory=list)

    @field_validator("name", "description", "source_page_ref", "source_excerpt")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class ExtractedPrerequisiteSchema(BaseModel):
    source_concept: str = Field(min_length=2, max_length=250)
    target_concept: str = Field(min_length=2, max_length=250)
    confidence_score: float = Field(default=0.75, ge=0.0, le=1.0)
    reasoning: str | None = Field(default=None, max_length=500)


class ConceptExtractionPayload(BaseModel):
    concepts: list[ExtractedConceptSchema] = Field(default_factory=list)
    prerequisite_relationships: list[ExtractedPrerequisiteSchema] = Field(default_factory=list)


@dataclass
class BatchExtractionStatus:
    batch_index: int
    chunk_start: int
    chunk_end: int
    page_start: int
    page_end: int
    status: str  # completed | failed | skipped
    concept_count: int = 0
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "batch_index": self.batch_index,
            "chunk_start": self.chunk_start,
            "chunk_end": self.chunk_end,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "status": self.status,
            "concept_count": self.concept_count,
            "error": self.error,
        }


@dataclass
class GroundedExtractionOutput:
    concepts: list[ExtractedConceptSchema]
    prerequisite_relationships: list[ExtractedPrerequisiteSchema]
    rejected_ungrounded_count: int
    batch_statuses: list[BatchExtractionStatus] = field(default_factory=list)
    unresolved_prerequisites: list[str] = field(default_factory=list)


@dataclass
class ChunkBatchSpec:
    batch_index: int
    chunk_start: int
    chunk_end: int
    page_start: int
    page_end: int
    chunks: list[ExtractedChunkData]


SYSTEM_PROMPT = """You are an academic curriculum analyzer for university students.
Extract ONLY concepts, subtopics, definitions, formulas, examples, learning objectives, related concepts,
and prerequisite relationships that are explicitly supported by the provided study material segment.

Rules:
1. NEVER invent concepts, definitions, or formulas not supported by the provided text.
2. Keep extracted concepts concise and cohesive (aim for 3–10 core concepts per batch).
3. Every concept MUST include source_page_ref (e.g. "Page 2" or "Slide 3"), a verbatim or near-verbatim source_excerpt from the text, and at least 1 learning objective when possible.
4. Prerequisite relationships must be directed: source_concept is conceptually required to understand target_concept, even if difficulty levels differ. Include a short reasoning string.
5. Bloom levels: 1=Remember, 2=Understand, 3=Apply, 4=Analyze, 5=Evaluate, 6=Create.
6. Return strictly valid JSON matching the schema."""


def _normalize_tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9]{3,}", text.lower())}


def _is_grounded_in_chunks(concept: ExtractedConceptSchema, full_text_lower: str, full_tokens: set[str]) -> bool:
    """Reject LLM concepts that lack textual grounding in the uploaded material."""
    excerpt_norm = re.sub(r"\s+", " ", concept.source_excerpt.strip().lower())
    if len(excerpt_norm) >= 12 and excerpt_norm in full_text_lower:
        return True

    excerpt_tokens = _normalize_tokens(concept.source_excerpt)
    if excerpt_tokens:
        overlap = len(excerpt_tokens & full_tokens) / len(excerpt_tokens)
        if overlap >= 0.5:
            return True

    name_tokens = _normalize_tokens(concept.name)
    if name_tokens and len(name_tokens & full_tokens) >= max(1, len(name_tokens) // 2):
        return True

    return False


def split_chunks_into_batches(
    chunks: list[ExtractedChunkData],
    max_chars_per_batch: int = 7500,
    max_chunks_per_batch: int = 12,
) -> list[ChunkBatchSpec]:
    """Partition extracted chunks into bounded batches covering the entire document."""
    if not chunks:
        return []

    batches: list[ChunkBatchSpec] = []
    current_chunks: list[ExtractedChunkData] = []
    current_chars = 0
    batch_start_idx = 0

    for idx, chunk in enumerate(chunks):
        chunk_len = len(chunk.content) + len(chunk.section_heading or "") + 64
        would_exceed = bool(
            current_chunks
            and (
                current_chars + chunk_len > max_chars_per_batch
                or len(current_chunks) >= max_chunks_per_batch
            )
        )
        if would_exceed:
            batches.append(
                ChunkBatchSpec(
                    batch_index=len(batches),
                    chunk_start=batch_start_idx,
                    chunk_end=idx - 1,
                    page_start=min(c.page_or_slide_number for c in current_chunks),
                    page_end=max(c.page_or_slide_number for c in current_chunks),
                    chunks=current_chunks,
                )
            )
            current_chunks = []
            current_chars = 0
            batch_start_idx = idx

        current_chunks.append(chunk)
        current_chars += chunk_len

    if current_chunks:
        batches.append(
            ChunkBatchSpec(
                batch_index=len(batches),
                chunk_start=batch_start_idx,
                chunk_end=len(chunks) - 1,
                page_start=min(c.page_or_slide_number for c in current_chunks),
                page_end=max(c.page_or_slide_number for c in current_chunks),
                chunks=current_chunks,
            )
        )

    return batches


def _build_chunk_prompt(
    document_title: str,
    subject: str | None,
    chunks: list[ExtractedChunkData],
    batch_index: int = 0,
    total_batches: int = 1,
    known_concept_names: list[str] | None = None,
) -> str:
    sections: list[str] = [
        f"Document Title: {document_title}",
        f"Subject: {subject or 'Not specified'}",
        f"Segment Batch: {batch_index + 1} of {total_batches}",
    ]
    if known_concept_names:
        sections.append(
            "Previously Identified Concepts (reuse exact names for prerequisites/continuity; avoid repeating identical descriptions): "
            + ", ".join(known_concept_names[:40])
        )
    sections.append("Extracted Content Segments:")
    for chunk in chunks:
        heading = f" | Heading: {chunk.section_heading}" if chunk.section_heading else ""
        sections.append(f"\n[Ref: Page/Slide {chunk.page_or_slide_number}{heading}]\n{chunk.content}\n")
    return "\n".join(sections)


def _merge_str_lists(existing: list[str], incoming: list[str]) -> list[str]:
    seen = {item.strip().lower() for item in existing if item and item.strip()}
    merged = [item.strip() for item in existing if item and item.strip()]
    for item in incoming:
        cleaned = item.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            merged.append(cleaned)
    return merged


def _merge_page_refs(ref_a: str, ref_b: str) -> str:
    parts = [p.strip() for p in re.split(r"\s*,\s*", f"{ref_a},{ref_b}") if p.strip()]
    seen: list[str] = []
    for p in parts:
        if p.lower() not in {x.lower() for x in seen}:
            seen.append(p)
    joined = ", ".join(seen)
    return joined[:100]


def _merge_concept_into(target: ExtractedConceptSchema, incoming: ExtractedConceptSchema) -> None:
    if len(incoming.description.strip()) > len(target.description.strip()):
        target.description = incoming.description.strip()
    if not target.subtopic and incoming.subtopic:
        target.subtopic = incoming.subtopic
    if not target.topic_name and incoming.topic_name:
        target.topic_name = incoming.topic_name

    target.definitions = _merge_str_lists(target.definitions, incoming.definitions)
    target.formulas = _merge_str_lists(target.formulas, incoming.formulas)
    target.examples = _merge_str_lists(target.examples, incoming.examples)
    target.prerequisite_concepts = _merge_str_lists(
        target.prerequisite_concepts, incoming.prerequisite_concepts
    )
    target.related_concepts = _merge_str_lists(target.related_concepts, incoming.related_concepts)
    target.source_page_ref = _merge_page_refs(target.source_page_ref, incoming.source_page_ref)

    seen_objs = {o.objective_text.strip().lower() for o in target.learning_objectives}
    for obj in incoming.learning_objectives:
        norm = obj.objective_text.strip().lower()
        if norm and norm not in seen_objs:
            seen_objs.add(norm)
            target.learning_objectives.append(obj)


def extract_concepts_in_batches(
    document_title: str,
    subject: str | None,
    chunks: list[ExtractedChunkData],
    llm_client: LLMClient,
    target_batch_indices: set[int] | None = None,
    existing_concept_names: list[str] | None = None,
    max_chars_per_batch: int = 12000,
    max_chunks_per_batch: int = 18,
) -> GroundedExtractionOutput:
    """Extract and deduplicate concepts in manageable chunk batches with per-batch status."""
    batches = split_chunks_into_batches(
        chunks,
        max_chars_per_batch=max_chars_per_batch,
        max_chunks_per_batch=max_chunks_per_batch,
    )
    if not batches:
        return GroundedExtractionOutput(
            concepts=[],
            prerequisite_relationships=[],
            rejected_ungrounded_count=0,
            batch_statuses=[],
        )

    merged_concepts: dict[str, ExtractedConceptSchema] = {}
    ordered_names: list[str] = []
    known_names_pool: list[str] = list(existing_concept_names or [])
    candidate_rels: list[ExtractedPrerequisiteSchema] = []
    batch_statuses: list[BatchExtractionStatus] = []
    rejected_total = 0

    for batch in batches:
        if target_batch_indices is not None and batch.batch_index not in target_batch_indices:
            batch_statuses.append(
                BatchExtractionStatus(
                    batch_index=batch.batch_index,
                    chunk_start=batch.chunk_start,
                    chunk_end=batch.chunk_end,
                    page_start=batch.page_start,
                    page_end=batch.page_end,
                    status="skipped",
                    concept_count=0,
                    error=None,
                )
            )
            continue

        batch_text = "\n".join(c.content for c in batch.chunks)
        batch_text_lower = re.sub(r"\s+", " ", batch_text.lower())
        batch_tokens = _normalize_tokens(batch_text)

        prompt = _build_chunk_prompt(
            document_title=document_title,
            subject=subject,
            chunks=batch.chunks,
            batch_index=batch.batch_index,
            total_batches=len(batches),
            known_concept_names=known_names_pool,
        )

        try:
            raw_result = llm_client.generate_structured(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=prompt,
                response_model=ConceptExtractionPayload,
            )
        except LLMNotConfiguredError:
            raise
        except LLMRequestError as exc:
            logger.warning(
                "Batch %d/%d (pages %d-%d) failed: %s",
                batch.batch_index + 1,
                len(batches),
                batch.page_start,
                batch.page_end,
                exc,
            )
            batch_statuses.append(
                BatchExtractionStatus(
                    batch_index=batch.batch_index,
                    chunk_start=batch.chunk_start,
                    chunk_end=batch.chunk_end,
                    page_start=batch.page_start,
                    page_end=batch.page_end,
                    status="failed",
                    concept_count=0,
                    error=str(exc),
                )
            )
            continue
        except Exception as exc:
            logger.exception("Unexpected error in concept batch %d", batch.batch_index)
            batch_statuses.append(
                BatchExtractionStatus(
                    batch_index=batch.batch_index,
                    chunk_start=batch.chunk_start,
                    chunk_end=batch.chunk_end,
                    page_start=batch.page_start,
                    page_end=batch.page_end,
                    status="failed",
                    concept_count=0,
                    error=f"Unexpected batch error: {exc}",
                )
            )
            continue

        batch_concept_count = 0
        for concept in raw_result.concepts:
            norm_name = concept.name.strip().lower()
            if not norm_name:
                continue
            if not _is_grounded_in_chunks(concept, batch_text_lower, batch_tokens):
                rejected_total += 1
                continue

            batch_concept_count += 1
            if norm_name in merged_concepts:
                _merge_concept_into(merged_concepts[norm_name], concept)
            else:
                merged_concepts[norm_name] = concept
                ordered_names.append(norm_name)
                if concept.name.strip() not in known_names_pool:
                    known_names_pool.append(concept.name.strip())

        for rel in raw_result.prerequisite_relationships:
            candidate_rels.append(rel)

        batch_statuses.append(
            BatchExtractionStatus(
                batch_index=batch.batch_index,
                chunk_start=batch.chunk_start,
                chunk_end=batch.chunk_end,
                page_start=batch.page_start,
                page_end=batch.page_end,
                status="completed",
                concept_count=batch_concept_count,
                error=None,
            )
        )

    # Include prerequisite_concepts declared on individual concepts
    all_known_lower = set(merged_concepts.keys()) | {
        n.strip().lower() for n in (existing_concept_names or []) if n.strip()
    }
    for norm_name in ordered_names:
        c = merged_concepts[norm_name]
        for prereq_name in c.prerequisite_concepts:
            candidate_rels.append(
                ExtractedPrerequisiteSchema(
                    source_concept=prereq_name.strip(),
                    target_concept=c.name.strip(),
                    confidence_score=0.75,
                    reasoning=f"Listed as prerequisite for '{c.name.strip()}' in source material.",
                )
            )

    dedup_rels: dict[tuple[str, str], ExtractedPrerequisiteSchema] = {}
    unresolved_prereqs: list[str] = []
    for rel in candidate_rels:
        src_norm = rel.source_concept.strip().lower()
        tgt_norm = rel.target_concept.strip().lower()
        if not src_norm or not tgt_norm or src_norm == tgt_norm:
            continue
        if src_norm not in all_known_lower:
            if rel.source_concept.strip() not in unresolved_prereqs:
                unresolved_prereqs.append(rel.source_concept.strip())
            continue
        if tgt_norm not in all_known_lower:
            continue
        key = (src_norm, tgt_norm)
        existing_rel = dedup_rels.get(key)
        if existing_rel is None or rel.confidence_score > existing_rel.confidence_score:
            dedup_rels[key] = rel

    return GroundedExtractionOutput(
        concepts=[merged_concepts[n] for n in ordered_names],
        prerequisite_relationships=list(dedup_rels.values()),
        rejected_ungrounded_count=rejected_total,
        batch_statuses=batch_statuses,
        unresolved_prerequisites=unresolved_prereqs,
    )


def extract_concepts_from_chunks(
    document_title: str,
    subject: str | None,
    chunks: list[ExtractedChunkData],
    llm_client: LLMClient,
) -> GroundedExtractionOutput:
    """Invoke batched LLM extraction and filter out any ungrounded inventions."""
    return extract_concepts_in_batches(
        document_title=document_title,
        subject=subject,
        chunks=chunks,
        llm_client=llm_client,
    )
