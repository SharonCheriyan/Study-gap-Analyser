"""Phase 5: assessments, student_responses, and evaluation_results tables

Revision ID: 0005_phase5_assessments
Revises: 0004_phase4_questions
Create Date: 2026-12-14
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase5_assessments"
down_revision: Union[str, None] = "0004_phase4_questions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("subject", sa.String(length=120), nullable=True),
        sa.Column("mode", sa.String(length=30), nullable=False, server_default="adaptive"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="in_progress"),
        sa.Column("target_concept_ids_json", sa.JSON(), nullable=False),
        sa.Column("current_difficulty", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_assessments_user_id", "assessments", ["user_id"])
    op.create_index("ix_assessments_user_started", "assessments", ["user_id", "started_at"])

    op.create_table(
        "student_responses",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "assessment_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("assessments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "concept_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("concepts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("response_payload_json", sa.JSON(), nullable=False),
        sa.Column("response_time_seconds", sa.Integer(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_student_responses_assessment_id", "student_responses", ["assessment_id"])
    op.create_index("ix_student_responses_user_id", "student_responses", ["user_id"])
    op.create_index("ix_student_responses_question_id", "student_responses", ["question_id"])
    op.create_index("ix_student_responses_concept_id", "student_responses", ["concept_id"])

    op.create_table(
        "evaluation_results",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "response_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("student_responses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("grading_method", sa.String(length=30), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("correct_criteria_json", sa.JSON(), nullable=False),
        sa.Column("missing_criteria_json", sa.JSON(), nullable=False),
        sa.Column("detected_misconceptions_json", sa.JSON(), nullable=False),
        sa.Column("supporting_explanation", sa.Text(), nullable=False),
        sa.Column("confidence_level", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_evaluation_results_response_id",
        "evaluation_results",
        ["response_id"],
        unique=True,
    )
    op.create_index("ix_evaluation_results_user_id", "evaluation_results", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_evaluation_results_user_id", table_name="evaluation_results")
    op.drop_index("ix_evaluation_results_response_id", table_name="evaluation_results")
    op.drop_table("evaluation_results")
    op.drop_index("ix_student_responses_concept_id", table_name="student_responses")
    op.drop_index("ix_student_responses_question_id", table_name="student_responses")
    op.drop_index("ix_student_responses_user_id", table_name="student_responses")
    op.drop_index("ix_student_responses_assessment_id", table_name="student_responses")
    op.drop_table("student_responses")
    op.drop_index("ix_assessments_user_started", table_name="assessments")
    op.drop_index("ix_assessments_user_id", table_name="assessments")
    op.drop_table("assessments")
