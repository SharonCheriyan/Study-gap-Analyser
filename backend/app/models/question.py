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


class Question(Base):
    """Generated diagnostic/practice question anchored to a concept and source document."""

    __tablename__ = "questions"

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
    concept_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("concepts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    prerequisite_concept_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("concepts.id", ondelete="SET NULL"),
        nullable=True,
    )
    learning_objective_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_objectives.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    subject: Mapped[str | None] = mapped_column(String(120), nullable=True)
    topic_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subtopic_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    question_type: Mapped[str] = mapped_column(String(40), nullable=False)
    bloom_level: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    correct_answer_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType,
        default=dict,
        nullable=False,
    )
    numeric_tolerance: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_cases_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType,
        default=list,
        nullable=False,
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    evaluation_rubric_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType,
        default=dict,
        nullable=False,
    )
    source_page_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    generation_mode: Mapped[str] = mapped_column(String(20), default="bank", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        nullable=False,
    )

    validation: Mapped["QuestionValidation | None"] = relationship(
        back_populates="question",
        uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_questions_user_concept_active", "user_id", "concept_id", "is_active"),
    )


class QuestionValidation(Base):
    """Automated quality, grounding, duplicate, and answer-key validation result."""

    __tablename__ = "question_validations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("questions.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    grounded_in_source: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    answer_key_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ambiguity_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    duplicate_similarity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    validator_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    validated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        nullable=False,
    )

    question: Mapped["Question"] = relationship(back_populates="validation")
