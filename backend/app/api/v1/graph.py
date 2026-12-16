import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.document import Concept, ConceptRelationship, Document, Topic
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.document import LearningObjectiveResponse
from app.schemas.knowledge_graph import (
    ConceptAncestorsResponse,
    ConceptDetailResponse,
    GraphEdgeResponse,
    GraphNodeResponse,
    GraphValidationSummaryResponse,
    KnowledgeGraphResponse,
    RelationshipCreateRequest,
    RelationshipUpdateRequest,
)
from app.services.knowledge_graph.graph_service import (
    build_layered_graph_view,
    check_edge_would_create_cycle,
    get_concept_ancestors_and_descendants,
    validate_prerequisite_edges,
)

router = APIRouter(prefix="/graph", tags=["Knowledge Graph"])


def _load_student_graph_data(
    user_id: uuid.UUID,
    db: Session,
    subject: str | None = None,
) -> tuple[list[Concept], list[ConceptRelationship], dict[uuid.UUID, str], dict[uuid.UUID, str], list[str]]:
    all_concepts = list(
        db.scalars(
            select(Concept)
            .options(selectinload(Concept.learning_objectives))
            .where(Concept.user_id == user_id)
            .order_by(Concept.created_at.asc())
        )
    )
    subjects = sorted({c.subject for c in all_concepts if c.subject})
    concepts = [c for c in all_concepts if not subject or c.subject == subject]
    concept_ids = {c.id for c in concepts}

    relationships = (
        list(
            db.scalars(
                select(ConceptRelationship).where(
                    ConceptRelationship.user_id == user_id,
                    ConceptRelationship.source_concept_id.in_(concept_ids),
                    ConceptRelationship.target_concept_id.in_(concept_ids),
                )
            )
        )
        if concept_ids
        else []
    )
    topics = list(db.scalars(select(Topic).where(Topic.user_id == user_id)))
    docs = list(db.scalars(select(Document).where(Document.user_id == user_id)))
    return (
        concepts,
        relationships,
        {t.id: t.name for t in topics},
        {d.id: d.title for d in docs},
        subjects,
    )


def _to_concept_detail(
    c: Concept,
    topic_map: dict[uuid.UUID, str],
    doc_map: dict[uuid.UUID, str],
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


@router.get("", response_model=KnowledgeGraphResponse)
def get_knowledge_graph(
    subject: str | None = Query(default=None),
    include_rejected: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> KnowledgeGraphResponse:
    """Build, validate, and return the student's NetworkX prerequisite knowledge graph."""
    concepts, relationships, topic_map, _, subjects = _load_student_graph_data(
        current_user.id, db, subject=subject
    )
    nodes, visible_rels, summary = build_layered_graph_view(
        concepts, relationships, include_rejected=include_rejected
    )
    db.commit()

    concept_name_map = {c.id: c.name for c in concepts}
    return KnowledgeGraphResponse(
        subjects=subjects,
        nodes=[
            GraphNodeResponse(
                id=n.concept.id,
                name=n.concept.name,
                subject=n.concept.subject,
                topic_name=topic_map.get(n.concept.topic_id) if n.concept.topic_id else None,
                subtopic=n.concept.subtopic,
                description=n.concept.description,
                difficulty_level=n.concept.difficulty_level,
                source_page_ref=n.concept.source_page_ref,
                is_verified=n.concept.is_verified,
                layer=n.layer,
                order_in_layer=n.order_in_layer,
                prerequisite_count=n.prerequisite_count,
                dependent_count=n.dependent_count,
            )
            for n in nodes
        ],
        edges=[
            GraphEdgeResponse(
                id=r.id,
                source_concept_id=r.source_concept_id,
                source_concept_name=concept_name_map.get(r.source_concept_id, ""),
                target_concept_id=r.target_concept_id,
                target_concept_name=concept_name_map.get(r.target_concept_id, ""),
                relation_type=r.relation_type,
                confidence_score=r.confidence_score,
                validation_status=r.validation_status,
                validation_reason=r.validation_reason,
                created_by=r.created_by,
            )
            for r in visible_rels
        ],
        validation=GraphValidationSummaryResponse(
            is_acyclic=summary.is_acyclic,
            validated_count=summary.validated_count,
            pending_count=summary.pending_count,
            rejected_count=summary.rejected_count,
            warnings=summary.warnings,
            topological_order=summary.topological_order,
        ),
    )


@router.post("/validate", response_model=GraphValidationSummaryResponse)
def revalidate_knowledge_graph(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GraphValidationSummaryResponse:
    """Explicitly run NetworkX cycle and prerequisite consistency validation."""
    concepts, relationships, _, _, _ = _load_student_graph_data(current_user.id, db)
    summary = validate_prerequisite_edges(concepts, relationships)
    db.commit()
    return GraphValidationSummaryResponse(
        is_acyclic=summary.is_acyclic,
        validated_count=summary.validated_count,
        pending_count=summary.pending_count,
        rejected_count=summary.rejected_count,
        warnings=summary.warnings,
        topological_order=summary.topological_order,
    )


@router.post("/relationships", response_model=GraphEdgeResponse, status_code=status.HTTP_201_CREATED)
def create_relationship(
    payload: RelationshipCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GraphEdgeResponse:
    """Add a student-verified prerequisite or related edge after NetworkX cycle verification."""
    if payload.source_concept_id == payload.target_concept_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A concept cannot be a prerequisite of itself.",
        )

    concepts, relationships, _, _, _ = _load_student_graph_data(current_user.id, db)
    concept_map = {c.id: c for c in concepts}
    if payload.source_concept_id not in concept_map or payload.target_concept_id not in concept_map:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source or target concept not found",
        )

    existing = db.scalar(
        select(ConceptRelationship).where(
            ConceptRelationship.user_id == current_user.id,
            ConceptRelationship.source_concept_id == payload.source_concept_id,
            ConceptRelationship.target_concept_id == payload.target_concept_id,
            ConceptRelationship.relation_type == payload.relation_type,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This relationship edge already exists.",
        )

    if payload.relation_type == "prerequisite" and check_edge_would_create_cycle(
        concepts, relationships, payload.source_concept_id, payload.target_concept_id
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Adding this prerequisite edge would create a cycle in the knowledge graph.",
        )

    edge = ConceptRelationship(
        user_id=current_user.id,
        source_concept_id=payload.source_concept_id,
        target_concept_id=payload.target_concept_id,
        relation_type=payload.relation_type,
        confidence_score=payload.confidence_score,
        validation_status="validated",
        validation_reason="Added and confirmed by student.",
        created_by="student",
    )
    db.add(edge)
    db.commit()
    db.refresh(edge)

    return GraphEdgeResponse(
        id=edge.id,
        source_concept_id=edge.source_concept_id,
        source_concept_name=concept_map[edge.source_concept_id].name,
        target_concept_id=edge.target_concept_id,
        target_concept_name=concept_map[edge.target_concept_id].name,
        relation_type=edge.relation_type,
        confidence_score=edge.confidence_score,
        validation_status=edge.validation_status,
        validation_reason=edge.validation_reason,
        created_by=edge.created_by,
    )


@router.patch("/relationships/{relationship_id}", response_model=GraphEdgeResponse)
def update_relationship_status(
    relationship_id: uuid.UUID,
    payload: RelationshipUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GraphEdgeResponse:
    """Confirm or reject a prerequisite/related edge with NetworkX cycle guard."""
    edge = db.scalar(
        select(ConceptRelationship).where(
            ConceptRelationship.id == relationship_id,
            ConceptRelationship.user_id == current_user.id,
        )
    )
    if edge is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Relationship edge not found",
        )

    concepts, relationships, _, _, _ = _load_student_graph_data(current_user.id, db)
    concept_map = {c.id: c for c in concepts}

    if (
        payload.validation_status == "validated"
        and edge.relation_type == "prerequisite"
        and check_edge_would_create_cycle(
            concepts,
            [r for r in relationships if r.id != edge.id],
            edge.source_concept_id,
            edge.target_concept_id,
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirming this prerequisite edge would create a cycle.",
        )

    edge.validation_status = payload.validation_status
    edge.validation_reason = payload.validation_reason or (
        "Confirmed by student." if payload.validation_status == "validated" else "Rejected by student."
    )
    db.commit()
    db.refresh(edge)

    return GraphEdgeResponse(
        id=edge.id,
        source_concept_id=edge.source_concept_id,
        source_concept_name=concept_map[edge.source_concept_id].name,
        target_concept_id=edge.target_concept_id,
        target_concept_name=concept_map[edge.target_concept_id].name,
        relation_type=edge.relation_type,
        confidence_score=edge.confidence_score,
        validation_status=edge.validation_status,
        validation_reason=edge.validation_reason,
        created_by=edge.created_by,
    )


@router.delete("/relationships/{relationship_id}", response_model=MessageResponse)
def delete_relationship(
    relationship_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete a concept relationship edge."""
    edge = db.scalar(
        select(ConceptRelationship).where(
            ConceptRelationship.id == relationship_id,
            ConceptRelationship.user_id == current_user.id,
        )
    )
    if edge is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Relationship edge not found",
        )
    db.delete(edge)
    db.commit()
    return MessageResponse(message="Relationship removed successfully")


@router.get("/concepts/{concept_id}/ancestors", response_model=ConceptAncestorsResponse)
def get_concept_ancestors(
    concept_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConceptAncestorsResponse:
    """Return ordered prerequisite foundation chain and dependent concepts."""
    concepts, relationships, topic_map, doc_map, _ = _load_student_graph_data(
        current_user.id, db
    )
    target = next((c for c in concepts if c.id == concept_id), None)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Concept not found",
        )

    chain = get_concept_ancestors_and_descendants(concepts, relationships, concept_id)
    return ConceptAncestorsResponse(
        concept_id=target.id,
        concept_name=target.name,
        ordered_prerequisites=[
            _to_concept_detail(c, topic_map, doc_map) for c in chain.ordered_prerequisites
        ],
        direct_prerequisites=[
            _to_concept_detail(c, topic_map, doc_map) for c in chain.direct_prerequisites
        ],
        dependents=[
            _to_concept_detail(c, topic_map, doc_map) for c in chain.dependents
        ],
    )
