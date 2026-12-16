"""Phase 3: topic duplicate/conflict tracking and relationship validation metadata

Revision ID: 0003_phase3_knowledge_graph
Revises: 0002_phase2_documents_concepts
Create Date: 2026-12-14
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_phase3_knowledge_graph"
down_revision: Union[str, None] = "0002_phase2_documents_concepts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("topics") as batch_op:
        batch_op.add_column(
            sa.Column("duplicate_of_topic_id", sa.Uuid(as_uuid=True), nullable=True)
        )
        batch_op.add_column(sa.Column("conflict_notes", sa.Text(), nullable=True))
        batch_op.create_foreign_key(
            "fk_topics_duplicate_of_topic_id",
            "topics",
            ["duplicate_of_topic_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("concept_relationships") as batch_op:
        batch_op.add_column(sa.Column("validation_reason", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "created_by",
                sa.String(length=20),
                nullable=False,
                server_default="ai",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("concept_relationships") as batch_op:
        batch_op.drop_column("created_by")
        batch_op.drop_column("validation_reason")

    with op.batch_alter_table("topics") as batch_op:
        batch_op.drop_constraint("fk_topics_duplicate_of_topic_id", type_="foreignkey")
        batch_op.drop_column("conflict_notes")
        batch_op.drop_column("duplicate_of_topic_id")
