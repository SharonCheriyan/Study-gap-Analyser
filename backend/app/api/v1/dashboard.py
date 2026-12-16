from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.assessment import Assessment, StudentResponse
from app.models.document import Concept, Document, Topic
from app.models.mastery import (
    ConceptMasteryHistory,
    ConceptMasteryState,
    RootCauseFinding,
)
from app.models.roadmap import LearningRecommendation
from app.models.user import User
from app.schemas.document import (
    ConceptMasteryBrief,
    DashboardSummaryResponse,
    DocumentSummaryResponse,
    ExtractedTopicResponse,
    SubjectMasteryItem,
    TopicMasteryItem,
)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return real document, topic, mastery, root-cause, assessment, and roadmap analytics."""
    docs = list(
        db.scalars(
            select(Document)
            .where(Document.user_id == current_user.id)
            .order_by(Document.created_at.desc())
        )
    )
    uploaded_count = len(docs)
    processed_count = sum(
        1 for d in docs if d.processing_status in ("completed", "partial")
    )
    partial_or_failed = sum(
        1 for d in docs if d.processing_status in ("partial", "failed")
    )

    topics_count = int(
        db.scalar(select(func.count(Topic.id)).where(Topic.user_id == current_user.id)) or 0
    )
    concepts_count = int(
        db.scalar(select(func.count(Concept.id)).where(Concept.user_id == current_user.id)) or 0
    )

    recent_docs = docs[:5]
    recent_ids = [d.id for d in recent_docs]
    topic_counts_by_doc: dict = {}
    concept_counts_by_doc: dict = {}
    if recent_ids:
        topic_counts_by_doc = dict(
            db.execute(
                select(Topic.document_id, func.count(Topic.id))
                .where(Topic.document_id.in_(recent_ids), Topic.user_id == current_user.id)
                .group_by(Topic.document_id)
            ).all()
        )
        concept_counts_by_doc = dict(
            db.execute(
                select(Concept.source_document_id, func.count(Concept.id))
                .where(
                    Concept.source_document_id.in_(recent_ids),
                    Concept.user_id == current_user.id,
                )
                .group_by(Concept.source_document_id)
            ).all()
        )

    recent_summaries = [
        DocumentSummaryResponse(
            id=d.id,
            subject=d.subject,
            title=d.title,
            doc_type=d.doc_type,
            original_filename=d.original_filename,
            mime_type=d.mime_type,
            file_size_bytes=d.file_size_bytes,
            page_count=d.page_count,
            ocr_used=d.ocr_used,
            processing_status=d.processing_status,
            processing_error=d.processing_error,
            topic_count=int(topic_counts_by_doc.get(d.id, 0)),
            concept_count=int(concept_counts_by_doc.get(d.id, 0)),
            ai_concept_status=(d.extracted_metadata or {}).get("ai_concept_status"),
            created_at=d.created_at,
            updated_at=d.updated_at,
        )
        for d in recent_docs
    ]

    all_topics = list(
        db.scalars(
            select(Topic)
            .where(Topic.user_id == current_user.id)
            .order_by(Topic.created_at.desc())
        )
    )
    topic_map = {t.id: t.name for t in all_topics}
    topic_rows = all_topics[:12]
    topic_ids = [t.id for t in topic_rows]
    concept_counts_by_topic: dict = {}
    if topic_ids:
        concept_counts_by_topic = dict(
            db.execute(
                select(Concept.topic_id, func.count(Concept.id))
                .where(Concept.topic_id.in_(topic_ids), Concept.user_id == current_user.id)
                .group_by(Concept.topic_id)
            ).all()
        )

    available_topics = [
        ExtractedTopicResponse(
            id=t.id,
            name=t.name,
            subject=t.subject,
            page_start=t.page_start,
            page_end=t.page_end,
            review_status=t.review_status,
            concept_count=int(concept_counts_by_topic.get(t.id, 0)),
        )
        for t in topic_rows
    ]

    all_concepts = list(db.scalars(select(Concept).where(Concept.user_id == current_user.id)))
    c_map = {c.id: c for c in all_concepts}

    mastery_states = list(
        db.scalars(
            select(ConceptMasteryState).where(
                ConceptMasteryState.user_id == current_user.id,
                ConceptMasteryState.total_attempts > 0,
            )
        )
    )
    overall_mastery = (
        round(sum(m.bkt_p_mastery for m in mastery_states) / len(mastery_states), 4)
        if mastery_states
        else None
    )

    # Subject-wise and Topic-wise mastery aggregations
    subj_buckets: dict[str, list[float]] = {}
    topic_buckets: dict[str, list[float]] = {}
    strong_concepts: list[ConceptMasteryBrief] = []
    weak_concepts: list[ConceptMasteryBrief] = []

    for st in mastery_states:
        c = c_map.get(st.concept_id)
        if c is None:
            continue
        subj_label = c.subject or "General"
        subj_buckets.setdefault(subj_label, []).append(st.bkt_p_mastery)
        t_label = topic_map.get(c.topic_id, "General") if c.topic_id else "General"
        topic_buckets.setdefault(t_label, []).append(st.bkt_p_mastery)

        brief = ConceptMasteryBrief(
            concept_id=c.id,
            concept_name=c.name,
            bkt_p_mastery=st.bkt_p_mastery,
            total_attempts=st.total_attempts,
        )
        if st.bkt_p_mastery >= 0.75 and st.total_attempts >= 2:
            strong_concepts.append(brief)
        elif st.bkt_p_mastery < 0.55:
            weak_concepts.append(brief)

    strong_concepts.sort(key=lambda x: x.bkt_p_mastery, reverse=True)
    weak_concepts.sort(key=lambda x: x.bkt_p_mastery)

    subject_mastery = [
        SubjectMasteryItem(
            subject=subj,
            average_mastery=round(sum(vals) / len(vals), 4),
            concept_count=len(vals),
        )
        for subj, vals in sorted(subj_buckets.items())
    ]
    topic_mastery = [
        TopicMasteryItem(
            topic_name=tname,
            average_mastery=round(sum(vals) / len(vals), 4),
            concept_count=len(vals),
        )
        for tname, vals in sorted(topic_buckets.items())
    ]

    # Root-cause highlights
    findings = list(
        db.scalars(
            select(RootCauseFinding)
            .where(
                RootCauseFinding.user_id == current_user.id,
                RootCauseFinding.finding_status != "dismissed",
            )
            .order_by(RootCauseFinding.confidence_level.desc())
        )
    )
    confirmed_rc_count = sum(1 for f in findings if f.finding_status == "confirmed")
    root_cause_highlights = [
        {
            "id": str(f.id),
            "weak_concept_name": c_map[f.weak_concept_id].name if f.weak_concept_id in c_map else "Concept",
            "root_cause_concept_name": c_map[f.root_cause_concept_id].name if f.root_cause_concept_id in c_map else "Prerequisite",
            "finding_status": f.finding_status,
            "confidence_level": f.confidence_level,
            "recommended_action": f.recommended_action,
        }
        for f in findings[:5]
    ]

    # Recent assessments
    assessments = list(
        db.scalars(
            select(Assessment)
            .options(selectinload(Assessment.responses).selectinload(StudentResponse.evaluation))
            .where(Assessment.user_id == current_user.id)
            .order_by(Assessment.started_at.desc())
            .limit(5)
        )
    )
    recent_assessments = []
    for a in assessments:
        scores = [r.evaluation.score for r in a.responses if r.evaluation is not None]
        recent_assessments.append(
            {
                "id": str(a.id),
                "mode": a.mode,
                "status": a.status,
                "response_count": len(a.responses),
                "average_score": round(sum(scores) / len(scores), 4) if scores else None,
                "started_at": a.started_at.isoformat(),
            }
        )

    # Upcoming revisions from latest roadmap version
    latest_ver = db.scalar(
        select(func.max(LearningRecommendation.roadmap_version)).where(
            LearningRecommendation.user_id == current_user.id
        )
    )
    upcoming_revisions: list[dict] = []
    if latest_ver is not None:
        rec_rows = list(
            db.scalars(
                select(LearningRecommendation)
                .where(
                    LearningRecommendation.user_id == current_user.id,
                    LearningRecommendation.roadmap_version == latest_ver,
                    LearningRecommendation.status != "completed",
                )
                .order_by(LearningRecommendation.priority_rank.asc())
                .limit(5)
            )
        )
        for rec in rec_rows:
            upcoming_revisions.append(
                {
                    "id": str(rec.id),
                    "concept_name": c_map[rec.concept_id].name if rec.concept_id in c_map else "Concept",
                    "priority_level": rec.priority_level,
                    "is_prerequisite": rec.is_prerequisite,
                    "estimated_study_minutes": rec.estimated_study_minutes,
                    "reassessment_due_at": rec.reassessment_due_at.isoformat(),
                }
            )

    # Recent learning progress snapshots
    history_rows = list(
        db.scalars(
            select(ConceptMasteryHistory)
            .where(ConceptMasteryHistory.user_id == current_user.id)
            .order_by(ConceptMasteryHistory.recorded_at.asc())
            .limit(20)
        )
    )
    mastery_progress = [
        {
            "recorded_at": h.recorded_at.isoformat(),
            "concept_name": c_map[h.concept_id].name if h.concept_id in c_map else "Concept",
            "bkt_p_mastery": h.bkt_p_mastery,
        }
        for h in history_rows
    ]

    return DashboardSummaryResponse(
        uploaded_documents_count=uploaded_count,
        processed_documents_count=processed_count,
        partial_or_failed_documents_count=partial_or_failed,
        extracted_topics_count=topics_count,
        extracted_concepts_count=concepts_count,
        overall_mastery=overall_mastery,
        confirmed_root_causes_count=confirmed_rc_count,
        recent_documents=recent_summaries,
        available_topics=available_topics,
        subject_mastery=subject_mastery,
        topic_mastery=topic_mastery,
        strong_concepts=strong_concepts[:5],
        weak_concepts=weak_concepts[:5],
        recent_assessments=recent_assessments,
        root_cause_highlights=root_cause_highlights,
        upcoming_revisions=upcoming_revisions,
        mastery_progress=mastery_progress,
    )
