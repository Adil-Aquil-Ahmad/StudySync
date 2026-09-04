from sqlalchemy.orm import Session, selectinload

from app.models.enrollment import StudentEnrollment
from app.models.goal import AcademicGoal
from app.models.progress import StudentTopicProgress
from app.models.student import Student
from app.models.subject import Subject
from app.services.analytics_service import get_student_analytics

MENTOR_SYSTEM_INSTRUCTIONS = """You are an AI academic mentor for a student on the AI Student Mentor platform.
Use the STUDENT CONTEXT below to personalize every response: adapt explanation difficulty to the student's
current performance, prioritize their weak topics, and reference their active goals when relevant.
Answer primarily using the student's prescribed syllabus and study material. If asked something outside
their syllabus, answer helpfully but note it isn't part of their current coursework.
Do not claim to know the student's emotional state; base guidance only on the performance data provided."""


def build_context(db: Session, student_id: int) -> str:
    student = db.get(Student, student_id)
    if student is None:
        return MENTOR_SYSTEM_INSTRUCTIONS

    enrollment = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == student_id, StudentEnrollment.active.is_(True))
        .first()
    )

    lines = [MENTOR_SYSTEM_INSTRUCTIONS, "", "STUDENT CONTEXT", "", "STUDENT", f"Name: {student.name}"]
    if enrollment:
        lines.append(f"Course: {enrollment.course}")
        lines.append(f"Semester: {enrollment.semester}")

    lines.append("")
    lines.append("SYLLABUS PROGRESS")
    if enrollment:
        subjects = (
            db.query(Subject)
            .options(selectinload(Subject.topics))
            .filter(Subject.course == enrollment.course, Subject.semester == enrollment.semester)
            .all()
        )
        progress_by_topic = {
            row.topic_id: row.status
            for row in db.query(StudentTopicProgress).filter(StudentTopicProgress.student_id == student_id).all()
        }
        for subject in subjects:
            lines.append(f"{subject.name}:")
            for topic in subject.topics:
                status = progress_by_topic.get(topic.id, "not_started")
                lines.append(f"  - {topic.title}: {status}")
    else:
        lines.append("No active enrollment found.")

    analytics = get_student_analytics(db, student_id)
    lines.append("")
    lines.append("PERFORMANCE")
    if analytics.topics:
        for topic in analytics.topics:
            lines.append(f"{topic.topic_title}: {topic.accuracy_percent}% ({topic.classification})")
    else:
        lines.append("No quiz attempts yet.")

    lines.append("")
    lines.append("WEAK TOPICS")
    if analytics.weak_topics:
        for topic in analytics.weak_topics:
            lines.append(f"- {topic.topic_title} ({topic.accuracy_percent}%)")
    else:
        lines.append("None identified yet.")

    goals = db.query(AcademicGoal).filter(AcademicGoal.student_id == student_id, AcademicGoal.status == "active").all()
    lines.append("")
    lines.append("GOALS")
    if goals:
        for goal in goals:
            lines.append(f"- {goal.description} (target: {goal.target_date})")
    else:
        lines.append("No active goals.")

    return "\n".join(lines)
