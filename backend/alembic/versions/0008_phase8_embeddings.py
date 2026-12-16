"""Phase 8: add portable pgvector/JSON embedding column to document_chunks

Revision ID: 0008_phase8_embeddings
Revises: 0007_phase7_roadmap
Create Date: 2026-12-15
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from app.db.vector_types import EmbeddingVector

revision: str = "0008_phase8_embeddings"
down_revision: Union[str, None] = "0007_phase7_roadmap"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    with op.batch_alter_table("document_chunks") as batch_op:
        batch_op.add_column(
            sa.Column("embedding", EmbeddingVector(768), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("document_chunks") as batch_op:
        batch_op.drop_column("embedding")
