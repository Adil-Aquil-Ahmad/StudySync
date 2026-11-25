"""knowledge graph concepts per chapter (exported as Open Knowledge Format)

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: Union[str, None] = "0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "knowledge_concept",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("student.id"), nullable=False),
        sa.Column(
            "topic_id", sa.Integer(), sa.ForeignKey("syllabus_topic.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("prerequisite_names", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("topic_id", "slug", name="uq_knowledge_concept_topic_slug"),
    )
    op.create_index("ix_knowledge_concept_student_id", "knowledge_concept", ["student_id"])
    op.create_index("ix_knowledge_concept_topic_id", "knowledge_concept", ["topic_id"])


def downgrade() -> None:
    op.drop_index("ix_knowledge_concept_topic_id", table_name="knowledge_concept")
    op.drop_index("ix_knowledge_concept_student_id", table_name="knowledge_concept")
    op.drop_table("knowledge_concept")
