import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.api.deps import get_current_user, get_session_factory
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.db.session import get_db
from app.models.document import (
    Concept,
    ConceptRelationship,
    Document,
    DocumentChunk,
    Topic,
)
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.document import (
    BatchSummaryResponse,
    ConceptRelationshipResponse,
    DocumentChunkPreviewResponse,
    DocumentExtractedContentResponse,
    DocumentSearchHitResponse,
    DocumentSummaryResponse,
    ExtractedConceptResponse,
    ExtractedTopicResponse,
    ExtractionBatchStatusResponse,
    LearningObjectiveResponse,
)
from app.services.documents.pipeline import run_document_processing
from app.services.documents.search import semantic_search_chunks
from app.services.documents.storage import DocumentStorage
from app.services.documents.validator import validate_upload_bytes

router = APIRouter(prefix="/documents", tags=["Documents"])


def _build_document_summary(
    doc: Document,
    topic_count: int,
    concept_count: int,
    duplicate_detected: bool = False,
    duplicate_message: str | None = None,
) -> DocumentSummaryResponse:
    meta = doc.extracted_metadata or {}
    raw_batch_summary = meta.get("batch_summary")
    batch_summary = (
        BatchSummaryResponse(**raw_batch_summary)
        if isinstance(raw_batch_summary, dict)
        else None
    )
    return DocumentSummaryResponse(
        id=doc.id,
        subject=doc.subject,
        title=doc.title,
        doc_type=doc.doc_type,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        ocr_used=doc.ocr_used,
        processing_status=doc.processing_status,
        processing_error=doc.processing_error,
        topic_count=topic_count,
        concept_count=concept_count,
        ai_concept_status=meta.get("ai_concept_status"),
        duplicate_detected=duplicate_detected,
        duplicate_message=duplicate_message,
        batch_summary=batch_summary,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _get_owned_document(
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    db: Session,
) -> Document:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user_id)
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    return doc


@router.post(
    "/upload",
    response_model=DocumentSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("20/minute")
async def upload_document(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    subject: str | None = Form(default=None),
    doc_type: str | None = Form(default=None),
    replace_existing: bool = Form(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> DocumentSummaryResponse:
    """Validate, deduplicate by SHA-256, store securely, and queue a study document for extraction."""
    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
        )

    validated = validate_upload_bytes(
        filename=file.filename,
        content=raw_bytes,
        max_upload_size_mb=settings.max_upload_size_mb,
        requested_doc_type=doc_type,
    )

    clean_subject = subject.strip()[:120] if subject and subject.strip() else None

    existing_matches = list(
        db.scalars(
            select(Document)
            .where(
                Document.user_id == current_user.id,
                Document.sha256_hash == validated.sha256_hash,
                Document.processing_status != "failed",
            )
            .order_by(Document.created_at.asc())
        )
    )
    if existing_matches:
        match_ids = [d.id for d in existing_matches]
        topic_counts = dict(
            db.execute(
                select(Topic.document_id, func.count(Topic.id))
                .where(Topic.document_id.in_(match_ids), Topic.user_id == current_user.id)
                .group_by(Topic.document_id)
            ).all()
        )
        concept_counts = dict(
            db.execute(
                select(Concept.source_document_id, func.count(Concept.id))
                .where(
                    Concept.source_document_id.in_(match_ids),
                    Concept.user_id == current_user.id,
                )
                .group_by(Concept.source_document_id)
            ).all()
        )
        existing_doc = max(
            existing_matches,
            key=lambda d: (int(concept_counts.get(d.id, 0)), d.processing_status == "completed"),
        )
        t_cnt = int(topic_counts.get(existing_doc.id, 0))
        c_cnt = int(concept_counts.get(existing_doc.id, 0))

        if not replace_existing:
            return _build_document_summary(
                existing_doc,
                topic_count=t_cnt,
                concept_count=c_cnt,
                duplicate_detected=True,
                duplicate_message=(
                    f"Identical file '{existing_doc.original_filename}' already exists; "
                    "returning existing study material without creating a duplicate."
                ),
            )

        if clean_subject:
            existing_doc.subject = clean_subject
        existing_doc.processing_status = "pending"
        existing_doc.processing_error = None
        db.commit()
        db.refresh(existing_doc)
        background_tasks.add_task(
            run_document_processing,
            existing_doc.id,
            session_factory,
            replace_existing=True,
        )
        return _build_document_summary(
            existing_doc,
            topic_count=t_cnt,
            concept_count=c_cnt,
            duplicate_detected=True,
            duplicate_message=(
                f"Existing '{existing_doc.original_filename}' queued for replacement reprocessing."
            ),
        )

    storage = DocumentStorage.from_settings(settings)
    storage_key = storage.save_bytes(
        user_id=current_user.id,
        extension=validated.extension,
        content=validated.content,
    )

    doc = Document(
        user_id=current_user.id,
        subject=clean_subject,
        title=Path(validated.original_filename).stem[:280],
        doc_type=validated.doc_type,
        original_filename=validated.original_filename,
        storage_key=storage_key,
        mime_type=validated.mime_type,
        file_size_bytes=validated.file_size_bytes,
        sha256_hash=validated.sha256_hash,
        page_count=0,
        ocr_used=False,
        processing_status="pending",
        processing_error=None,
        extracted_metadata={},
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    background_tasks.add_task(run_document_processing, doc.id, session_factory)

    return _build_document_summary(doc, topic_count=0, concept_count=0)


@router.get("", response_model=list[DocumentSummaryResponse])
def list_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentSummaryResponse]:
    """List all uploaded documents belonging to the authenticated student."""
    docs = list(
        db.scalars(
            select(Document)
            .where(Document.user_id == current_user.id)
            .order_by(Document.created_at.desc())
        )
    )
    if not docs:
        return []

    doc_ids = [d.id for d in docs]
    topic_counts = dict(
        db.execute(
            select(Topic.document_id, func.count(Topic.id))
            .where(Topic.document_id.in_(doc_ids), Topic.user_id == current_user.id)
            .group_by(Topic.document_id)
        ).all()
    )
    concept_counts = dict(
        db.execute(
            select(Concept.source_document_id, func.count(Concept.id))
            .where(
                Concept.source_document_id.in_(doc_ids),
                Concept.user_id == current_user.id,
            )
            .group_by(Concept.source_document_id)
        ).all()
    )

    return [
        _build_document_summary(
            d,
            topic_count=int(topic_counts.get(d.id, 0)),
            concept_count=int(concept_counts.get(d.id, 0)),
        )
        for d in docs
    ]


@router.get("/search", response_model=list[DocumentSearchHitResponse])
def search_documents(
    q: str = Query(min_length=2, max_length=500),
    limit: int = Query(default=8, ge=1, le=25),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentSearchHitResponse]:
    """Semantic search over the authenticated student's uploaded study chunks."""
    hits = semantic_search_chunks(
        db=db,
        user_id=current_user.id,
        query=q,
        limit=limit,
    )
    return [
        DocumentSearchHitResponse(
            chunk_id=h.chunk_id,
            document_id=h.document_id,
            document_title=h.document_title,
            page_or_slide_number=h.page_or_slide_number,
            section_heading=h.section_heading,
            content=h.content,
            similarity=h.similarity,
            search_mode=h.search_mode,
        )
        for h in hits
    ]


@router.get("/{document_id}", response_model=DocumentSummaryResponse)
def get_document_status(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentSummaryResponse:
    """Fetch metadata and current processing status for a student's document."""
    doc = _get_owned_document(document_id, current_user.id, db)
    topic_count = int(
        db.scalar(
            select(func.count(Topic.id)).where(
                Topic.document_id == doc.id, Topic.user_id == current_user.id
            )
        )
        or 0
    )
    concept_count = int(
        db.scalar(
            select(func.count(Concept.id)).where(
                Concept.source_document_id == doc.id, Concept.user_id == current_user.id
            )
        )
        or 0
    )
    return _build_document_summary(doc, topic_count=topic_count, concept_count=concept_count)


@router.get("/{document_id}/extracted", response_model=DocumentExtractedContentResponse)
def get_extracted_document_content(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentExtractedContentResponse:
    """Return extracted topics, concepts, definitions, formulas, objectives, relationships, and text chunks."""
    doc = _get_owned_document(document_id, current_user.id, db)

    topics = list(
        db.scalars(
            select(Topic)
            .where(Topic.document_id == doc.id, Topic.user_id == current_user.id)
            .order_by(Topic.page_start.asc().nullslast(), Topic.created_at.asc())
        )
    )
    concepts = list(
        db.scalars(
            select(Concept)
            .options(selectinload(Concept.learning_objectives))
            .where(
                Concept.source_document_id == doc.id,
                Concept.user_id == current_user.id,
            )
            .order_by(Concept.created_at.asc())
        )
    )
    chunks = list(
        db.scalars(
            select(DocumentChunk)
            .where(
                DocumentChunk.document_id == doc.id,
                DocumentChunk.user_id == current_user.id,
            )
            .order_by(DocumentChunk.chunk_index.asc())
        )
    )

    topic_map = {t.id: t.name for t in topics}
    concept_counts_by_topic: dict[uuid.UUID, int] = {}
    for c in concepts:
        if c.topic_id is not None:
            concept_counts_by_topic[c.topic_id] = concept_counts_by_topic.get(c.topic_id, 0) + 1

    concept_ids = [c.id for c in concepts]
    concept_name_map = {c.id: c.name for c in concepts}
    relationships: list[ConceptRelationshipResponse] = []
    prereq_map: dict[uuid.UUID, list[uuid.UUID]] = {}
    if concept_ids:
        rel_rows = list(
            db.scalars(
                select(ConceptRelationship).where(
                    ConceptRelationship.user_id == current_user.id,
                    ConceptRelationship.source_concept_id.in_(concept_ids),
                    ConceptRelationship.target_concept_id.in_(concept_ids),
                )
            )
        )
        for rel in rel_rows:
            if rel.relation_type == "prerequisite" and rel.validation_status != "rejected":
                prereq_map.setdefault(rel.target_concept_id, []).append(rel.source_concept_id)
            relationships.append(
                ConceptRelationshipResponse(
                    id=rel.id,
                    source_concept_id=rel.source_concept_id,
                    source_concept_name=concept_name_map.get(rel.source_concept_id, ""),
                    target_concept_id=rel.target_concept_id,
                    target_concept_name=concept_name_map.get(rel.target_concept_id, ""),
                    relation_type=rel.relation_type,
                    confidence_score=rel.confidence_score,
                    validation_status=rel.validation_status,
                    validation_reason=rel.validation_reason,
                )
            )

    meta = doc.extracted_metadata or {}
    raw_batches = [
        ExtractionBatchStatusResponse(**b)
        for b in meta.get("extraction_batches", [])
        if isinstance(b, dict)
    ]
    raw_batch_summary = meta.get("batch_summary")
    batch_summary = (
        BatchSummaryResponse(**raw_batch_summary)
        if isinstance(raw_batch_summary, dict)
        else None
    )
    summary = _build_document_summary(doc, topic_count=len(topics), concept_count=len(concepts))

    return DocumentExtractedContentResponse(
        document=summary,
        headings=list(meta.get("headings", [])),
        chapters=list(meta.get("chapters", [])),
        warnings=list(meta.get("warnings", [])),
        extraction_batches=raw_batches,
        batch_summary=batch_summary,
        topics=[
            ExtractedTopicResponse(
                id=t.id,
                name=t.name,
                subject=t.subject,
                page_start=t.page_start,
                page_end=t.page_end,
                review_status=t.review_status,
                concept_count=concept_counts_by_topic.get(t.id, 0),
            )
            for t in topics
        ],
        concepts=[
            ExtractedConceptResponse(
                id=c.id,
                topic_id=c.topic_id,
                topic_name=topic_map.get(c.topic_id) if c.topic_id else None,
                name=c.name,
                subtopic=c.subtopic,
                description=c.description,
                definitions_json=c.definitions_json,
                formulas_json=c.formulas_json,
                examples_json=c.examples_json,
                difficulty_level=c.difficulty_level,
                source_page_ref=c.source_page_ref,
                source_excerpt=c.source_excerpt,
                is_verified=c.is_verified,
                prerequisite_concept_ids=prereq_map.get(c.id, []),
                learning_objectives=[
                    LearningObjectiveResponse(
                        id=obj.id,
                        objective_text=obj.objective_text,
                        bloom_level=obj.bloom_level,
                        source_reference=obj.source_reference,
                    )
                    for obj in c.learning_objectives
                ],
            )
            for c in concepts
        ],
        relationships=relationships,
        chunks=[
            DocumentChunkPreviewResponse(
                id=ch.id,
                page_or_slide_number=ch.page_or_slide_number,
                section_heading=ch.section_heading,
                chunk_index=ch.chunk_index,
                content=ch.content,
                content_type=ch.content_type,
            )
            for ch in chunks
        ],
    )


@router.post("/{document_id}/reprocess", response_model=DocumentSummaryResponse)
def reprocess_document(
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    retry_failed_only: bool = Query(default=False),
    replace_existing: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> DocumentSummaryResponse:
    """Re-run extraction or retry failed batches while preserving existing concepts unless replaced."""
    doc = _get_owned_document(document_id, current_user.id, db)
    topic_count = int(
        db.scalar(
            select(func.count(Topic.id)).where(
                Topic.document_id == doc.id, Topic.user_id == current_user.id
            )
        )
        or 0
    )
    concept_count = int(
        db.scalar(
            select(func.count(Concept.id)).where(
                Concept.source_document_id == doc.id, Concept.user_id == current_user.id
            )
        )
        or 0
    )
    doc.processing_status = "pending"
    doc.processing_error = None
    db.commit()
    db.refresh(doc)

    background_tasks.add_task(
        run_document_processing,
        doc.id,
        session_factory,
        retry_failed_only=retry_failed_only,
        replace_existing=replace_existing,
    )
    return _build_document_summary(doc, topic_count=topic_count, concept_count=concept_count)


@router.delete("/{document_id}", response_model=MessageResponse)
def delete_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete an uploaded document, its extracted entities, and stored file."""
    doc = _get_owned_document(document_id, current_user.id, db)
    storage = DocumentStorage.from_settings(get_settings())
    storage_key = doc.storage_key

    db.delete(doc)
    db.commit()
    storage.delete_file(storage_key)

    return MessageResponse(message="Document and extracted study data deleted successfully")
