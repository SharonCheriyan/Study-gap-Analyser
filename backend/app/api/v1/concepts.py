import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.document import (
    Concept,
    ConceptRelationship,
    Document,
    LearningObjective,
    Topic,
)
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.document import ExtractedTopicResponse, LearningObjectiveResponse
from app.schemas.knowledge_graph import (
    ConceptCreateRequest,
    ConceptDetailResponse,
    ConceptMergeRequest,
    ConceptUpdateRequest,
    ConflictingMaterialResponse,
    CurriculumAnalysisResponse,
    DuplicateConceptResponse,
    DuplicateTopicResponse,
    TopicUpdateRequest,
)
from app.services.curriculum.conflict_detector import (
    analyze_curriculum_duplicates_and_conflicts,
)

router = APIRouter(prefix="/concepts", tags=["Concepts & Curriculum Review"])


def _load_prereq_map(
    user_id: uuid.UUID,
    concept_ids: list[uuid.UUID],
    db: Session,
) -> dict[uuid.UUID, list[uuid.UUID]]:
    if not concept_ids:
        return {}
    rels = list(
        db.scalars(
            select(ConceptRelationship).where(
                ConceptRelationship.user_id == user_id,
                ConceptRelationship.relation_type == "prerequisite",
                ConceptRelationship.validation_status != "rejected",
                ConceptRelationship.target_concept_id.in_(concept_ids),
            )
        )
    )
    prereq_map: dict[uuid.UUID, list[uuid.UUID]] = {}
    for rel in rels:
        prereq_map.setdefault(rel.target_concept_id, []).append(rel.source_concept_id)
    return prereq_map


def _to_concept_detail(
    c: Concept,
    topic_map: dict[uuid.UUID, str],
    doc_map: dict[uuid.UUID, str],
    prereq_map: dict[uuid.UUID, list[uuid.UUID]] | None = None,
) -> ConceptDetailResponse:
    return ConceptDetailResponse(
        id=c.id,
        topic_id=c.topic_id,
        topic_name=topic_map.get(c.topic_id) if c.topic_id else None,
        source_document_id=c.source_document_id,
        source_document_title=doc_map.get(c.source_document_id),
        subject=c.subject,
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
        prerequisite_concept_ids=(prereq_map or {}).get(c.id, []),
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


def _get_owned_concept(concept_id: uuid.UUID, user_id: uuid.UUID, db: Session) -> Concept:
    concept = db.scalar(
        select(Concept)
        .options(selectinload(Concept.learning_objectives))
        .where(Concept.id == concept_id, Concept.user_id == user_id)
    )
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Concept not found",
        )
    return concept


@router.get("", response_model=list[ConceptDetailResponse])
def list_concepts(
    subject: str | None = Query(default=None),
    document_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConceptDetailResponse]:
    """List extracted/curated concepts belonging to the authenticated student."""
    stmt = (
        select(Concept)
        .options(selectinload(Concept.learning_objectives))
        .where(Concept.user_id == current_user.id)
    )
    if subject:
        stmt = stmt.where(Concept.subject == subject)
    if document_id:
        stmt = stmt.where(Concept.source_document_id == document_id)
    concepts = list(db.scalars(stmt.order_by(Concept.created_at.asc())))

    topics = list(db.scalars(select(Topic).where(Topic.user_id == current_user.id)))
    docs = list(db.scalars(select(Document).where(Document.user_id == current_user.id)))
    topic_map = {t.id: t.name for t in topics}
    doc_map = {d.id: d.title for d in docs}
    prereq_map = _load_prereq_map(current_user.id, [c.id for c in concepts], db)

    return [_to_concept_detail(c, topic_map, doc_map, prereq_map) for c in concepts]


@router.get("/analysis", response_model=CurriculumAnalysisResponse)
def analyze_duplicates_and_conflicts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CurriculumAnalysisResponse:
    """Detect duplicate topics/concepts and conflicting definitions/formulas across materials."""
    topics = list(
        db.scalars(
            select(Topic)
            .where(Topic.user_id == current_user.id)
            .order_by(Topic.created_at.asc())
        )
    )
    concepts = list(
        db.scalars(
            select(Concept)
            .where(Concept.user_id == current_user.id)
            .order_by(Concept.created_at.asc())
        )
    )
    report = analyze_curriculum_duplicates_and_conflicts(topics, concepts)
    return CurriculumAnalysisResponse(
        duplicate_topics=[
            DuplicateTopicResponse(**vars(item)) for item in report.duplicate_topics
        ],
        duplicate_concepts=[
            DuplicateConceptResponse(**vars(item)) for item in report.duplicate_concepts
        ],
        conflicting_concepts=[
            ConflictingMaterialResponse(**vars(item)) for item in report.conflicting_concepts
        ],
    )


@router.post("", response_model=ConceptDetailResponse, status_code=status.HTTP_201_CREATED)
def create_concept(
    payload: ConceptCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConceptDetailResponse:
    """Allow a student to add a verified concept anchored to one of their uploaded documents."""
    doc = db.scalar(
        select(Document).where(
            Document.id == payload.source_document_id,
            Document.user_id == current_user.id,
        )
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source document not found",
        )

    topic_name: str | None = None
    if payload.topic_id is not None:
        topic = db.scalar(
            select(Topic).where(
                Topic.id == payload.topic_id,
                Topic.user_id == current_user.id,
            )
        )
        if topic is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Topic not found",
            )
        topic_name = topic.name

    concept = Concept(
        user_id=current_user.id,
        topic_id=payload.topic_id,
        source_document_id=doc.id,
        subject=payload.subject or doc.subject,
        name=payload.name.strip(),
        subtopic=payload.subtopic.strip() if payload.subtopic else None,
        description=payload.description.strip(),
        definitions_json=[d.strip() for d in payload.definitions_json if d.strip()],
        formulas_json=[f.strip() for f in payload.formulas_json if f.strip()],
        examples_json=[e.strip() for e in payload.examples_json if e.strip()],
        difficulty_level=payload.difficulty_level,
        source_page_ref=payload.source_page_ref,
        source_excerpt=payload.source_excerpt,
        is_verified=True,
    )
    db.add(concept)
    db.flush()

    if payload.prerequisite_concept_ids:
        unique_prereq_ids = list(dict.fromkeys(payload.prerequisite_concept_ids))
        found_prereqs = list(
            db.scalars(
                select(Concept).where(
                    Concept.id.in_(unique_prereq_ids),
                    Concept.user_id == current_user.id,
                )
            )
        )
        found_ids = {p.id for p in found_prereqs}
        missing = [str(pid) for pid in unique_prereq_ids if pid not in found_ids]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Referenced prerequisite concept(s) do not exist: {', '.join(missing)}",
            )
        for pid in unique_prereq_ids:
            if pid != concept.id:
                db.add(
                    ConceptRelationship(
                        user_id=current_user.id,
                        source_concept_id=pid,
                        target_concept_id=concept.id,
                        relation_type="prerequisite",
                        confidence_score=1.0,
                        validation_status="validated",
                        validation_reason="Declared as prerequisite by student.",
                        created_by="student",
                    )
                )

    for obj_text in payload.learning_objectives:
        cleaned = obj_text.strip()
        if cleaned:
            db.add(
                LearningObjective(
                    user_id=current_user.id,
                    concept_id=concept.id,
                    objective_text=cleaned,
                    bloom_level=2,
                    source_reference=payload.source_page_ref,
                )
            )

    db.commit()
    db.refresh(concept)
    concept = _get_owned_concept(concept.id, current_user.id, db)
    prereq_map = _load_prereq_map(current_user.id, [concept.id], db)

    return _to_concept_detail(
        concept,
        topic_map={payload.topic_id: topic_name} if payload.topic_id and topic_name else {},
        doc_map={doc.id: doc.title},
        prereq_map=prereq_map,
    )


def _get_owned_topic(
    topic_id: uuid.UUID,
    user_id: uuid.UUID,
    db: Session,
) -> Topic:
    topic = db.scalar(
        select(Topic).where(Topic.id == topic_id, Topic.user_id == user_id)
    )
    if topic is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Topic not found",
        )
    return topic


@router.patch("/topics/{topic_id}", response_model=ExtractedTopicResponse)
def update_topic(
    topic_id: uuid.UUID,
    payload: TopicUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractedTopicResponse:
    """Rename, re-tag, verify, or reject an extracted topic."""
    topic = _get_owned_topic(topic_id, current_user.id, db)
    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(topic, field_name, value)
    db.commit()
    db.refresh(topic)
    concept_count = int(
        db.scalar(
            select(func.count(Concept.id)).where(
                Concept.topic_id == topic.id,
                Concept.user_id == current_user.id,
            )
        )
        or 0
    )
    return ExtractedTopicResponse(
        id=topic.id,
        name=topic.name,
        subject=topic.subject,
        page_start=topic.page_start,
        page_end=topic.page_end,
        review_status=topic.review_status,
        concept_count=concept_count,
    )


@router.delete("/topics/{topic_id}", response_model=MessageResponse)
def delete_topic(
    topic_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete an extracted topic while detaching any child concepts."""
    topic = _get_owned_topic(topic_id, current_user.id, db)
    db.delete(topic)
    db.commit()
    return MessageResponse(message="Topic removed successfully")


@router.patch("/{concept_id}", response_model=ConceptDetailResponse)
def update_concept(
    concept_id: uuid.UUID,
    payload: ConceptUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConceptDetailResponse:
    """Edit or verify an extracted concept."""
    concept = _get_owned_concept(concept_id, current_user.id, db)
    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        setattr(concept, field_name, value)
    db.commit()
    concept = _get_owned_concept(concept_id, current_user.id, db)

    topics = list(db.scalars(select(Topic).where(Topic.user_id == current_user.id)))
    docs = list(db.scalars(select(Document).where(Document.user_id == current_user.id)))
    prereq_map = _load_prereq_map(current_user.id, [concept.id], db)
    return _to_concept_detail(
        concept,
        topic_map={t.id: t.name for t in topics},
        doc_map={d.id: d.title for d in docs},
        prereq_map=prereq_map,
    )


@router.delete("/{concept_id}", response_model=MessageResponse)
def delete_concept(
    concept_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete an incorrectly extracted concept and its incident relationships."""
    concept = _get_owned_concept(concept_id, current_user.id, db)
    db.delete(concept)
    db.commit()
    return MessageResponse(message="Concept removed successfully")


@router.post("/{concept_id}/merge", response_model=ConceptDetailResponse)
def merge_duplicate_concept(
    concept_id: uuid.UUID,
    payload: ConceptMergeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConceptDetailResponse:
    """Merge a duplicate concept into target_concept_id and re-point objectives & edges."""
    if concept_id == payload.target_concept_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot merge a concept into itself",
        )

    source = _get_owned_concept(concept_id, current_user.id, db)
    target = _get_owned_concept(payload.target_concept_id, current_user.id, db)

    def _merge_lists(existing: list[str], incoming: list[str]) -> list[str]:
        seen = {item.strip().lower() for item in existing}
        merged = list(existing)
        for item in incoming:
            norm = item.strip().lower()
            if norm and norm not in seen:
                seen.add(norm)
                merged.append(item)
        return merged

    target.definitions_json = _merge_lists(target.definitions_json, source.definitions_json)
    target.formulas_json = _merge_lists(target.formulas_json, source.formulas_json)
    target.examples_json = _merge_lists(target.examples_json, source.examples_json)
    if source.is_verified:
        target.is_verified = True

    # Transfer learning objectives
    for obj in list(source.learning_objectives):
        obj.concept_id = target.id

    # Re-point relationships safely without creating self-loops or duplicate constraint errors
    incident_rels = list(
        db.scalars(
            select(ConceptRelationship).where(
                ConceptRelationship.user_id == current_user.id,
                (ConceptRelationship.source_concept_id == source.id)
                | (ConceptRelationship.target_concept_id == source.id),
            )
        )
    )
    existing_target_edges = {
        (r.source_concept_id, r.target_concept_id, r.relation_type)
        for r in db.scalars(
            select(ConceptRelationship).where(
                ConceptRelationship.user_id == current_user.id,
                (ConceptRelationship.source_concept_id == target.id)
                | (ConceptRelationship.target_concept_id == target.id),
            )
        )
    }

    for rel in incident_rels:
        new_src = target.id if rel.source_concept_id == source.id else rel.source_concept_id
        new_tgt = target.id if rel.target_concept_id == source.id else rel.target_concept_id
        if new_src == new_tgt or (new_src, new_tgt, rel.relation_type) in existing_target_edges:
            db.delete(rel)
        else:
            rel.source_concept_id = new_src
            rel.target_concept_id = new_tgt
            existing_target_edges.add((new_src, new_tgt, rel.relation_type))

    db.flush()
    db.delete(source)
    db.commit()

    merged_target = _get_owned_concept(target.id, current_user.id, db)
    topics = list(db.scalars(select(Topic).where(Topic.user_id == current_user.id)))
    docs = list(db.scalars(select(Document).where(Document.user_id == current_user.id)))
    prereq_map = _load_prereq_map(current_user.id, [merged_target.id], db)
    return _to_concept_detail(
        merged_target,
        topic_map={t.id: t.name for t in topics},
        doc_map={d.id: d.title for d in docs},
        prereq_map=prereq_map,
    )
