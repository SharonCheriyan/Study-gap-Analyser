import uuid
from datetime import datetime, timedelta, timezone

import networkx as nx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.document import Concept, ConceptRelationship
from app.models.mastery import ConceptMasteryState, RootCauseFinding
from app.models.question import Question
from app.models.roadmap import LearningRecommendation


def regenerate_learning_roadmap(db: Session, user_id: uuid.UUID) -> list[LearningRecommendation]:
    """Build a prerequisite-first personalized learning roadmap from mastery & root-cause state."""
    concepts = list(db.scalars(select(Concept).where(Concept.user_id == user_id)))
    if not concepts:
        return []
    concept_map = {c.id: c for c in concepts}

    rels = list(
        db.scalars(
            select(ConceptRelationship).where(
                ConceptRelationship.user_id == user_id,
                ConceptRelationship.relation_type == "prerequisite",
                ConceptRelationship.validation_status != "rejected",
            )
        )
    )
    dag = nx.DiGraph()
    for c in concepts:
        dag.add_node(c.id)
    for rel in rels:
        if rel.source_concept_id in concept_map and rel.target_concept_id in concept_map:
            dag.add_edge(rel.source_concept_id, rel.target_concept_id)

    mastery_rows = list(
        db.scalars(select(ConceptMasteryState).where(ConceptMasteryState.user_id == user_id))
    )
    mastery_map = {m.concept_id: m for m in mastery_rows}

    findings = list(
        db.scalars(
            select(RootCauseFinding).where(
                RootCauseFinding.user_id == user_id,
                RootCauseFinding.finding_status != "dismissed",
            )
        )
    )
    confirmed_rc_ids = {
        f.root_cause_concept_id for f in findings if f.finding_status == "confirmed"
    }
    hypothesis_rc_ids = {
        f.root_cause_concept_id for f in findings if f.finding_status == "hypothesis"
    }
    rc_reasons_by_prereq: dict[uuid.UUID, list[str]] = {}
    for f in findings:
        weak_name = concept_map[f.weak_concept_id].name if f.weak_concept_id in concept_map else "dependent concept"
        rc_reasons_by_prereq.setdefault(f.root_cause_concept_id, []).append(weak_name)

    active_questions = list(
        db.scalars(
            select(Question).where(Question.user_id == user_id, Question.is_active.is_(True))
        )
    )
    questions_by_concept: dict[uuid.UUID, list[str]] = {}
    for q in active_questions:
        questions_by_concept.setdefault(q.concept_id, []).append(str(q.id))

    # Select concepts that need learning/revision (weak, developing, unassessed, or prerequisite of weak)
    target_ids: set[uuid.UUID] = set()
    for cid in concept_map:
        m = mastery_map.get(cid)
        if m is None or m.total_attempts == 0 or m.bkt_p_mastery < 0.78:
            target_ids.add(cid)
            if cid in dag:
                for anc in nx.ancestors(dag, cid):
                    anc_m = mastery_map.get(anc)
                    if anc_m is None or anc_m.bkt_p_mastery < 0.78:
                        target_ids.add(anc)

    if not target_ids:
        # All concepts mastered -> schedule maintenance retention checks
        target_ids = set(concept_map.keys())

    sub_dag = dag.subgraph(target_ids)
    # Break any accidental cycles defensively before topological generation
    if not nx.is_directed_acyclic_graph(sub_dag):
        sub_dag = sub_dag.copy()
        while not nx.is_directed_acyclic_graph(sub_dag):
            u, v, _ = nx.find_cycle(sub_dag, orientation="original")[0]
            sub_dag.remove_edge(u, v)

    ordered_ids: list[uuid.UUID] = []
    for generation in nx.topological_generations(sub_dag):
        # Within the same prerequisite layer, prioritize confirmed root causes and lowest mastery
        sorted_layer = sorted(
            generation,
            key=lambda cid: (
                0 if cid in confirmed_rc_ids else (1 if cid in hypothesis_rc_ids else 2),
                mastery_map[cid].bkt_p_mastery if cid in mastery_map else 0.25,
                concept_map[cid].difficulty_level,
                concept_map[cid].name.lower(),
            ),
        )
        ordered_ids.extend(sorted_layer)

    max_ver = db.scalar(
        select(func.max(LearningRecommendation.roadmap_version)).where(
            LearningRecommendation.user_id == user_id
        )
    )
    next_version = int(max_ver or 0) + 1
    now = datetime.now(timezone.utc)

    created: list[LearningRecommendation] = []
    for rank, cid in enumerate(ordered_ids, start=1):
        concept = concept_map[cid]
        m = mastery_map.get(cid)
        bkt = m.bkt_p_mastery if m else 0.25
        attempts = m.total_attempts if m else 0
        is_prereq = sub_dag.out_degree(cid) > 0 or cid in confirmed_rc_ids or cid in hypothesis_rc_ids

        if cid in confirmed_rc_ids or (attempts > 0 and bkt < 0.40):
            priority_level = "critical"
            due_days = 1
        elif cid in hypothesis_rc_ids or (attempts > 0 and bkt < 0.60):
            priority_level = "high"
            due_days = 2
        elif attempts == 0 or bkt < 0.78:
            priority_level = "medium"
            due_days = 4
        else:
            priority_level = "maintenance"
            due_days = 7

        if cid in confirmed_rc_ids:
            dependents = ", ".join(rc_reasons_by_prereq.get(cid, []))
            reason = (
                f"Confirmed prerequisite root cause affecting: {dependents or 'advanced concepts'} "
                f"(BKT mastery {round(bkt * 100)}%)."
            )
            action = (
                f"Revise core definitions and worked examples for '{concept.name}', then complete "
                f"practice problems before re-attempting dependent topics."
            )
        elif cid in hypothesis_rc_ids:
            dependents = ", ".join(rc_reasons_by_prereq.get(cid, []))
            reason = (
                f"Suspected prerequisite gap linked to {dependents or 'dependent concepts'} "
                f"(needs diagnostic verification)."
            )
            action = f"Review '{concept.name}' fundamentals and take a short diagnostic probe."
        elif attempts == 0:
            reason = f"Not yet assessed (difficulty {concept.difficulty_level}/5)."
            action = f"Study '{concept.name}' notes and run an initial diagnostic assessment."
        elif bkt < 0.78:
            reason = (
                f"Current BKT mastery is {round(bkt * 100)}% across {attempts} attempt(s); "
                f"below 78% mastery target."
            )
            action = f"Target weak subtopics in '{concept.name}' and solve practice questions."
        else:
            reason = f"Mastered ({round(bkt * 100)}%); scheduled for spaced retention review."
            action = f"Complete a quick reassessment check on '{concept.name}' in {due_days} days."

        est_minutes = 20 + 8 * concept.difficulty_level + round((1.0 - bkt) * 30)
        if cid in confirmed_rc_ids:
            est_minutes += 15

        rec = LearningRecommendation(
            user_id=user_id,
            roadmap_version=next_version,
            concept_id=cid,
            priority_rank=rank,
            priority_level=priority_level,
            is_prerequisite=is_prereq,
            reason=reason,
            recommended_action=action,
            suggested_question_ids_json=questions_by_concept.get(cid, [])[:3],
            estimated_study_minutes=int(est_minutes),
            reassessment_due_at=now + timedelta(days=due_days),
            status="pending",
        )
        db.add(rec)
        created.append(rec)

    db.flush()
    return created
