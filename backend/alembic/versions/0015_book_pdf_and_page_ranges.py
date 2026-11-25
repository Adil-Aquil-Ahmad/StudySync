"""store the book PDF and each chapter's page range

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-01

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: Union[str, None] = "0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("subject", sa.Column("file_path", sa.String(length=500), nullable=True))
    op.add_column("subject", sa.Column("page_count", sa.Integer(), nullable=True))
    op.add_column("syllabus_topic", sa.Column("start_page", sa.Integer(), nullable=True))
    op.add_column("syllabus_topic", sa.Column("end_page", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("syllabus_topic", "end_page")
    op.drop_column("syllabus_topic", "start_page")
    op.drop_column("subject", "page_count")
    op.drop_column("subject", "file_path")
