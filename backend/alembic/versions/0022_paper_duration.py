"""store how long a question paper allows

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-07

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: Union[str, None] = "0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Nullable: papers created before this, and papers imported from a PDF, have no
    # stated duration. The printed paper falls back to one derived from the marks.
    op.add_column("question_paper", sa.Column("duration_minutes", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("question_paper", "duration_minutes")
