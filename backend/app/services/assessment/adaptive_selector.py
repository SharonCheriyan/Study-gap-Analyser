import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.assessment import Assessment, StudentResponse
from app.models.document import Concept, ConceptRelationship
from app.models.question import Question
from app.services.llm.client import LLMClient, LLMNotConfiguredError, LLMRequestError
from app.services.questions.generator import generate_questions_for_concept


@dataclass
class AdaptiveSelectionResult:
    question: Question | None
    adaptation_reason: str
    target_difficulty: int
    probed_prerequisite_of: uuid.UUID | None = None


def select_next_adaptive_question(
    *,
    db: Session,
    assessment: Assessment,
    llm_client: LLMClient | None = None,
) -> AdaptiveSelectionResult:
    """Select (or dynamically generate) the next diagnostic question based on prior responses and DAG prerequisites."""
    responses = list(
        db.scalars(
            select(StudentResponse)
            .options(selectinload(StudentResponse.evaluation))
            .where(
                StudentResponse.assessment_id == assessment.id,
                StudentResponse.user_id == assessment.user_id,
            )
            .order_by(StudentResponse.submitted_at.asc())
        )
    )
    answered_question_ids = {r.question_id for r in responses}

    # Build target concept scope
    target_ids: list[uuid.UUID] = []
    for raw_id in assessment.target_concept_ids_json:
        try:
            target_ids.append(uuid.UUID(str(raw_id)))
        except ValueError:
            continue

    # Load all student concepts (filtered by subject if target_ids empty)
    c_stmt = select(Concept).options(selectinload(Concept.learning_objectives)).where(
        Concept.user_id == assessment.user_id
    )
    if assessment.subject and not target_ids:
        c_stmt = c_stmt.where(Concept.subject == assessment.subject)
    all_concepts = list(db.scalars(c_stmt))
    concept_map = {c.id: c for c in all_concepts}

    if not target_ids:
        target_ids = list(concept_map.keys())

    # Determine adaptive priority from most recent graded response
    candidate_concept_ids: list[uuid.UUID] = list(target_ids)
    adaptation_reason = "Starting diagnostic assessment across target concepts."
    probed_parent: uuid.UUID | None = None
    desired_diff = assessment.current_difficulty

    if responses:
        last_resp = responses[-1]
        last_eval = last_resp.evaluation
        last_concept = concept_map.get(last_resp.concept_id)
        last_concept_name = last_concept.name if last_concept else "previous concept"

        if last_eval is not None and (not last_eval.is_correct or last_eval.score < 0.7):
            # Investigate direct prerequisites in the Knowledge Graph when student struggles
            prereq_rels = list(
                db.scalars(
                    select(ConceptRelationship).where(
                        ConceptRelationship.user_id == assessment.user_id,
                        ConceptRelationship.target_concept_id == last_resp.concept_id,
                        ConceptRelationship.relation_type == "prerequisite",
                        ConceptRelationship.validation_status != "rejected",
                    )
                )
            )
            prereq_ids = [
                rel.source_concept_id
                for rel in prereq_rels
                if rel.source_concept_id in concept_map
            ]
            if prereq_ids:
                candidate_concept_ids = prereq_ids + [
                    cid for cid in target_ids if cid not in prereq_ids
                ]
                probed_parent = last_resp.concept_id
                prereq_name = concept_map[prereq_ids[0]].name
                adaptation_reason = (
                    f"Investigating prerequisite '{prereq_name}' after struggle on '{last_concept_name}'."
                )
            else:
                # Re-probe the same concept at lower difficulty if no prerequisite exists
                candidate_concept_ids = [last_resp.concept_id] + [
                    cid for cid in target_ids if cid != last_resp.concept_id
                ]
                adaptation_reason = (
                    f"Lowering difficulty to {desired_diff} to diagnose understanding of '{last_concept_name}'."
                )
        else:
            # Student answered correctly: move to next under-tested target concept or higher difficulty
            tested_counts: dict[uuid.UUID, int] = {}
            for r in responses:
                tested_counts[r.concept_id] = tested_counts.get(r.concept_id, 0) + 1
            candidate_concept_ids = sorted(
                target_ids,
                key=lambda cid: tested_counts.get(cid, 0),
            )
            adaptation_reason = (
                f"Advancing to difficulty {desired_diff} after strong performance on '{last_concept_name}'."
            )

    # Query active validated questions in candidate concepts not yet answered in this session
    available_questions = list(
        db.scalars(
            select(Question).where(
                Question.user_id == assessment.user_id,
                Question.is_active.is_(True),
                Question.concept_id.in_(candidate_concept_ids) if candidate_concept_ids else True,
            )
        )
    )
    unanswered = [q for q in available_questions if q.id not in answered_question_ids]

    if unanswered:
        concept_priority = {cid: idx for idx, cid in enumerate(candidate_concept_ids)}
        unanswered.sort(
            key=lambda q: (
                concept_priority.get(q.concept_id, 999),
                abs(q.difficulty - desired_diff),
                -q.bloom_level if desired_diff >= 3 else q.bloom_level,
            )
        )
        return AdaptiveSelectionResult(
            question=unanswered[0],
            adaptation_reason=adaptation_reason,
            target_difficulty=desired_diff,
            probed_prerequisite_of=probed_parent,
        )

    # Hybrid fallback: dynamically generate 1 diagnostic question if LLM is configured
    client = llm_client or LLMClient()
    if client.is_configured and candidate_concept_ids:
        target_cid = candidate_concept_ids[0]
        target_concept = concept_map.get(target_cid)
        if target_concept is not None:
            try:
                dyn = generate_questions_for_concept(
                    db=db,
                    concept=target_concept,
                    count=1,
                    question_types=["mcq", "short_answer"],
                    bloom_levels=[min(6, max(1, desired_diff + 1))],
                    generation_mode="dynamic",
                    llm_client=client,
                )
                active_dyn = [q for q in dyn.created_questions if q.is_active]
                if active_dyn:
                    return AdaptiveSelectionResult(
                        question=active_dyn[0],
                        adaptation_reason=f"{adaptation_reason} (Dynamically generated diagnostic item.)",
                        target_difficulty=desired_diff,
                        probed_prerequisite_of=probed_parent,
                    )
            except (LLMNotConfiguredError, LLMRequestError):
                pass

    return AdaptiveSelectionResult(
        question=None,
        adaptation_reason="All available validated questions for the target concepts have been answered.",
        target_difficulty=desired_diff,
        probed_prerequisite_of=probed_parent,
    )
