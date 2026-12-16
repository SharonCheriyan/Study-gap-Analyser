"""Phase 4: questions and question_validations tables

Revision ID: 0004_phase4_questions
Revises: 0003_phase3_knowledge_graph
Create Date: 2026-12-14
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_phase4_questions"
down_revision: Union[str, None] = "0003_phase3_knowledge_graph"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "questions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "concept_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("concepts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "prerequisite_concept_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("concepts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "learning_objective_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learning_objectives.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("subject", sa.String(length=120), nullable=True),
        sa.Column("topic_name", sa.String(length=255), nullable=True),
        sa.Column("subtopic_name", sa.String(length=255), nullable=True),
        sa.Column("question_type", sa.String(length=40), nullable=False),
        sa.Column("bloom_level", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("difficulty", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("options_json", sa.JSON(), nullable=False),
        sa.Column("correct_answer_json", sa.JSON(), nullable=False),
        sa.Column("numeric_tolerance", sa.Float(), nullable=True),
        sa.Column("test_cases_json", sa.JSON(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("evaluation_rubric_json", sa.JSON(), nullable=False),
        sa.Column("source_page_ref", sa.String(length=100), nullable=True),
        sa.Column("generation_mode", sa.String(length=20), nullable=False, server_default="bank"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_questions_user_id", "questions", ["user_id"])
    op.create_index("ix_questions_concept_id", "questions", ["concept_id"])
    op.create_index("ix_questions_source_document_id", "questions", ["source_document_id"])
    op.create_index(
        "ix_questions_user_concept_active",
        "questions",
        ["user_id", "concept_id", "is_active"],
    )

    op.create_table(
        "question_validations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "question_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("grounded_in_source", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("answer_key_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ambiguity_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("duplicate_similarity", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("validator_notes", sa.Text(), nullable=True),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_question_validations_question_id",
        "question_validations",
        ["question_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_question_validations_question_id", table_name="question_validations")
    op.drop_table("question_validations")
    op.drop_index("ix_questions_user_concept_active", table_name="questions")
    op.drop_index("ix_questions_source_document_id", table_name="questions")
    op.drop_index("ix_questions_concept_id", table_name="questions")
    op.drop_index("ix_questions_user_id", table_name="questions")
    op.drop_table("questions")
