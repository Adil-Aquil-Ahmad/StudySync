from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class KnowledgeConcept(Base):
    """A concept taught in one chapter of a student's material - a node of their
    knowledge graph (subject -> chapter -> concept), exported as Open Knowledge Format.

    Prerequisites are stored by name and resolved against the student's other concepts
    when the graph is read, so a chapter can name a concept from a chapter that has not
    been analysed yet and the edge appears as soon as it is.
    """

    __tablename__ = "knowledge_concept"
    __table_args__ = (UniqueConstraint("topic_id", "slug", name="uq_knowledge_concept_topic_slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False, index=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("syllabus_topic.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    prerequisite_names: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
