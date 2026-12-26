"""Daily lock: a passed quiz on top of the required minutes.

Revision ID: 0026
Revises: 0025
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: Union[str, None] = "0025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # batch_alter_table keeps this working on SQLite, which the desktop build uses.
    with op.batch_alter_table("daily_study_goal") as batch:
        batch.add_column(sa.Column("require_quiz", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("quiz_pass_percent", sa.Integer(), nullable=False, server_default="60"))
    with op.batch_alter_table("daily_study_progress") as batch:
        batch.add_column(sa.Column("quiz_passed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("daily_study_progress") as batch:
        batch.drop_column("quiz_passed_at")
    with op.batch_alter_table("daily_study_goal") as batch:
        batch.drop_column("quiz_pass_percent")
        batch.drop_column("require_quiz")
