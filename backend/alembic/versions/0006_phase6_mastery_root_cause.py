"""Phase 6: concept_mastery_state, concept_mastery_history, misconceptions, root_cause_findings

Revision ID: 0006_phase6_mastery_root_cause
Revises: 0005_phase5_assessments
Create Date: 2026-12-15
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_phase6_mastery_root_cause"
down_revision: Union[str, None] = "0005_phase5_assessments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "concept_mastery_state",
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
        sa.Column("rule_based_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("bkt_p_mastery", sa.Float(), nullable=False, server_default="0.25"),
        sa.Column("bkt_p_init", sa.Float(), nullable=False, server_default="0.25"),
        sa.Column("bkt_p_learn", sa.Float(), nullable=False, server_default="0.15"),
        sa.Column("bkt_p_guess", sa.Float(), nullable=False, server_default="0.20"),
        sa.Column("bkt_p_slip", sa.Float(), nullable=False, server_default="0.10"),
        sa.Column("total_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("correct_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_assessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "concept_id", name="uq_concept_mastery_user_concept"),
    )
    op.create_index("ix_concept_mastery_state_user_id", "concept_mastery_state", ["user_id"])
    op.create_index("ix_concept_mastery_state_concept_id", "concept_mastery_state", ["concept_id"])

    op.create_table(
        "concept_mastery_history",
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
            "assessment_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("assessments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "response_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("student_responses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_based_score", sa.Float(), nullable=False),
        sa.Column("bkt_p_mastery", sa.Float(), nullable=False),
        sa.Column("bkt_params_json", sa.JSON(), nullable=False),
        sa.Column("evidence_weight", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_concept_mastery_history_user_id", "concept_mastery_history", ["user_id"])
    op.create_index("ix_concept_mastery_history_concept_id", "concept_mastery_history", ["concept_id"])
    op.create_index("ix_concept_mastery_history_assessment_id", "concept_mastery_history", ["assessment_id"])
    op.create_index("ix_concept_mastery_history_response_id", "concept_mastery_history", ["response_id"])
    op.create_index(
        "ix_mastery_history_user_concept_time",
        "concept_mastery_history",
        ["user_id", "concept_id", "recorded_at"],
    )

    op.create_table(
        "misconceptions",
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
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("supporting_response_ids_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_misconceptions_user_id", "misconceptions", ["user_id"])
    op.create_index("ix_misconceptions_concept_id", "misconceptions", ["concept_id"])

    op.create_table(
        "root_cause_findings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "weak_concept_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("concepts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "root_cause_concept_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("concepts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("finding_status", sa.String(length=20), nullable=False, server_default="hypothesis"),
        sa.Column("evidence_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("supporting_evidence_json", sa.JSON(), nullable=False),
        sa.Column("confidence_level", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id",
            "weak_concept_id",
            "root_cause_concept_id",
            name="uq_root_cause_pair",
        ),
    )
    op.create_index("ix_root_cause_findings_user_id", "root_cause_findings", ["user_id"])
    op.create_index("ix_root_cause_findings_weak_concept_id", "root_cause_findings", ["weak_concept_id"])
    op.create_index(
        "ix_root_cause_findings_root_cause_concept_id",
        "root_cause_findings",
        ["root_cause_concept_id"],
    )


def downgrade() -> None:
    op.drop_table("root_cause_findings")
    op.drop_table("misconceptions")
    op.drop_table("concept_mastery_history")
    op.drop_table("concept_mastery_state")
