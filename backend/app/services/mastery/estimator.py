import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.assessment import EvaluationResult, StudentResponse
from app.models.mastery import (
    ConceptMasteryHistory,
    ConceptMasteryState,
    Misconception,
)
from app.models.question import Question


@dataclass(frozen=True)
class ObservationSample:
    score: float
    is_correct: bool
    difficulty: int
    bloom_level: int
    question_type: str


class MasteryEstimator(Protocol):
    """Modular interface so future IRT/DKT estimators can plug in cleanly."""

    def estimate_next(
        self,
        prior_mastery: float,
        observation: ObservationSample,
        history: list[ObservationSample],
    ) -> tuple[float, float, dict[str, float]]:
        """Return (rule_based_score, bkt_p_mastery, bkt_params)."""


GUESS_BY_TYPE: dict[str, float] = {
    "true_false": 0.35,
    "mcq": 0.20,
    "fill_blank": 0.08,
    "numerical": 0.06,
    "coding": 0.05,
    "short_answer": 0.05,
    "long_descriptive": 0.05,
    "application": 0.05,
    "problem_solving": 0.05,
}


def compute_bkt_params(question_type: str, difficulty: int) -> tuple[float, float, float, float]:
    """Return (p_init, p_learn, p_guess, p_slip) calibrated by question type and difficulty."""
    p_init = 0.25
    p_learn = 0.15
    p_guess = GUESS_BY_TYPE.get(question_type, 0.15)
    p_slip = min(0.22, max(0.05, 0.03 + 0.03 * difficulty))
    return p_init, p_learn, p_guess, p_slip


def compute_rule_based_mastery(history: list[ObservationSample]) -> tuple[float, float]:
    """Compute transparent difficulty-, Bloom-, recency-, and consistency-weighted mastery."""
    if not history:
        return 0.0, 0.0

    total_weight = 0.0
    weighted_sum = 0.0
    n = len(history)

    for idx, obs in enumerate(history):
        recency = 0.85 ** (n - 1 - idx)
        diff_w = 0.80 + 0.15 * obs.difficulty
        bloom_w = 0.90 + 0.05 * obs.bloom_level
        w = recency * diff_w * bloom_w
        total_weight += w
        weighted_sum += w * max(0.0, min(1.0, obs.score))

    raw_avg = weighted_sum / total_weight if total_weight > 0 else 0.0

    # Shrink toward a conservative 0.25 prior when evidence count/weight is small
    # so 1 single correct answer never falsely indicates 100% mastery.
    evidence_factor = min(1.0, total_weight / 3.5)
    shrunk = evidence_factor * raw_avg + (1.0 - evidence_factor) * 0.25

    # Consistency penalty if alternating correct/incorrect across recent attempts
    if n >= 3:
        flips = sum(
            1
            for i in range(1, n)
            if history[i].is_correct != history[i - 1].is_correct
        )
        flip_ratio = flips / (n - 1)
        if flip_ratio > 0.5:
            shrunk = max(0.0, shrunk - 0.08 * flip_ratio)

    return round(min(1.0, max(0.0, shrunk)), 4), round(total_weight, 4)


def bkt_step(
    prior_mastery: float,
    score: float,
    p_learn: float,
    p_guess: float,
    p_slip: float,
) -> float:
    """Perform Bayesian Knowledge Tracing posterior update + learning transition."""
    p_l = min(0.99, max(0.01, prior_mastery))
    s = min(1.0, max(0.0, score))

    # Posterior given correct observation
    num_corr = p_l * (1.0 - p_slip)
    den_corr = num_corr + (1.0 - p_l) * p_guess
    post_corr = num_corr / den_corr if den_corr > 0 else p_l

    # Posterior given incorrect observation
    num_inc = p_l * p_slip
    den_inc = num_inc + (1.0 - p_l) * (1.0 - p_guess)
    post_inc = num_inc / den_inc if den_inc > 0 else p_l

    # Blend smoothly for partial-credit scores
    posterior = s * post_corr + (1.0 - s) * post_inc

    # Apply learning transition probability P(T)
    next_mastery = posterior + (1.0 - posterior) * p_learn
    return round(min(0.99, max(0.01, next_mastery)), 4)


class StandardBKTMasteryEstimator:
    """Combines transparent rule-based scoring with per-concept BKT updates."""

    def estimate_next(
        self,
        prior_mastery: float,
        observation: ObservationSample,
        history: list[ObservationSample],
    ) -> tuple[float, float, dict[str, float]]:
        rule_score, total_weight = compute_rule_based_mastery(history)
        p_init, p_learn, p_guess, p_slip = compute_bkt_params(
            observation.question_type, observation.difficulty
        )
        bkt_next = bkt_step(
            prior_mastery=prior_mastery,
            score=observation.score,
            p_learn=p_learn,
            p_guess=p_guess,
            p_slip=p_slip,
        )
        return (
            rule_score,
            bkt_next,
            {
                "p_init": p_init,
                "p_learn": p_learn,
                "p_guess": p_guess,
                "p_slip": p_slip,
                "evidence_weight": total_weight,
            },
        )


def update_concept_mastery_and_misconceptions(
    *,
    db: Session,
    user_id: uuid.UUID,
    assessment_id: uuid.UUID,
    response: StudentResponse,
    evaluation: EvaluationResult,
    question: Question,
) -> ConceptMasteryState:
    """Update concept mastery state, append immutable history, and log misconceptions."""
    now = datetime.now(timezone.utc)

    # Load all evaluated responses for this (user_id, concept_id) ordered chronologically
    prior_responses = list(
        db.scalars(
            select(StudentResponse)
            .options(selectinload(StudentResponse.evaluation))
            .where(
                StudentResponse.user_id == user_id,
                StudentResponse.concept_id == question.concept_id,
            )
            .order_by(StudentResponse.submitted_at.asc())
        )
    )
    q_ids = {r.question_id for r in prior_responses}
    q_map = (
        {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(q_ids)))}
        if q_ids
        else {}
    )

    history_samples: list[ObservationSample] = []
    for r in prior_responses:
        if r.evaluation is None:
            continue
        q_item = q_map.get(r.question_id)
        history_samples.append(
            ObservationSample(
                score=r.evaluation.score,
                is_correct=r.evaluation.is_correct,
                difficulty=q_item.difficulty if q_item else 2,
                bloom_level=q_item.bloom_level if q_item else 2,
                question_type=q_item.question_type if q_item else "mcq",
            )
        )

    state = db.scalar(
        select(ConceptMasteryState).where(
            ConceptMasteryState.user_id == user_id,
            ConceptMasteryState.concept_id == question.concept_id,
        )
    )
    if state is None:
        state = ConceptMasteryState(
            user_id=user_id,
            concept_id=question.concept_id,
            rule_based_score=0.0,
            bkt_p_mastery=0.25,
            bkt_p_init=0.25,
            bkt_p_learn=0.15,
            bkt_p_guess=0.20,
            bkt_p_slip=0.10,
            total_attempts=0,
            correct_attempts=0,
        )
        db.add(state)
        db.flush()

    current_obs = ObservationSample(
        score=evaluation.score,
        is_correct=evaluation.is_correct,
        difficulty=question.difficulty,
        bloom_level=question.bloom_level,
        question_type=question.question_type,
    )
    estimator = StandardBKTMasteryEstimator()
    rule_score, bkt_next, params = estimator.estimate_next(
        prior_mastery=state.bkt_p_mastery,
        observation=current_obs,
        history=history_samples,
    )

    state.rule_based_score = rule_score
    state.bkt_p_mastery = bkt_next
    state.bkt_p_guess = params["p_guess"]
    state.bkt_p_slip = params["p_slip"]
    state.total_attempts += 1
    if evaluation.is_correct:
        state.correct_attempts += 1
    state.last_assessed_at = now

    # Append-only mastery history snapshot
    db.add(
        ConceptMasteryHistory(
            user_id=user_id,
            concept_id=question.concept_id,
            assessment_id=assessment_id,
            response_id=response.id,
            rule_based_score=rule_score,
            bkt_p_mastery=bkt_next,
            bkt_params_json=params,
            evidence_weight=params["evidence_weight"],
            recorded_at=now,
        )
    )

    # Track detected misconceptions
    existing_misconceptions = list(
        db.scalars(
            select(Misconception).where(
                Misconception.user_id == user_id,
                Misconception.concept_id == question.concept_id,
            )
        )
    )
    by_desc = {m.description.strip().lower(): m for m in existing_misconceptions}

    for desc in evaluation.detected_misconceptions_json:
        cleaned = desc.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        existing = by_desc.get(key)
        if existing is not None:
            existing.occurrence_count += 1
            resp_ids = list(existing.supporting_response_ids_json)
            if str(response.id) not in resp_ids:
                resp_ids.append(str(response.id))
            existing.supporting_response_ids_json = resp_ids
            existing.last_seen_at = now
            existing.status = "active"
        else:
            row = Misconception(
                user_id=user_id,
                concept_id=question.concept_id,
                description=cleaned,
                occurrence_count=1,
                supporting_response_ids_json=[str(response.id)],
                status="active",
                first_seen_at=now,
                last_seen_at=now,
            )
            db.add(row)
            by_desc[key] = row

    # If the student demonstrates strong mastery on this concept, resolve prior misconceptions
    if state.total_attempts >= 2 and state.bkt_p_mastery >= 0.78 and evaluation.is_correct:
        for m in existing_misconceptions:
            if m.status == "active":
                m.status = "resolved"

    db.flush()
    return state
