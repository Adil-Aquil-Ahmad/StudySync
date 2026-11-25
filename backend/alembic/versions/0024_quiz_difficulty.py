"""record the adaptive difficulty a quiz was generated at

Revision ID: 0024
Revises: 0023
Create Date: 2026-11-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: Union[str, None] = "0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Nullable: quizzes generated before adaptive difficulty have no recorded target.
    op.add_column("quiz", sa.Column("difficulty_band", sa.String(20), nullable=True))
    op.add_column("quiz", sa.Column("target_mix", sa.JSON(), nullable=True))
    op.add_column("quiz", sa.Column("difficulty_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("quiz", "difficulty_reason")
    op.drop_column("quiz", "target_mix")
    op.drop_column("quiz", "difficulty_band")
