"""link study session events to the chapter they were spent on

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-01

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: Union[str, None] = "0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("study_session_event", sa.Column("topic_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_session_event_topic", "study_session_event", "syllabus_topic", ["topic_id"], ["id"]
    )
    op.create_index("ix_study_session_event_topic_id", "study_session_event", ["topic_id"])


def downgrade() -> None:
    op.drop_index("ix_study_session_event_topic_id", table_name="study_session_event")
    op.drop_constraint("fk_session_event_topic", "study_session_event", type_="foreignkey")
    op.drop_column("study_session_event", "topic_id")
