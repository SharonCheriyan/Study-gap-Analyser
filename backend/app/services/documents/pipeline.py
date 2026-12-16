import logging
import re
import uuid
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.config import get_settings
from app.models.document import (
    Concept,
    ConceptRelationship,
    Document,
    DocumentChunk,
    LearningObjective,
    Topic,
)
from app.services.curriculum.concept_extractor import (
    BatchExtractionStatus,
    ExtractedConceptSchema,
    extract_concepts_in_batches,
)
from app.services.documents.extractor import (
    ExtractedChunkData,
    DocumentExtractionError,
    extract_document_content,
)
from app.services.documents.storage import DocumentStorage
from app.services.knowledge_graph.graph_service import validate_prerequisite_edges
from app.services.llm.client import LLMClient, LLMNotConfiguredError, LLMRequestError

logger = logging.getLogger(__name__)


def _merge_unique_strings(existing: list[str], incoming: list[str]) -> list[str]:
    seen = {item.strip().lower() for item in existing if item and item.strip()}
    merged = [item.strip() for item in existing if item and item.strip()]
    for item in incoming:
        cleaned = item.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            merged.append(cleaned)
    return merged


def _merge_page_refs(existing_ref: str | None, incoming_ref: str | None) -> str | None:
    parts = [
        p.strip()
        for p in re.split(r"\s*,\s*", f"{existing_ref or ''},{incoming_ref or ''}")
        if p.strip()
    ]
    if not parts:
        return None
    unique: list[str] = []
    for p in parts:
        if p.lower() not in {u.lower() for u in unique}:
            unique.append(p)
    return ", ".join(unique)[:100]


def _upsert_concept_into_db(
    db: Session,
    doc: Document,
    item: ExtractedConceptSchema,
    topic_by_name: dict[str, Topic],
    concept_by_name: dict[str, Concept],
) -> Concept:
    """Create or merge an extracted concept into DB without duplicating existing rows."""
    topic_row = None
    if item.topic_name:
        topic_key = item.topic_name.strip().lower()
        topic_row = topic_by_name.get(topic_key)
        if topic_row is None:
            topic_row = Topic(
                user_id=doc.user_id,
                document_id=doc.id,
                subject=doc.subject,
                name=item.topic_name.strip()[:250],
                review_status="extracted",
            )
            db.add(topic_row)
            db.flush()
            topic_by_name[topic_key] = topic_row
    elif topic_by_name:
        topic_row = next(iter(topic_by_name.values()))

    norm_name = item.name.strip().lower()
    existing_concept = concept_by_name.get(norm_name)
    if existing_concept is not None:
        if len(item.description.strip()) > len(existing_concept.description.strip()):
            existing_concept.description = item.description.strip()
        if not existing_concept.subtopic and item.subtopic:
            existing_concept.subtopic = item.subtopic.strip()[:250]
        if existing_concept.topic_id is None and topic_row is not None:
            existing_concept.topic_id = topic_row.id
        existing_concept.definitions_json = _merge_unique_strings(
            existing_concept.definitions_json, item.definitions
        )
        existing_concept.formulas_json = _merge_unique_strings(
            existing_concept.formulas_json, item.formulas
        )
        existing_concept.examples_json = _merge_unique_strings(
            existing_concept.examples_json, item.examples
        )
        existing_concept.source_page_ref = _merge_page_refs(
            existing_concept.source_page_ref, item.source_page_ref
        )
        seen_objs = {
            obj.objective_text.strip().lower()
            for obj in existing_concept.learning_objectives
        }
        for obj in item.learning_objectives:
            cleaned_obj = obj.objective_text.strip()
            if cleaned_obj and cleaned_obj.lower() not in seen_objs:
                seen_objs.add(cleaned_obj.lower())
                db.add(
                    LearningObjective(
                        user_id=doc.user_id,
                        concept_id=existing_concept.id,
                        objective_text=cleaned_obj,
                        bloom_level=obj.bloom_level,
                        source_reference=obj.source_reference or item.source_page_ref,
                    )
                )
        return existing_concept

    concept_row = Concept(
        user_id=doc.user_id,
        topic_id=topic_row.id if topic_row else None,
        source_document_id=doc.id,
        subject=doc.subject,
        name=item.name.strip()[:250],
        subtopic=item.subtopic.strip()[:250] if item.subtopic else None,
        description=item.description.strip(),
        definitions_json=item.definitions,
        formulas_json=item.formulas,
        examples_json=item.examples,
        difficulty_level=item.difficulty_level,
        source_page_ref=item.source_page_ref[:100],
        source_excerpt=item.source_excerpt,
        is_verified=False,
    )
    db.add(concept_row)
    db.flush()
    concept_by_name[norm_name] = concept_row

    for obj in item.learning_objectives:
        db.add(
            LearningObjective(
                user_id=doc.user_id,
                concept_id=concept_row.id,
                objective_text=obj.objective_text.strip(),
                bloom_level=obj.bloom_level,
                source_reference=obj.source_reference or item.source_page_ref,
            )
        )
    return concept_row


def _merge_batch_statuses(
    prior_batches: list[dict],
    new_batches: list[BatchExtractionStatus],
    retry_failed_only: bool,
) -> list[dict]:
    if not retry_failed_only or not prior_batches:
        return [b.to_dict() for b in new_batches]

    by_idx = {int(b["batch_index"]): dict(b) for b in prior_batches if "batch_index" in b}
    for nb in new_batches:
        if nb.status != "skipped" or nb.batch_index not in by_idx:
            by_idx[nb.batch_index] = nb.to_dict()
    return [by_idx[k] for k in sorted(by_idx)]


def run_document_processing(
    document_id: uuid.UUID,
    session_factory: sessionmaker[Session],
    llm_client: LLMClient | None = None,
    *,
    retry_failed_only: bool = False,
    replace_existing: bool = False,
) -> None:
    """Execute document extraction, batched concept extraction, and non-destructive persistence."""
    settings = get_settings()
    storage = DocumentStorage.from_settings(settings)
    client = llm_client or LLMClient(settings=settings)

    with session_factory() as db:
        doc = db.scalar(select(Document).where(Document.id == document_id))
        if doc is None:
            return

        prior_meta = dict(doc.extracted_metadata or {})
        prior_batches: list[dict] = list(prior_meta.get("extraction_batches", []))

        doc.processing_status = "processing"
        doc.processing_error = None
        db.commit()

        existing_chunks_rows = list(
            db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == doc.id)
                .order_by(DocumentChunk.chunk_index.asc())
            )
        )
        existing_topics_rows = list(
            db.scalars(select(Topic).where(Topic.document_id == doc.id))
        )
        existing_concepts_rows = list(
            db.scalars(
                select(Concept)
                .options(selectinload(Concept.learning_objectives))
                .where(Concept.source_document_id == doc.id)
            )
        )

        # Determine source chunks: reuse stored chunks for retry_failed_only if present; otherwise extract file
        ext = Path(doc.original_filename).suffix.lower()
        fallback_title = Path(doc.original_filename).stem

        extracted_headings = list(prior_meta.get("headings", []))
        extracted_chapters = list(prior_meta.get("chapters", []))
        warnings: list[str] = []

        if retry_failed_only and existing_chunks_rows:
            chunk_specs = [
                ExtractedChunkData(
                    page_or_slide_number=c.page_or_slide_number,
                    section_heading=c.section_heading,
                    chunk_index=c.chunk_index,
                    content=c.content,
                    content_type=c.content_type,
                )
                for c in existing_chunks_rows
            ]
        else:
            try:
                with storage.open_local_copy(doc.storage_key) as file_path:
                    extracted = extract_document_content(file_path, ext, fallback_title)
            except DocumentExtractionError as exc:
                doc.processing_status = "failed"
                doc.processing_error = str(exc)
                db.commit()
                return
            except Exception as exc:
                logger.exception("Unexpected document extraction failure for document_id=%s", doc.id)
                doc.processing_status = "failed"
                doc.processing_error = f"Unexpected extraction error: {exc}"
                db.commit()
                return

            doc.title = extracted.title
            doc.page_count = extracted.page_count
            doc.ocr_used = extracted.ocr_used
            extracted_headings = extracted.headings
            extracted_chapters = extracted.chapters
            warnings.extend(extracted.warnings)
            chunk_specs = extracted.chunks

            # Persist or refresh chunks & topics cleanly without touching existing Concepts yet
            if not existing_chunks_rows or replace_existing:
                if existing_chunks_rows:
                    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
                    db.flush()
                chunk_embeddings: list[list[float] | None] = [None] * len(chunk_specs)
                if client.is_configured and chunk_specs:
                    try:
                        vecs = client.embed_texts([c.content for c in chunk_specs[:32]])
                        for idx, vec in enumerate(vecs):
                            chunk_embeddings[idx] = vec
                    except (LLMNotConfiguredError, LLMRequestError) as exc:
                        logger.info("Skipping chunk embeddings for document_id=%s: %s", doc.id, exc)

                for idx, chunk in enumerate(chunk_specs):
                    db.add(
                        DocumentChunk(
                            document_id=doc.id,
                            user_id=doc.user_id,
                            page_or_slide_number=chunk.page_or_slide_number,
                            section_heading=chunk.section_heading,
                            chunk_index=chunk.chunk_index,
                            content=chunk.content,
                            content_type=chunk.content_type,
                            embedding=chunk_embeddings[idx],
                        )
                    )

            topic_names_existing = {t.name.strip().lower() for t in existing_topics_rows}
            for t in extracted.topics:
                t_norm = t.name.strip().lower()
                if t_norm not in topic_names_existing:
                    topic_row = Topic(
                        user_id=doc.user_id,
                        document_id=doc.id,
                        subject=doc.subject,
                        name=t.name,
                        page_start=t.page_start,
                        page_end=t.page_end,
                        review_status="extracted",
                    )
                    db.add(topic_row)
                    existing_topics_rows.append(topic_row)
                    topic_names_existing.add(t_norm)
            db.flush()

        # Refresh topics & concepts lookup maps
        topic_by_name: dict[str, Topic] = {
            t.name.strip().lower(): t for t in existing_topics_rows
        }
        concept_by_name: dict[str, Concept] = {
            c.name.strip().lower(): c for c in existing_concepts_rows
        }

        target_batches: set[int] | None = None
        no_failed_batches_to_retry = False
        if retry_failed_only and prior_batches:
            failed_indices = {
                int(b["batch_index"])
                for b in prior_batches
                if b.get("status") == "failed" and "batch_index" in b
            }
            if failed_indices:
                target_batches = failed_indices
            else:
                no_failed_batches_to_retry = True

        ai_status = "completed"
        ai_error: str | None = None
        rejected_ungrounded = 0
        final_batches: list[dict] = prior_batches

        try:
            if no_failed_batches_to_retry:
                all_doc_rels = (
                    list(
                        db.scalars(
                            select(ConceptRelationship).where(
                                ConceptRelationship.user_id == doc.user_id,
                                ConceptRelationship.source_concept_id.in_([c.id for c in existing_concepts_rows]),
                                ConceptRelationship.target_concept_id.in_([c.id for c in existing_concepts_rows]),
                            )
                        )
                    )
                    if existing_concepts_rows
                    else []
                )
                if all_doc_rels:
                    graph_summary = validate_prerequisite_edges(existing_concepts_rows, all_doc_rels)
                    warnings.extend(graph_summary.warnings)
            else:
                grounded = extract_concepts_in_batches(
                    document_title=doc.title,
                    subject=doc.subject,
                    chunks=chunk_specs,
                    llm_client=client,
                    target_batch_indices=target_batches,
                    existing_concept_names=[c.name for c in existing_concepts_rows],
                )
                rejected_ungrounded = grounded.rejected_ungrounded_count
                final_batches = _merge_batch_statuses(
                    prior_batches,
                    grounded.batch_statuses,
                    retry_failed_only=bool(target_batches is not None),
                )

                if rejected_ungrounded > 0:
                    warnings.append(
                        f"Filtered {rejected_ungrounded} ungrounded concept(s) not supported by document text."
                    )
                if grounded.unresolved_prerequisites:
                    warnings.append(
                        "Ignored ungrounded prerequisite reference(s): "
                        + ", ".join(grounded.unresolved_prerequisites[:6])
                    )

                completed_batch_count = sum(1 for b in final_batches if b.get("status") == "completed")
                failed_batches_list = [b for b in final_batches if b.get("status") == "failed"]

                if completed_batch_count == 0 and failed_batches_list:
                    ai_status = "failed"
                    first_err = failed_batches_list[0].get("error") or "All extraction batches failed."
                    if existing_concepts_rows:
                        ai_error = (
                            f"AI concept extraction failed ({first_err}). "
                            f"Preserved {len(existing_concepts_rows)} existing concept(s)."
                        )
                    else:
                        ai_error = f"AI concept extraction failed: {first_err}"
                else:
                    if failed_batches_list:
                        ai_status = "partial"
                        ai_error = (
                            f"{len(failed_batches_list)} of {len(final_batches)} extraction batch(es) failed "
                            f"and can be retried independently."
                        )

                    # Explicit replacement only runs once extraction produced valid concepts
                    if replace_existing and not retry_failed_only and grounded.concepts:
                        db.execute(delete(Concept).where(Concept.source_document_id == doc.id))
                        db.flush()
                        concept_by_name.clear()

                    for item in grounded.concepts:
                        _upsert_concept_into_db(
                            db=db,
                            doc=doc,
                            item=item,
                            topic_by_name=topic_by_name,
                            concept_by_name=concept_by_name,
                        )

                    db.flush()
                    doc_concept_ids = {c.id for c in concept_by_name.values()}
                    existing_edges = (
                        list(
                            db.scalars(
                                select(ConceptRelationship).where(
                                    ConceptRelationship.user_id == doc.user_id,
                                    ConceptRelationship.source_concept_id.in_(doc_concept_ids),
                                    ConceptRelationship.target_concept_id.in_(doc_concept_ids),
                                )
                            )
                        )
                        if doc_concept_ids
                        else []
                    )
                    seen_edges: set[tuple[uuid.UUID, uuid.UUID, str]] = {
                        (r.source_concept_id, r.target_concept_id, r.relation_type)
                        for r in existing_edges
                    }
                    all_doc_rels = list(existing_edges)

                    for rel in grounded.prerequisite_relationships:
                        src = concept_by_name.get(rel.source_concept.strip().lower())
                        tgt = concept_by_name.get(rel.target_concept.strip().lower())
                        if src and tgt and src.id != tgt.id:
                            key = (src.id, tgt.id, "prerequisite")
                            if key not in seen_edges:
                                seen_edges.add(key)
                                edge_row = ConceptRelationship(
                                    user_id=doc.user_id,
                                    source_concept_id=src.id,
                                    target_concept_id=tgt.id,
                                    relation_type="prerequisite",
                                    confidence_score=rel.confidence_score,
                                    validation_status="pending",
                                    validation_reason=rel.reasoning,
                                    created_by="ai",
                                )
                                db.add(edge_row)
                                all_doc_rels.append(edge_row)

                    for item in grounded.concepts:
                        src = concept_by_name.get(item.name.strip().lower())
                        if not src:
                            continue
                        for rel_name in item.related_concepts:
                            tgt = concept_by_name.get(rel_name.strip().lower())
                            if tgt and src.id != tgt.id:
                                key = (src.id, tgt.id, "related")
                                if key not in seen_edges:
                                    seen_edges.add(key)
                                    edge_row = ConceptRelationship(
                                        user_id=doc.user_id,
                                        source_concept_id=src.id,
                                        target_concept_id=tgt.id,
                                        relation_type="related",
                                        confidence_score=0.7,
                                        validation_status="pending",
                                        created_by="ai",
                                    )
                                    db.add(edge_row)
                                    all_doc_rels.append(edge_row)

                    if all_doc_rels:
                        db.flush()
                        graph_summary = validate_prerequisite_edges(
                            list(concept_by_name.values()),
                            all_doc_rels,
                        )
                        warnings.extend(graph_summary.warnings)

        except LLMNotConfiguredError as exc:
            ai_status = "skipped_no_api_key"
            ai_error = str(exc)
        except LLMRequestError as exc:
            ai_status = "failed"
            ai_error = f"AI concept extraction failed: {exc}"
        except Exception as exc:
            logger.exception("Unexpected concept extraction failure for document_id=%s", doc.id)
            ai_status = "failed"
            ai_error = f"AI concept extraction error: {exc}"

        completed_batches_n = sum(1 for b in final_batches if b.get("status") == "completed")
        failed_batches_n = sum(1 for b in final_batches if b.get("status") == "failed")
        batch_summary = {
            "total_batches": len(final_batches),
            "completed_batches": completed_batches_n,
            "failed_batches": failed_batches_n,
        }

        doc.extracted_metadata = {
            "headings": extracted_headings,
            "chapters": extracted_chapters,
            "warnings": warnings,
            "ai_concept_status": ai_status,
            "rejected_ungrounded_count": rejected_ungrounded,
            "extraction_batches": final_batches,
            "batch_summary": batch_summary,
        }

        if ai_status == "completed" and failed_batches_n == 0 and not warnings:
            doc.processing_status = "completed"
            doc.processing_error = None
        else:
            doc.processing_status = "partial" if ai_status != "completed" or failed_batches_n > 0 else "completed"
            combined_notes = [msg for msg in [ai_error, *warnings] if msg]
            doc.processing_error = " | ".join(combined_notes) if combined_notes else None

        db.commit()
