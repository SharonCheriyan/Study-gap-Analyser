import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.assessment import Assessment, EvaluationResult, StudentResponse
from app.models.document import Concept
from app.models.question import Question
from app.models.user import User
from app.schemas.assessment import (
    AssessmentCreateRequest,
    AssessmentDetailResponse,
    AssessmentQuestionDeliveryResponse,
    AssessmentResponseDetail,
    AssessmentSummaryResponse,
    EvaluationResultResponse,
    NextQuestionResponse,
    SubmitResponseRequest,
    SubmitResponseResult,
)
from app.services.assessment.adaptive_selector import select_next_adaptive_question
from app.services.assessment.graders import (
    SandboxUnavailableError,
    evaluate_student_response,
)
from app.services.llm.client import LLMNotConfiguredError, LLMRequestError

router = APIRouter(prefix="/assessments", tags=["Adaptive Assessments"])


def _get_owned_assessment(
    assessment_id: uuid.UUID,
    user_id: uuid.UUID,
    db: Session,
) -> Assessment:
    assessment = db.scalar(
        select(Assessment)
        .options(selectinload(Assessment.responses).selectinload(StudentResponse.evaluation))
        .where(Assessment.id == assessment_id, Assessment.user_id == user_id)
    )
    if assessment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assessment not found",
        )
    return assessment


def _to_summary(assessment: Assessment) -> AssessmentSummaryResponse:
    eval_scores = [
        r.evaluation.score for r in assessment.responses if r.evaluation is not None
    ]
    avg = round(sum(eval_scores) / len(eval_scores), 4) if eval_scores else None
    return AssessmentSummaryResponse(
        id=assessment.id,
        subject=assessment.subject,
        mode=assessment.mode,
        status=assessment.status,
        current_difficulty=assessment.current_difficulty,
        response_count=len(assessment.responses),
        average_score=avg,
        started_at=assessment.started_at,
        completed_at=assessment.completed_at,
    )


@router.post("", response_model=AssessmentSummaryResponse, status_code=status.HTTP_201_CREATED)
def start_assessment(
    payload: AssessmentCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssessmentSummaryResponse:
    """Start a new adaptive or diagnostic assessment session for the student."""
    # Verify target concepts belong to the student if specified
    if payload.target_concept_ids:
        owned_ids = set(
            db.scalars(
                select(Concept.id).where(
                    Concept.user_id == current_user.id,
                    Concept.id.in_(payload.target_concept_ids),
                )
            )
        )
        if len(owned_ids) != len(set(payload.target_concept_ids)):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="One or more target concepts were not found",
            )

    assessment = Assessment(
        user_id=current_user.id,
        subject=payload.subject.strip() if payload.subject and payload.subject.strip() else None,
        mode=payload.mode,
        status="in_progress",
        target_concept_ids_json=[str(cid) for cid in payload.target_concept_ids],
        current_difficulty=2,
    )
    db.add(assessment)
    db.commit()
    assessment = _get_owned_assessment(assessment.id, current_user.id, db)
    return _to_summary(assessment)


@router.get("", response_model=list[AssessmentSummaryResponse])
def list_assessments(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AssessmentSummaryResponse]:
    """List assessment history for the authenticated student."""
    rows = list(
        db.scalars(
            select(Assessment)
            .options(selectinload(Assessment.responses).selectinload(StudentResponse.evaluation))
            .where(Assessment.user_id == current_user.id)
            .order_by(Assessment.started_at.desc())
        )
    )
    return [_to_summary(a) for a in rows]


@router.get("/{assessment_id}", response_model=AssessmentDetailResponse)
def get_assessment_detail(
    assessment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssessmentDetailResponse:
    """Return assessment summary and all submitted responses with structured evaluations."""
    assessment = _get_owned_assessment(assessment_id, current_user.id, db)
    q_ids = [r.question_id for r in assessment.responses]
    c_ids = [r.concept_id for r in assessment.responses]
    q_map = (
        {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(q_ids)))}
        if q_ids
        else {}
    )
    c_map = (
        {c.id: c.name for c in db.scalars(select(Concept).where(Concept.id.in_(c_ids)))}
        if c_ids
        else {}
    )

    items: list[AssessmentResponseDetail] = []
    for resp in assessment.responses:
        q = q_map.get(resp.question_id)
        items.append(
            AssessmentResponseDetail(
                response_id=resp.id,
                question_id=resp.question_id,
                concept_id=resp.concept_id,
                concept_name=c_map.get(resp.concept_id),
                prompt_text=q.prompt_text if q else "",
                question_type=q.question_type if q else "",
                bloom_level=q.bloom_level if q else 2,
                difficulty=q.difficulty if q else 2,
                response_payload_json=resp.response_payload_json,
                submitted_at=resp.submitted_at,
                evaluation=(
                    EvaluationResultResponse.model_validate(resp.evaluation)
                    if resp.evaluation
                    else None
                ),
            )
        )

    return AssessmentDetailResponse(
        assessment=_to_summary(assessment),
        responses=items,
    )


@router.get("/{assessment_id}/next-question", response_model=NextQuestionResponse)
def get_next_question(
    assessment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NextQuestionResponse:
    """Adaptively select the next diagnostic question for an in-progress assessment."""
    assessment = _get_owned_assessment(assessment_id, current_user.id, db)
    if assessment.status != "in_progress":
        return NextQuestionResponse(
            has_next=False,
            adaptation_reason="Assessment is already completed.",
            target_difficulty=assessment.current_difficulty,
            question=None,
        )

    selection = select_next_adaptive_question(db=db, assessment=assessment)
    if selection.question is None:
        return NextQuestionResponse(
            has_next=False,
            adaptation_reason=selection.adaptation_reason,
            target_difficulty=selection.target_difficulty,
            question=None,
        )

    q = selection.question
    concept = db.scalar(select(Concept).where(Concept.id == q.concept_id))
    return NextQuestionResponse(
        has_next=True,
        adaptation_reason=selection.adaptation_reason,
        target_difficulty=selection.target_difficulty,
        question=AssessmentQuestionDeliveryResponse(
            id=q.id,
            concept_id=q.concept_id,
            concept_name=concept.name if concept else None,
            subject=q.subject,
            topic_name=q.topic_name,
            subtopic_name=q.subtopic_name,
            question_type=q.question_type,
            bloom_level=q.bloom_level,
            difficulty=q.difficulty,
            prompt_text=q.prompt_text,
            options_json=q.options_json,
            source_page_ref=q.source_page_ref,
        ),
    )


@router.post("/{assessment_id}/responses", response_model=SubmitResponseResult)
def submit_assessment_response(
    assessment_id: uuid.UUID,
    payload: SubmitResponseRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SubmitResponseResult:
    """Evaluate a student's answer, record structured feedback, and adapt session difficulty."""
    assessment = _get_owned_assessment(assessment_id, current_user.id, db)
    if assessment.status != "in_progress":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot submit responses to a completed assessment.",
        )

    question = db.scalar(
        select(Question).where(
            Question.id == payload.question_id,
            Question.user_id == current_user.id,
        )
    )
    if question is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Question not found",
        )

    already_answered = db.scalar(
        select(StudentResponse.id).where(
            StudentResponse.assessment_id == assessment.id,
            StudentResponse.question_id == question.id,
        )
    )
    if already_answered is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This question has already been answered in this assessment.",
        )

    response_payload = {"answer": payload.answer}
    if payload.code is not None:
        response_payload["code"] = payload.code

    try:
        graded = evaluate_student_response(question, response_payload)
    except (SandboxUnavailableError, LLMNotConfiguredError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except LLMRequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        )

    resp_row = StudentResponse(
        assessment_id=assessment.id,
        user_id=current_user.id,
        question_id=question.id,
        concept_id=question.concept_id,
        response_payload_json=response_payload,
        response_time_seconds=payload.response_time_seconds,
    )
    db.add(resp_row)
    db.flush()

    eval_row = EvaluationResult(
        response_id=resp_row.id,
        user_id=current_user.id,
        grading_method=graded.grading_method,
        is_correct=graded.is_correct,
        score=graded.score,
        correct_criteria_json=graded.correct_criteria,
        missing_criteria_json=graded.missing_criteria,
        detected_misconceptions_json=graded.detected_misconceptions,
        supporting_explanation=graded.supporting_explanation,
        confidence_level=graded.confidence_level,
    )
    db.add(eval_row)

    # Adapt difficulty for subsequent questions
    if graded.is_correct and graded.score >= 0.7:
        assessment.current_difficulty = min(5, assessment.current_difficulty + 1)
    else:
        assessment.current_difficulty = max(1, assessment.current_difficulty - 1)

    db.flush()

    from app.services.mastery.estimator import update_concept_mastery_and_misconceptions
    from app.services.roadmap.generator import regenerate_learning_roadmap
    from app.services.root_cause.analyzer import refresh_root_cause_findings

    update_concept_mastery_and_misconceptions(
        db=db,
        user_id=current_user.id,
        assessment_id=assessment.id,
        response=resp_row,
        evaluation=eval_row,
        question=question,
    )
    refresh_root_cause_findings(db, current_user.id)
    regenerate_learning_roadmap(db, current_user.id)

    db.commit()
    db.refresh(eval_row)

    concept = db.scalar(select(Concept).where(Concept.id == question.concept_id))
    return SubmitResponseResult(
        response_id=resp_row.id,
        question_id=question.id,
        concept_id=question.concept_id,
        concept_name=concept.name if concept else None,
        updated_difficulty=assessment.current_difficulty,
        evaluation=EvaluationResultResponse.model_validate(eval_row),
    )


@router.post("/{assessment_id}/complete", response_model=AssessmentSummaryResponse)
def complete_assessment(
    assessment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssessmentSummaryResponse:
    """Finalize an active assessment session."""
    from app.services.roadmap.generator import regenerate_learning_roadmap
    from app.services.root_cause.analyzer import refresh_root_cause_findings

    assessment = _get_owned_assessment(assessment_id, current_user.id, db)
    if assessment.status == "in_progress":
        assessment.status = "completed"
        assessment.completed_at = datetime.now(timezone.utc)
        refresh_root_cause_findings(db, current_user.id)
        regenerate_learning_roadmap(db, current_user.id)
        db.commit()
        assessment = _get_owned_assessment(assessment_id, current_user.id, db)
    return _to_summary(assessment)
