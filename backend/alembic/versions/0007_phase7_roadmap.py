"""Phase 7: learning_recommendations table

Revision ID: 0007_phase7_roadmap
Revises: 0006_phase6_mastery_root_cause
Create Date: 2026-12-15
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_phase7_roadmap"
down_revision: Union[str, None] = "0006_phase6_mastery_root_cause"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "learning_recommendations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("roadmap_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "concept_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("concepts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("priority_rank", sa.Integer(), nullable=False),
        sa.Column("priority_level", sa.String(length=20), nullable=False, server_default="medium"),
        sa.Column("is_prerequisite", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("suggested_question_ids_json", sa.JSON(), nullable=False),
        sa.Column("estimated_study_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("reassessment_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_learning_recommendations_user_id", "learning_recommendations", ["user_id"])
    op.create_index("ix_learning_recommendations_concept_id", "learning_recommendations", ["concept_id"])
    op.create_index(
        "ix_learning_rec_user_version_rank",
        "learning_recommendations",
        ["user_id", "roadmap_version", "priority_rank"],
    )


def downgrade() -> None:
    op.drop_index("ix_learning_rec_user_version_rank", table_name="learning_recommendations")
    op.drop_index("ix_learning_recommendations_concept_id", table_name="learning_recommendations")
    op.drop_index("ix_learning_recommendations_user_id", table_name="learning_recommendations")
    op.drop_table("learning_recommendations")
