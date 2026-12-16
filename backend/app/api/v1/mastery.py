import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.document import Concept, Topic
from app.models.mastery import (
    ConceptMasteryHistory,
    ConceptMasteryState,
    Misconception,
)
from app.models.user import User
from app.schemas.mastery import (
    ConceptMasteryResponse,
    MasteryHistoryPointResponse,
    MisconceptionResponse,
)

router = APIRouter(prefix="/mastery", tags=["Mastery & Knowledge Tracing"])


def _band(bkt_p: float, attempts: int) -> str:
    if attempts == 0:
        return "unassessed"
    if bkt_p >= 0.75 and attempts >= 2:
        return "strong"
    if bkt_p >= 0.50:
        return "developing"
    return "weak"


@router.get("", response_model=list[ConceptMasteryResponse])
def list_concept_mastery(
    subject: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConceptMasteryResponse]:
    """Return rule-based and BKT mastery estimates per concept for the student."""
    c_stmt = select(Concept).where(Concept.user_id == current_user.id)
    if subject:
        c_stmt = c_stmt.where(Concept.subject == subject)
    concepts = list(db.scalars(c_stmt))
    concept_map = {c.id: c for c in concepts}
    if not concept_map:
        return []

    topics = list(db.scalars(select(Topic).where(Topic.user_id == current_user.id)))
    topic_map = {t.id: t.name for t in topics}

    states = list(
        db.scalars(
            select(ConceptMasteryState).where(
                ConceptMasteryState.user_id == current_user.id,
                ConceptMasteryState.concept_id.in_(list(concept_map.keys())),
            )
        )
    )
    states.sort(key=lambda s: s.bkt_p_mastery)

    results: list[ConceptMasteryResponse] = []
    for st in states:
        c = concept_map.get(st.concept_id)
        if c is None:
            continue
        results.append(
            ConceptMasteryResponse(
                id=st.id,
                concept_id=st.concept_id,
                concept_name=c.name,
                subject=c.subject,
                topic_name=topic_map.get(c.topic_id) if c.topic_id else None,
                rule_based_score=st.rule_based_score,
                bkt_p_mastery=st.bkt_p_mastery,
                bkt_p_init=st.bkt_p_init,
                bkt_p_learn=st.bkt_p_learn,
                bkt_p_guess=st.bkt_p_guess,
                bkt_p_slip=st.bkt_p_slip,
                total_attempts=st.total_attempts,
                correct_attempts=st.correct_attempts,
                mastery_band=_band(st.bkt_p_mastery, st.total_attempts),
                last_assessed_at=st.last_assessed_at,
            )
        )
    return results


@router.get("/concepts/{concept_id}/history", response_model=list[MasteryHistoryPointResponse])
def get_concept_mastery_history(
    concept_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MasteryHistoryPointResponse]:
    """Return append-only historical mastery snapshots for a concept."""
    concept = db.scalar(
        select(Concept).where(Concept.id == concept_id, Concept.user_id == current_user.id)
    )
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Concept not found",
        )

    rows = list(
        db.scalars(
            select(ConceptMasteryHistory)
            .where(
                ConceptMasteryHistory.user_id == current_user.id,
                ConceptMasteryHistory.concept_id == concept_id,
            )
            .order_by(ConceptMasteryHistory.recorded_at.asc())
        )
    )
    return [MasteryHistoryPointResponse.model_validate(r) for r in rows]


@router.get("/misconceptions", response_model=list[MisconceptionResponse])
def list_misconceptions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MisconceptionResponse]:
    """List recorded misconceptions ordered by frequency."""
    concepts = list(db.scalars(select(Concept).where(Concept.user_id == current_user.id)))
    c_map = {c.id: c.name for c in concepts}
    rows = list(
        db.scalars(
            select(Misconception)
            .where(Misconception.user_id == current_user.id)
            .order_by(Misconception.occurrence_count.desc(), Misconception.last_seen_at.desc())
        )
    )
    return [
        MisconceptionResponse(
            id=m.id,
            concept_id=m.concept_id,
            concept_name=c_map.get(m.concept_id, "Concept"),
            description=m.description,
            occurrence_count=m.occurrence_count,
            status=m.status,
            first_seen_at=m.first_seen_at,
            last_seen_at=m.last_seen_at,
        )
        for m in rows
    ]
