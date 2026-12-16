import uuid
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import (
    Concept,
    ConceptRelationship,
    DocumentChunk,
    Topic,
)
from app.models.question import Question, QuestionValidation
from app.services.llm.client import LLMClient
from app.services.questions.validator import (
    ALLOWED_QUESTION_TYPES,
    validate_generated_question,
)

BLOOM_NAMES = {
    1: "Remember",
    2: "Understand",
    3: "Apply",
    4: "Analyze",
    5: "Evaluate",
    6: "Create",
}


class GeneratedRubricCriterion(BaseModel):
    criterion: str = Field(min_length=3, max_length=400)
    points: float = Field(default=1.0, gt=0)


class GeneratedQuestionItem(BaseModel):
    question_type: Literal[
        "mcq",
        "true_false",
        "fill_blank",
        "short_answer",
        "long_descriptive",
        "numerical",
        "application",
        "problem_solving",
        "coding",
    ]
    bloom_level: int = Field(ge=1, le=6)
    difficulty: int = Field(ge=1, le=5)
    prompt_text: str = Field(min_length=10, max_length=2500)
    options: list[str] = Field(default_factory=list)
    correct_answer: Any
    numeric_tolerance: float | None = Field(default=None, ge=0.0)
    unit: str | None = Field(default=None, max_length=40)
    explanation: str = Field(min_length=5, max_length=2000)
    rubric_criteria: list[GeneratedRubricCriterion] = Field(default_factory=list)
    source_page_ref: str | None = Field(default=None, max_length=100)


class GeneratedQuestionBatch(BaseModel):
    questions: list[GeneratedQuestionItem] = Field(default_factory=list)


@dataclass
class QuestionGenerationSummary:
    concept_id: uuid.UUID
    concept_name: str
    generated_count: int
    passed_count: int
    failed_count: int
    created_questions: list[Question]


QUESTION_SYSTEM_PROMPT = """You are a university-level academic assessment designer.
Generate diagnostic and practice questions strictly grounded in the provided concept details
and source document excerpts.

Rules:
1. NEVER introduce facts or topics outside the provided material.
2. Avoid ambiguous wording, "all of the above", "none of the above", or trick phrasing.
3. Do NOT repeat any question in the "Existing Prompts" list.
4. For "mcq": provide 4 clear options and set "correct_answer" to the exact matching option string.
5. For "true_false": set "correct_answer" to boolean true or false.
6. For "fill_blank": include "___" in prompt_text and set "correct_answer" to the missing term string.
7. For "numerical": set "correct_answer" to a float/number and provide "numeric_tolerance" (e.g. 0.01).
8. For "short_answer", "long_descriptive", "application", "problem_solving", "coding": set "correct_answer"
   to a clear reference answer/code snippet and provide non-empty "rubric_criteria" with points.
9. Bloom levels: 1=Remember, 2=Understand, 3=Apply, 4=Analyze, 5=Evaluate, 6=Create.

Return strictly valid JSON:
{
  "questions": [
    {
      "question_type": "mcq",
      "bloom_level": 2,
      "difficulty": 2,
      "prompt_text": "string",
      "options": ["opt1", "opt2", "opt3", "opt4"],
      "correct_answer": "opt1",
      "numeric_tolerance": null,
      "unit": null,
      "explanation": "string",
      "rubric_criteria": [{"criterion": "string", "points": 1.0}],
      "source_page_ref": "Page 1"
    }
  ]
}"""


def _build_source_corpus(concept: Concept, chunks: list[DocumentChunk]) -> str:
    parts = [
        concept.name,
        concept.subtopic or "",
        concept.description,
        " ".join(concept.definitions_json),
        " ".join(concept.formulas_json),
        " ".join(concept.examples_json),
        concept.source_excerpt or "",
        "\n".join(c.content for c in chunks[:8]),
    ]
    return "\n".join(p for p in parts if p)


def generate_questions_for_concept(
    *,
    db: Session,
    concept: Concept,
    count: int,
    question_types: list[str],
    bloom_levels: list[int],
    generation_mode: str,
    llm_client: LLMClient,
) -> QuestionGenerationSummary:
    """Generate and validate questions for a single concept using grounded source context."""
    valid_types = [t for t in question_types if t in ALLOWED_QUESTION_TYPES] or [
        "mcq",
        "true_false",
        "short_answer",
    ]
    valid_blooms = [b for b in bloom_levels if 1 <= b <= 6] or [1, 2, 3]

    chunks = list(
        db.scalars(
            select(DocumentChunk)
            .where(
                DocumentChunk.document_id == concept.source_document_id,
                DocumentChunk.user_id == concept.user_id,
            )
            .order_by(DocumentChunk.chunk_index.asc())
            .limit(8)
        )
    )
    topic_name = None
    if concept.topic_id:
        topic = db.scalar(select(Topic).where(Topic.id == concept.topic_id))
        topic_name = topic.name if topic else None

    prereq_rel = db.scalar(
        select(ConceptRelationship).where(
            ConceptRelationship.user_id == concept.user_id,
            ConceptRelationship.target_concept_id == concept.id,
            ConceptRelationship.relation_type == "prerequisite",
            ConceptRelationship.validation_status != "rejected",
        )
    )
    prereq_id = prereq_rel.source_concept_id if prereq_rel else None
    prereq_name = None
    if prereq_id:
        prereq_concept = db.scalar(select(Concept).where(Concept.id == prereq_id))
        prereq_name = prereq_concept.name if prereq_concept else None

    existing_prompts = list(
        db.scalars(
            select(Question.prompt_text).where(
                Question.user_id == concept.user_id,
                Question.concept_id == concept.id,
            )
        )
    )

    objectives_text = "; ".join(obj.objective_text for obj in concept.learning_objectives) or "None specified"
    bloom_desc = ", ".join(f"{b} ({BLOOM_NAMES[b]})" for b in valid_blooms)
    excerpt_text = "\n\n".join(
        f"[Page/Slide {c.page_or_slide_number}] {c.content[:900]}" for c in chunks[:5]
    )

    user_prompt = (
        f"Generate exactly {count} high-quality university question(s) for this concept.\n"
        f"Allowed question_types: {valid_types}\n"
        f"Target Bloom levels: {bloom_desc}\n"
        f"Subject: {concept.subject or 'General'}\n"
        f"Topic: {topic_name or 'General'}\n"
        f"Subtopic: {concept.subtopic or 'None'}\n"
        f"Concept: {concept.name} (Difficulty: {concept.difficulty_level}/5)\n"
        f"Prerequisite Concept: {prereq_name or 'None'}\n"
        f"Description: {concept.description}\n"
        f"Definitions: {concept.definitions_json}\n"
        f"Formulas: {concept.formulas_json}\n"
        f"Examples: {concept.examples_json}\n"
        f"Learning Objectives: {objectives_text}\n"
        f"Source Page Reference: {concept.source_page_ref or 'Page 1'}\n"
        f"Existing Prompts to Avoid Duplicating: {existing_prompts}\n\n"
        f"Source Material Excerpts:\n{excerpt_text}"
    )

    batch = llm_client.generate_structured(
        system_prompt=QUESTION_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=GeneratedQuestionBatch,
    )

    source_corpus = _build_source_corpus(concept, chunks)
    learning_obj_id = concept.learning_objectives[0].id if concept.learning_objectives else None

    created_questions: list[Question] = []
    passed_count = 0
    failed_count = 0

    for item in batch.questions:
        correct_payload: dict[str, Any] = {"value": item.correct_answer}
        if item.unit:
            correct_payload["unit"] = item.unit

        rubric_payload: dict[str, Any] = {
            "criteria": [c.model_dump() for c in item.rubric_criteria],
        }
        if not rubric_payload["criteria"] and item.question_type in (
            "short_answer",
            "long_descriptive",
            "application",
            "problem_solving",
        ):
            rubric_payload["criteria"] = [
                {"criterion": "Addresses the core concept accurately", "points": 1.0}
            ]

        val_res = validate_generated_question(
            question_type=item.question_type,
            prompt_text=item.prompt_text,
            options=item.options,
            correct_answer=correct_payload,
            numeric_tolerance=item.numeric_tolerance,
            explanation=item.explanation,
            rubric=rubric_payload,
            concept_name=concept.name,
            source_corpus=source_corpus,
            existing_prompts=existing_prompts,
        )

        is_active = val_res.status == "passed"
        if is_active:
            passed_count += 1
            existing_prompts.append(item.prompt_text)
        else:
            failed_count += 1

        q_row = Question(
            user_id=concept.user_id,
            concept_id=concept.id,
            prerequisite_concept_id=prereq_id,
            learning_objective_id=learning_obj_id,
            source_document_id=concept.source_document_id,
            subject=concept.subject,
            topic_name=topic_name,
            subtopic_name=concept.subtopic,
            question_type=item.question_type,
            bloom_level=item.bloom_level,
            difficulty=item.difficulty,
            prompt_text=item.prompt_text.strip(),
            options_json=item.options,
            correct_answer_json=correct_payload,
            numeric_tolerance=item.numeric_tolerance,
            test_cases_json=[],
            explanation=item.explanation.strip(),
            evaluation_rubric_json=rubric_payload,
            source_page_ref=item.source_page_ref or concept.source_page_ref,
            generation_mode=generation_mode,
            is_active=is_active,
        )
        db.add(q_row)
        db.flush()

        db.add(
            QuestionValidation(
                question_id=q_row.id,
                status=val_res.status,
                grounded_in_source=val_res.grounded_in_source,
                answer_key_verified=val_res.answer_key_verified,
                ambiguity_score=val_res.ambiguity_score,
                duplicate_similarity=val_res.duplicate_similarity,
                validator_notes=val_res.validator_notes,
            )
        )
        created_questions.append(q_row)

    db.commit()
    for q in created_questions:
        db.refresh(q)

    return QuestionGenerationSummary(
        concept_id=concept.id,
        concept_name=concept.name,
        generated_count=len(created_questions),
        passed_count=passed_count,
        failed_count=failed_count,
        created_questions=created_questions,
    )
