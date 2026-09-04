# SIH-207 — AI Student Mentor

## Student Innovation - Smart Education

**Problem Statement ID:** 26207
**Organization:** AICTE
**Department:** AICTE, MIC-Student Innovation
**Category:** Software
**Theme:** Smart Education

### Description

Smart education is a concept that describes learning in the digital age. It enables learners to learn more effectively, efficiently, flexibly and comfortably.

This project is a personalised AI academic mentor: it tracks a student's semester-wise syllabus, runs topic-tests with server-side scoring, surfaces weak/strong topics from real performance data, and grounds an AI mentor chat in that student's actual academic context (syllabus progress, quiz history, weak topics, goals) rather than a generic chatbot.

## Phase 1 scope (implemented)

1. Student profile & semester-wise syllabus tracking
2. Progress tracking (topic status, completion %, academic goals)
3. Quiz/test engine (MCQ, numerical, short-answer) with server-side scoring
4. Performance analytics (topic-wise accuracy, weak/strong topic detection)
5. AI Mentor chat, grounded in live student context via a swappable LLM provider

Deferred to later phases (per the product plan): YouTube relevance filtering, RAG over notes, adaptive question difficulty, focus/screen control, learning-state analysis.

## Tech stack

- **Backend:** FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL, Argon2 password hashing, JWT auth
- **Frontend:** React + Vite + TypeScript, TanStack Query, React Router, Tailwind CSS
- **AI Mentor:** Provider-agnostic `LLMService` interface — ships with `AnthropicProvider` and `GeminiProvider`; swapping providers is a config change, not a rewrite
- **Tests:** pytest (backend, SQLite in-memory test DB) and Vitest + React Testing Library (frontend)

## Prerequisites

- Docker Desktop (for PostgreSQL) — or a local PostgreSQL instance
- Python 3.12+
- Node.js 20+

## Setup

### 1. Start PostgreSQL

```bash
docker compose up -d db
```

### 2. Backend

```bash
cd backend
python -m venv .venv
./.venv/Scripts/pip install -r requirements.txt   # or .venv/bin/pip on macOS/Linux
cp .env.example .env
# edit .env: set JWT_SECRET_KEY to a random value, and either ANTHROPIC_API_KEY or GEMINI_API_KEY
./.venv/Scripts/python -m alembic upgrade head
./.venv/Scripts/python -m scripts.seed_data       # sample subjects/topics/quizzes for local dev
./.venv/Scripts/python -m uvicorn app.main:app --reload
```

Backend runs at `http://localhost:8000` (interactive docs at `/docs`).

### 3. Frontend

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Frontend runs at `http://localhost:5173`.

### Alternative: full Docker Compose

```bash
docker compose up --build
```

Brings up Postgres, backend, and frontend together (requires `backend/.env` and `frontend/.env` to already exist, per the steps above).

## Configuring the AI Mentor

`LLMService` (`backend/app/services/llm_service.py`) is a provider-agnostic interface. `get_llm_service()` picks a provider based on which API key is set in `backend/.env`:

- `GEMINI_API_KEY` set → uses `GeminiProvider` (model from `LLM_MODEL`, default `gemini-3.6-flash`)
- otherwise, `ANTHROPIC_API_KEY` set → uses `AnthropicProvider`
- neither set → the mentor chat endpoint returns a clean `503` explaining what's missing, instead of crashing

## Running tests

**Backend:**

```bash
cd backend
./.venv/Scripts/python -m pytest tests/ -v
```

**Frontend:**

```bash
cd frontend
npm test
```

## Project structure

```
backend/
  app/
    core/        config, database, security (JWT, Argon2)
    models/      SQLAlchemy models
    schemas/     Pydantic request/response schemas
    api/routes/  auth, students, syllabus, goals, quizzes, analytics, mentor
    services/    analytics_service, context_builder, llm_service
  alembic/       migrations
  tests/         pytest suite
  scripts/       seed_data.py
frontend/
  src/
    api/         typed API clients (one per resource)
    pages/       route-level components
    components/  shared components (ProtectedRoute, etc.)
    hooks/       auth token helpers
docker-compose.yml
```
