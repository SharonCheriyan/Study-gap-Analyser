import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.assessment import Assessment
from app.models.document import Concept
from app.models.mastery import Misconception, RootCauseFinding
from app.models.user import User
from app.schemas.assessment import AssessmentSummaryResponse
from app.schemas.mastery import (
    MisconceptionResponse,
    RootCauseFindingResponse,
    RootCauseOverviewResponse,
)
from app.services.root_cause.analyzer import refresh_root_cause_findings

router = APIRouter(prefix="/root-cause", tags=["Root-Cause Analysis"])


def _build_overview(user_id: uuid.UUID, db: Session) -> RootCauseOverviewResponse:
    concepts = list(db.scalars(select(Concept).where(Concept.user_id == user_id)))
    c_map = {c.id: c.name for c in concepts}

    findings = list(
        db.scalars(
            select(RootCauseFinding)
            .where(
                RootCauseFinding.user_id == user_id,
                RootCauseFinding.finding_status != "dismissed",
            )
            .order_by(RootCauseFinding.confidence_level.desc(), RootCauseFinding.updated_at.desc())
        )
    )
    miscs = list(
        db.scalars(
            select(Misconception)
            .where(Misconception.user_id == user_id, Misconception.status == "active")
            .order_by(Misconception.occurrence_count.desc())
        )
    )

    confirmed: list[RootCauseFindingResponse] = []
    hypotheses: list[RootCauseFindingResponse] = []
    for f in findings:
        dto = RootCauseFindingResponse(
            id=f.id,
            weak_concept_id=f.weak_concept_id,
            weak_concept_name=c_map.get(f.weak_concept_id, "Concept"),
            root_cause_concept_id=f.root_cause_concept_id,
            root_cause_concept_name=c_map.get(f.root_cause_concept_id, "Prerequisite"),
            finding_status=f.finding_status,
            evidence_count=f.evidence_count,
            supporting_evidence_json=f.supporting_evidence_json,
            confidence_level=f.confidence_level,
            recommended_action=f.recommended_action,
            updated_at=f.updated_at,
        )
        if f.finding_status == "confirmed":
            confirmed.append(dto)
        else:
            hypotheses.append(dto)

    return RootCauseOverviewResponse(
        confirmed_findings=confirmed,
        hypotheses=hypotheses,
        active_misconceptions=[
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
            for m in miscs
        ],
    )


@router.get("/findings", response_model=RootCauseOverviewResponse)
def get_root_cause_findings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RootCauseOverviewResponse:
    """Return confirmed root-cause diagnoses separated from unconfirmed hypotheses."""
    return _build_overview(current_user.id, db)


@router.post("/analyze", response_model=RootCauseOverviewResponse)
def run_root_cause_analysis(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RootCauseOverviewResponse:
    """Re-run NetworkX multi-evidence root-cause analysis on latest mastery & response data."""
    refresh_root_cause_findings(db, current_user.id)
    db.commit()
    return _build_overview(current_user.id, db)


@router.post("/findings/{finding_id}/probe", response_model=AssessmentSummaryResponse, status_code=status.HTTP_201_CREATED)
def start_targeted_probe(
    finding_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssessmentSummaryResponse:
    """Start a targeted diagnostic assessment probing the suspected prerequisite concept."""
    finding = db.scalar(
        select(RootCauseFinding).where(
            RootCauseFinding.id == finding_id,
            RootCauseFinding.user_id == current_user.id,
        )
    )
    if finding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Root-cause finding not found",
        )

    prereq = db.scalar(
        select(Concept).where(
            Concept.id == finding.root_cause_concept_id,
            Concept.user_id == current_user.id,
        )
    )
    assessment = Assessment(
        user_id=current_user.id,
        subject=prereq.subject if prereq else None,
        mode="diagnostic",
        status="in_progress",
        target_concept_ids_json=[str(finding.root_cause_concept_id)],
        current_difficulty=prereq.difficulty_level if prereq else 2,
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
