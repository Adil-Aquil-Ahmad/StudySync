from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    activity,
    question_bank,
    packs,
    analytics,
    auth,
    books,
    goals,
    mentor,
    model_analytics,
    knowledge,
    question_papers,
    rag,
    quizzes,
    students,
    study_lock,
    study_mode,
    study_sessions,
    syllabus,
    syllabus_import,
    youtube,
)
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(title="AI Student Mentor API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(students.router)
app.include_router(books.router)
app.include_router(question_bank.router)
app.include_router(packs.router)
app.include_router(syllabus.router)
app.include_router(syllabus_import.router)
app.include_router(goals.router)
app.include_router(quizzes.router)
app.include_router(analytics.router)
app.include_router(mentor.router)
app.include_router(question_papers.router)
app.include_router(model_analytics.router)
app.include_router(activity.router)
app.include_router(youtube.router)
app.include_router(study_sessions.router)
app.include_router(study_mode.router)
app.include_router(study_lock.router)
app.include_router(rag.router)
app.include_router(knowledge.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
