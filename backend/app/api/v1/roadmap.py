import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.assessment import Assessment
from app.models.document import Concept, Topic
from app.models.mastery import ConceptMasteryState
from app.models.question import Question
from app.models.roadmap import LearningRecommendation
from app.models.user import User
from app.schemas.assessment import AssessmentSummaryResponse
from app.schemas.roadmap import (
    RoadmapItemResponse,
    RoadmapItemUpdateRequest,
    RoadmapSummaryResponse,
    SuggestedQuestionPreview,
)
from app.services.roadmap.generator import regenerate_learning_roadmap

router = APIRouter(prefix="/roadmap", tags=["Learning Roadmap"])


def _build_roadmap_response(db: Session, user_id: uuid.UUID) -> RoadmapSummaryResponse:
    latest_version = db.scalar(
        select(func.max(LearningRecommendation.roadmap_version)).where(
            LearningRecommendation.user_id == user_id
        )
    )
    if latest_version is None:
        return RoadmapSummaryResponse(
            roadmap_version=0,
            total_items=0,
            total_estimated_minutes=0,
            critical_count=0,
            completed_count=0,
            items=[],
        )

    rows = list(
        db.scalars(
            select(LearningRecommendation)
            .where(
                LearningRecommendation.user_id == user_id,
                LearningRecommendation.roadmap_version == latest_version,
            )
            .order_by(LearningRecommendation.priority_rank.asc())
        )
    )

    concepts = list(db.scalars(select(Concept).where(Concept.user_id == user_id)))
    c_map = {c.id: c for c in concepts}
    topics = list(db.scalars(select(Topic).where(Topic.user_id == user_id)))
    t_map = {t.id: t.name for t in topics}
    mastery_rows = list(
        db.scalars(select(ConceptMasteryState).where(ConceptMasteryState.user_id == user_id))
    )
    m_map = {m.concept_id: m.bkt_p_mastery for m in mastery_rows}

    all_q_ids: list[uuid.UUID] = []
    for r in rows:
        for qid in r.suggested_question_ids_json:
            try:
                all_q_ids.append(uuid.UUID(str(qid)))
            except ValueError:
                continue
    q_map = (
        {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(all_q_ids)))}
        if all_q_ids
        else {}
    )

    items: list[RoadmapItemResponse] = []
    for r in rows:
        c = c_map.get(r.concept_id)
        previews: list[SuggestedQuestionPreview] = []
        for qid_str in r.suggested_question_ids_json:
            try:
                q_obj = q_map.get(uuid.UUID(str(qid_str)))
                if q_obj:
                    previews.append(
                        SuggestedQuestionPreview(
                            id=q_obj.id,
                            question_type=q_obj.question_type,
                            bloom_level=q_obj.bloom_level,
                            difficulty=q_obj.difficulty,
                            prompt_text=q_obj.prompt_text,
                        )
                    )
            except ValueError:
                continue

        items.append(
            RoadmapItemResponse(
                id=r.id,
                roadmap_version=r.roadmap_version,
                concept_id=r.concept_id,
                concept_name=c.name if c else "Concept",
                subject=c.subject if c else None,
                topic_name=t_map.get(c.topic_id) if c and c.topic_id else None,
                bkt_p_mastery=m_map.get(r.concept_id),
                priority_rank=r.priority_rank,
                priority_level=r.priority_level,
                is_prerequisite=r.is_prerequisite,
                reason=r.reason,
                recommended_action=r.recommended_action,
                suggested_question_ids_json=r.suggested_question_ids_json,
                suggested_questions=previews,
                estimated_study_minutes=r.estimated_study_minutes,
                reassessment_due_at=r.reassessment_due_at,
                status=r.status,
            )
        )

    return RoadmapSummaryResponse(
        roadmap_version=int(latest_version),
        total_items=len(items),
        total_estimated_minutes=sum(i.estimated_study_minutes for i in items),
        critical_count=sum(1 for i in items if i.priority_level == "critical"),
        completed_count=sum(1 for i in items if i.status == "completed"),
        items=items,
    )


@router.get("", response_model=RoadmapSummaryResponse)
def get_learning_roadmap(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoadmapSummaryResponse:
    """Return the latest personalized prerequisite-first learning roadmap."""
    summary = _build_roadmap_response(db, current_user.id)
    if summary.total_items == 0:
        # Lazily generate initial roadmap if the student has concepts
        created = regenerate_learning_roadmap(db, current_user.id)
        if created:
            db.commit()
            summary = _build_roadmap_response(db, current_user.id)
    return summary


@router.post("/regenerate", response_model=RoadmapSummaryResponse)
def regenerate_roadmap_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoadmapSummaryResponse:
    """Recompute the personalized roadmap from latest mastery and root-cause evidence."""
    regenerate_learning_roadmap(db, current_user.id)
    db.commit()
    return _build_roadmap_response(db, current_user.id)


@router.patch("/items/{item_id}", response_model=RoadmapItemResponse)
def update_roadmap_item_status(
    item_id: uuid.UUID,
    payload: RoadmapItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoadmapItemResponse:
    """Mark a roadmap step pending, in_progress, or completed."""
    item = db.scalar(
        select(LearningRecommendation).where(
            LearningRecommendation.id == item_id,
            LearningRecommendation.user_id == current_user.id,
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Roadmap item not found",
        )
    item.status = payload.status
    db.commit()

    summary = _build_roadmap_response(db, current_user.id)
    for dto in summary.items:
        if dto.id == item.id:
            return dto
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Roadmap item not found")


@router.post("/items/{item_id}/reassess", response_model=AssessmentSummaryResponse, status_code=status.HTTP_201_CREATED)
def start_roadmap_reassessment(
    item_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssessmentSummaryResponse:
    """Launch a targeted reassessment session for a roadmap concept."""
    item = db.scalar(
        select(LearningRecommendation).where(
            LearningRecommendation.id == item_id,
            LearningRecommendation.user_id == current_user.id,
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Roadmap item not found",
        )
    concept = db.scalar(select(Concept).where(Concept.id == item.concept_id))
    assessment = Assessment(
        user_id=current_user.id,
        subject=concept.subject if concept else None,
        mode="reassessment",
        status="in_progress",
        target_concept_ids_json=[str(item.concept_id)],
        current_difficulty=concept.difficulty_level if concept else 2,
    )
    db.add(assessment)
    db.commit()
    db.refresh(assessment)

    return AssessmentSummaryResponse(
        id=assessment.id,
        subject=assessment.subject,
        mode=assessment.mode,
        status=assessment.status,
        current_difficulty=assessment.current_difficulty,
        response_count=0,
        average_score=None,
        started_at=assessment.started_at,
        completed_at=assessment.completed_at,
    )
