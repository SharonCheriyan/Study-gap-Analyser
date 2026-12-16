import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.models.user import JSONType


class Assessment(Base):
    """Student diagnostic, adaptive, or reassessment session."""

    __tablename__ = "assessments"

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
    subject: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mode: Mapped[str] = mapped_column(String(30), default="adaptive", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="in_progress", nullable=False)
    target_concept_ids_json: Mapped[list[str]] = mapped_column(
        JSONType,
        default=list,
        nullable=False,
    )
    current_difficulty: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    responses: Mapped[list["StudentResponse"]] = relationship(
        back_populates="assessment",
        cascade="all, delete-orphan",
        order_by="StudentResponse.submitted_at",
    )

    __table_args__ = (Index("ix_assessments_user_started", "user_id", "started_at"),)


class StudentResponse(Base):
    """Individual answer submitted by a student during an assessment."""

    __tablename__ = "student_responses"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    assessment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assessments.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("questions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    concept_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("concepts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    response_payload_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType,
        default=dict,
        nullable=False,
    )
    response_time_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        nullable=False,
    )

    assessment: Mapped["Assessment"] = relationship(back_populates="responses")
    evaluation: Mapped["EvaluationResult | None"] = relationship(
        back_populates="response",
        uselist=False,
        cascade="all, delete-orphan",
    )


class EvaluationResult(Base):
    """Structured deterministic, sandboxed, or LLM-rubric evaluation of a response."""

    __tablename__ = "evaluation_results"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    response_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("student_responses.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    grading_method: Mapped[str] = mapped_column(String(30), nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    correct_criteria_json: Mapped[list[str]] = mapped_column(
        JSONType,
        default=list,
        nullable=False,
    )
    missing_criteria_json: Mapped[list[str]] = mapped_column(
        JSONType,
        default=list,
        nullable=False,
    )
    detected_misconceptions_json: Mapped[list[str]] = mapped_column(
        JSONType,
        default=list,
        nullable=False,
    )
    supporting_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_level: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        nullable=False,
    )

    response: Mapped["StudentResponse"] = relationship(back_populates="evaluation")
