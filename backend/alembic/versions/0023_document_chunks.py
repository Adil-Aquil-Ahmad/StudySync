"""retrieval index over the student's own material, and mentor answer sources

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: Union[str, None] = "0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "document_chunk",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("student.id"), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=True),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("chapter_number", sa.String(50), nullable=True),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", sa.JSON(), nullable=True),
        sa.Column("embedding_model", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_document_chunk_student_id", "document_chunk", ["student_id"])
    op.create_index(
        "ix_document_chunk_source", "document_chunk", ["student_id", "source_type", "source_id"]
    )
    # The passages an assistant reply was grounded in, so the UI can cite them.
    op.add_column("mentor_message", sa.Column("sources", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("mentor_message", "sources")
    op.drop_index("ix_document_chunk_source", table_name="document_chunk")
    op.drop_index("ix_document_chunk_student_id", table_name="document_chunk")
    op.drop_table("document_chunk")
