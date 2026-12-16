import uuid
from typing import Any

import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.assessment import StudentResponse
from app.models.document import Concept, ConceptRelationship
from app.models.mastery import ConceptMasteryState, Misconception, RootCauseFinding


def refresh_root_cause_findings(db: Session, user_id: uuid.UUID) -> list[RootCauseFinding]:
    """Analyze weak concepts, NetworkX prerequisite chains, error history, and misconceptions."""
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
        db.scalars(
            select(ConceptMasteryState).where(ConceptMasteryState.user_id == user_id)
        )
    )
    mastery_map = {m.concept_id: m for m in mastery_rows}

    responses = list(
        db.scalars(
            select(StudentResponse)
            .options(selectinload(StudentResponse.evaluation))
            .where(StudentResponse.user_id == user_id)
            .order_by(StudentResponse.submitted_at.asc())
        )
    )
    weak_responses_by_concept: dict[uuid.UUID, list[StudentResponse]] = {}
    for resp in responses:
        if resp.evaluation is not None and (not resp.evaluation.is_correct or resp.evaluation.score < 0.7):
            weak_responses_by_concept.setdefault(resp.concept_id, []).append(resp)

    misconceptions = list(
        db.scalars(
            select(Misconception).where(
                Misconception.user_id == user_id,
                Misconception.status == "active",
            )
        )
    )
    misc_by_concept: dict[uuid.UUID, list[Misconception]] = {}
    for m in misconceptions:
        misc_by_concept.setdefault(m.concept_id, []).append(m)

    existing_findings = list(
        db.scalars(
            select(RootCauseFinding).where(RootCauseFinding.user_id == user_id)
        )
    )
    finding_by_pair = {
        (f.weak_concept_id, f.root_cause_concept_id): f for f in existing_findings
    }

    # Identify concepts showing weakness
    weak_concept_ids: list[uuid.UUID] = []
    for cid, m_state in mastery_map.items():
        if m_state.total_attempts >= 1 and (
            m_state.bkt_p_mastery < 0.55
            or m_state.rule_based_score < 0.55
            or len(weak_responses_by_concept.get(cid, [])) > 0
        ):
            # Skip if concept has now achieved strong mastery with recent success
            if m_state.total_attempts >= 2 and m_state.bkt_p_mastery >= 0.75:
                continue
            weak_concept_ids.append(cid)

    # Dismiss findings for concepts that are no longer weak
    for (weak_id, _), finding in finding_by_pair.items():
        if weak_id not in weak_concept_ids and finding.finding_status != "dismissed":
            finding.finding_status = "dismissed"

    for weak_cid in weak_concept_ids:
        weak_concept = concept_map.get(weak_cid)
        if weak_concept is None or weak_cid not in dag:
            continue

        c_fails = weak_responses_by_concept.get(weak_cid, [])
        if not c_fails:
            continue

        ancestor_ids = nx.ancestors(dag, weak_cid)
        direct_prereqs = set(dag.predecessors(weak_cid))

        for prereq_id in ancestor_ids:
            prereq = concept_map.get(prereq_id)
            if prereq is None:
                continue

            p_state = mastery_map.get(prereq_id)
            p_fails = weak_responses_by_concept.get(prereq_id, [])
            p_miscs = misc_by_concept.get(prereq_id, [])
            p_attempts = p_state.total_attempts if p_state else 0
            p_bkt = p_state.bkt_p_mastery if p_state else 0.25

            # Build explicit evidence list
            evidence: list[dict[str, Any]] = []
            for r in c_fails[-3:]:
                evidence.append(
                    {
                        "type": "weak_concept_failure",
                        "concept_name": weak_concept.name,
                        "response_id": str(r.id),
                        "score": r.evaluation.score if r.evaluation else 0.0,
                        "detail": (
                            r.evaluation.supporting_explanation[:180]
                            if r.evaluation
                            else "Incorrect response"
                        ),
                    }
                )
            for r in p_fails[-4:]:
                evidence.append(
                    {
                        "type": "prerequisite_failure",
                        "concept_name": prereq.name,
                        "response_id": str(r.id),
                        "score": r.evaluation.score if r.evaluation else 0.0,
                        "detail": (
                            r.evaluation.supporting_explanation[:180]
                            if r.evaluation
                            else "Incorrect prerequisite response"
                        ),
                    }
                )
            for m in p_miscs:
                evidence.append(
                    {
                        "type": "recurring_misconception",
                        "concept_name": prereq.name,
                        "occurrence_count": m.occurrence_count,
                        "detail": m.description,
                    }
                )

            # If prerequisite itself is demonstrably mastered, dismiss hypothesis
            if p_attempts >= 2 and p_bkt >= 0.72 and len(p_fails) == 0:
                existing = finding_by_pair.get((weak_cid, prereq_id))
                if existing is not None:
                    existing.finding_status = "dismissed"
                    existing.evidence_count = len(evidence)
                    existing.supporting_evidence_json = evidence
                continue

            # CRITICAL RULE: Never declare a prerequisite weak from 1 incorrect answer.
            # Require >= 2 corroborating weak signals on the prerequisite itself
            # (or >= 1 failure + >= 1 recurring misconception) before 'confirmed'.
            has_multi_prereq_evidence = (
                len(p_fails) >= 2
                or (len(p_fails) >= 1 and any(m.occurrence_count >= 2 for m in p_miscs))
                or (p_attempts >= 2 and p_bkt < 0.45 and len(p_fails) >= 1)
            )

            if has_multi_prereq_evidence:
                status = "confirmed"
                confidence = min(0.96, round(0.68 + 0.07 * len(p_fails) + 0.05 * len(p_miscs), 3))
                action = (
                    f"Confirmed prerequisite gap: revise '{prereq.name}' before continuing "
                    f"advanced practice on '{weak_concept.name}'."
                )
            else:
                status = "hypothesis"
                is_direct = prereq_id in direct_prereqs
                base_conf = 0.52 if is_direct else 0.36
                if len(p_fails) == 1:
                    base_conf += 0.10
                confidence = round(min(0.64, base_conf), 3)
                action = (
                    f"Unconfirmed hypothesis: run a targeted diagnostic probe on prerequisite "
                    f"'{prereq.name}' ({len(p_fails)} observation(s) so far; at least 2 needed to confirm)."
                )

            finding = finding_by_pair.get((weak_cid, prereq_id))
            if finding is None:
                finding = RootCauseFinding(
                    user_id=user_id,
                    weak_concept_id=weak_cid,
                    root_cause_concept_id=prereq_id,
                    finding_status=status,
                    evidence_count=len(evidence),
                    supporting_evidence_json=evidence,
                    confidence_level=confidence,
                    recommended_action=action,
                )
                db.add(finding)
                finding_by_pair[(weak_cid, prereq_id)] = finding
            else:
                finding.finding_status = status
                finding.evidence_count = len(evidence)
                finding.supporting_evidence_json = evidence
                finding.confidence_level = confidence
                finding.recommended_action = action

    db.flush()
    return list(finding_by_pair.values())
