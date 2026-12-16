import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.document import Concept, DocumentChunk
from app.models.question import Question, QuestionValidation
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.question import (
    DynamicQuestionGenerateRequest,
    QuestionBankGenerateRequest,
    QuestionGenerationBatchResponse,
    QuestionResponse,
    QuestionUpdateRequest,
    QuestionValidationResponse,
)
from app.services.llm.client import LLMClient, LLMNotConfiguredError, LLMRequestError
from app.services.questions.generator import generate_questions_for_concept
from app.services.questions.validator import validate_generated_question

router = APIRouter(prefix="/questions", tags=["Questions & Validation"])


def _to_question_response(
    q: Question,
    concept_names: dict[uuid.UUID, str],
) -> QuestionResponse:
    return QuestionResponse(
        id=q.id,
        concept_id=q.concept_id,
        concept_name=concept_names.get(q.concept_id),
        prerequisite_concept_id=q.prerequisite_concept_id,
        learning_objective_id=q.learning_objective_id,
        source_document_id=q.source_document_id,
        subject=q.subject,
        topic_name=q.topic_name,
        subtopic_name=q.subtopic_name,
        question_type=q.question_type,
        bloom_level=q.bloom_level,
        difficulty=q.difficulty,
        prompt_text=q.prompt_text,
        options_json=q.options_json,
        correct_answer_json=q.correct_answer_json,
        numeric_tolerance=q.numeric_tolerance,
        explanation=q.explanation,
        evaluation_rubric_json=q.evaluation_rubric_json,
        source_page_ref=q.source_page_ref,
        generation_mode=q.generation_mode,
        is_active=q.is_active,
        created_at=q.created_at,
        validation=(
            QuestionValidationResponse.model_validate(q.validation)
            if q.validation is not None
            else None
        ),
    )


def _get_owned_question(question_id: uuid.UUID, user_id: uuid.UUID, db: Session) -> Question:
    q = db.scalar(
        select(Question)
        .options(selectinload(Question.validation))
        .where(Question.id == question_id, Question.user_id == user_id)
    )
    if q is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Question not found",
        )
    return q


@router.post(
    "/generate",
    response_model=QuestionGenerationBatchResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_question_bank(
    payload: QuestionBankGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuestionGenerationBatchResponse:
    """Generate and validate an initial question bank from the student's concepts."""
    stmt = (
        select(Concept)
        .options(selectinload(Concept.learning_objectives))
        .where(Concept.user_id == current_user.id)
    )
    if payload.concept_ids:
        stmt = stmt.where(Concept.id.in_(payload.concept_ids))
    if payload.document_id:
        stmt = stmt.where(Concept.source_document_id == payload.document_id)
    if payload.subject:
        stmt = stmt.where(Concept.subject == payload.subject)

    concepts = list(db.scalars(stmt.order_by(Concept.created_at.asc())))
    if not concepts:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No extracted or curated concepts found matching the requested filter.",
        )

    llm_client = LLMClient()
    all_created: list[Question] = []
    passed = 0
    failed = 0

    try:
        for concept in concepts[:10]:
            summary = generate_questions_for_concept(
                db=db,
                concept=concept,
                count=payload.questions_per_concept,
                question_types=list(payload.question_types),
                bloom_levels=payload.bloom_levels,
                generation_mode="bank",
                llm_client=llm_client,
            )
            all_created.extend(summary.created_questions)
            passed += summary.passed_count
            failed += summary.failed_count
    except LLMNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except LLMRequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        )

    concept_names = {c.id: c.name for c in concepts}
    return QuestionGenerationBatchResponse(
        total_generated=len(all_created),
        passed_count=passed,
        failed_count=failed,
        questions=[_to_question_response(q, concept_names) for q in all_created],
    )


@router.post(
    "/generate-dynamic",
    response_model=QuestionGenerationBatchResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_dynamic_questions(
    payload: DynamicQuestionGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuestionGenerationBatchResponse:
    """Dynamically generate targeted diagnostic questions for a specific concept."""
    concept = db.scalar(
        select(Concept)
        .options(selectinload(Concept.learning_objectives))
        .where(Concept.id == payload.concept_id, Concept.user_id == current_user.id)
    )
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Concept not found",
        )

    llm_client = LLMClient()
    try:
        summary = generate_questions_for_concept(
            db=db,
            concept=concept,
            count=payload.count,
            question_types=list(payload.question_types),
            bloom_levels=payload.bloom_levels,
            generation_mode="dynamic",
            llm_client=llm_client,
        )
    except LLMNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except LLMRequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        )

    concept_names = {concept.id: concept.name}
    return QuestionGenerationBatchResponse(
        total_generated=summary.generated_count,
        passed_count=summary.passed_count,
        failed_count=summary.failed_count,
        questions=[_to_question_response(q, concept_names) for q in summary.created_questions],
    )


@router.get("", response_model=list[QuestionResponse])
def list_questions(
    subject: str | None = Query(default=None),
    concept_id: uuid.UUID | None = Query(default=None),
    question_type: str | None = Query(default=None),
    bloom_level: int | None = Query(default=None, ge=1, le=6),
    include_inactive: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[QuestionResponse]:
    """List questions owned by the student (defaults to validated active questions)."""
    stmt = (
        select(Question)
        .options(selectinload(Question.validation))
        .where(Question.user_id == current_user.id)
    )
    if not include_inactive:
        stmt = stmt.where(Question.is_active.is_(True))
    if subject:
        stmt = stmt.where(Question.subject == subject)
    if concept_id:
        stmt = stmt.where(Question.concept_id == concept_id)
    if question_type:
        stmt = stmt.where(Question.question_type == question_type)
    if bloom_level is not None:
        stmt = stmt.where(Question.bloom_level == bloom_level)

    questions = list(db.scalars(stmt.order_by(Question.created_at.desc())))
    concepts = list(db.scalars(select(Concept).where(Concept.user_id == current_user.id)))
    concept_names = {c.id: c.name for c in concepts}

    return [_to_question_response(q, concept_names) for q in questions]


@router.get("/{question_id}", response_model=QuestionResponse)
def get_question(
    question_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuestionResponse:
    """Get a single question and its validation summary."""
    q = _get_owned_question(question_id, current_user.id, db)
    concept = db.scalar(select(Concept).where(Concept.id == q.concept_id))
    names = {concept.id: concept.name} if concept else {}
    return _to_question_response(q, names)


@router.get("/{question_id}/validation", response_model=QuestionValidationResponse)
def get_question_validation(
    question_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuestionValidationResponse:
    """Get validation details for a generated question."""
    q = _get_owned_question(question_id, current_user.id, db)
    if q.validation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Validation record not found",
        )
    return QuestionValidationResponse.model_validate(q.validation)


@router.patch("/{question_id}", response_model=QuestionResponse)
def update_question(
    question_id: uuid.UUID,
    payload: QuestionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuestionResponse:
    """Edit a question and re-run automated validation checks."""
    q = _get_owned_question(question_id, current_user.id, db)
    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        setattr(q, field_name, value)

    concept = db.scalar(select(Concept).where(Concept.id == q.concept_id))
    chunks = list(
        db.scalars(
            select(DocumentChunk).where(
                DocumentChunk.document_id == q.source_document_id,
                DocumentChunk.user_id == current_user.id,
            )
        )
    )
    other_prompts = list(
        db.scalars(
            select(Question.prompt_text).where(
                Question.user_id == current_user.id,
                Question.concept_id == q.concept_id,
                Question.id != q.id,
            )
        )
    )
    corpus = "\n".join(
        [
            concept.name if concept else "",
            concept.description if concept else "",
            *(c.content for c in chunks[:8]),
        ]
    )
    val_res = validate_generated_question(
        question_type=q.question_type,
        prompt_text=q.prompt_text,
        options=q.options_json,
        correct_answer=q.correct_answer_json,
        numeric_tolerance=q.numeric_tolerance,
        explanation=q.explanation,
        rubric=q.evaluation_rubric_json,
        concept_name=concept.name if concept else "",
        source_corpus=corpus,
        existing_prompts=other_prompts,
    )
    if q.validation is None:
        q.validation = QuestionValidation(
            question_id=q.id,
            status=val_res.status,
            grounded_in_source=val_res.grounded_in_source,
            answer_key_verified=val_res.answer_key_verified,
            ambiguity_score=val_res.ambiguity_score,
            duplicate_similarity=val_res.duplicate_similarity,
            validator_notes=val_res.validator_notes,
        )
    else:
        q.validation.status = val_res.status
        q.validation.grounded_in_source = val_res.grounded_in_source
        q.validation.answer_key_verified = val_res.answer_key_verified
        q.validation.ambiguity_score = val_res.ambiguity_score
        q.validation.duplicate_similarity = val_res.duplicate_similarity
        q.validation.validator_notes = val_res.validator_notes

    if "is_active" not in updates:
        q.is_active = val_res.status == "passed"

    db.commit()
    q = _get_owned_question(question_id, current_user.id, db)
    names = {concept.id: concept.name} if concept else {}
    return _to_question_response(q, names)


@router.delete("/{question_id}", response_model=MessageResponse)
def delete_question(
    question_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete a question owned by the authenticated student."""
    q = _get_owned_question(question_id, current_user.id, db)
    db.delete(q)
    db.commit()
    return MessageResponse(message="Question deleted successfully")
