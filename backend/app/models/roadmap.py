import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.user import JSONType


class LearningRecommendation(Base, TimestampMixin):
    """Prerequisite-ordered personalized learning roadmap item for a student."""

    __tablename__ = "learning_recommendations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    roadmap_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    concept_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("concepts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    priority_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    priority_level: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    is_prerequisite: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_question_ids_json: Mapped[list[str]] = mapped_column(
        JSONType,
        default=list,
        nullable=False,
    )
    estimated_study_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    reassessment_due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)

    __table_args__ = (
        Index("ix_learning_rec_user_version_rank", "user_id", "roadmap_version", "priority_rank"),
    )
