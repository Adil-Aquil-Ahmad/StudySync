# StudySync Desktop - lock-at-login plan

Goal: on a student's Windows PC, StudySync opens first when they sign in and holds the
screen until the day's study is done (set minutes of active study **plus** a passed quiz).
A parent PIN is the only early way out. It still fails open when the app itself breaks.

## Decisions (agreed 2026-12-26)

| Topic | Decision |
|---|---|
| Shell | Electron, wrapping the existing React app (already in `desktop/`) |
| Unlock rule | Required active-study minutes, then a short quiz on what was studied, passed |
| Early exit | Parent PIN (exists: `/study-lock/unlock`, Argon2 hash); auto-unlock if the local server is unreachable |
| Builds | **Lite**: backend + database run locally, AI through the student's own Gemini / Groq keys entered at setup. **Nemotron**: same, plus local Nemotron model for capable PCs |

## What already exists

- `desktop/src/main.js` - kiosk window, refocus loop, blocked shortcuts, fail-open after 3 unreachable polls, Escape opens PIN prompt with attempt cooldown.
- Backend `/study-lock/today | goal | unlock`, `DailyStudyGoal`, `DailyStudyProgress` (credited seconds, override count), `study_credit_service`.
- Frontend `useStudyLock`, `useActivityCredit`.

## Phases

### 1. Unlock rule: minutes + quiz  (backend + web, testable on Mac)
- `DailyStudyGoal`: add `require_quiz` (default true) and `quiz_pass_percent` (default 60).
- `/study-lock/today` returns a `phase`: `study` -> `quiz` -> `done`.
- Quiz phase: generate a short quiz from the topics studied today (session events carry `topic_id`), built from the student's own material like every other quiz. Passing it completes the day; failing offers a fresh quiz.
- Lock screen UI shows minutes left, then the quiz.

### 2. Take over at Windows sign-in
- Installer registers StudySync to start at sign-in for the student account (`HKCU\...\Run` plus `app.setLoginItemSettings`).
- Watchdog: a Windows Scheduled Task (every minute, at logon) relaunches StudySync if it is not running while today is not done. Killing it from Task Manager only buys seconds, and each relaunch is recorded as an override.
- Optional **strict mode** (parent runs `strict-mode.ps1` as admin once, `-Undo` reverses): on the student's account disable Task Manager, sign-out/switch-user from Ctrl+Alt+Del, and registry editing. Ctrl+Alt+Del itself cannot be blocked by any app; this is the supported way to close its escapes.
- Never blocks shutdown or restart.

### 3. Lite build (local server, student's API keys)
- Database: SQLite for desktop (test suite already runs on SQLite; verify every Alembic migration on it).
- Backend packaged with PyInstaller as `studysync-server.exe`, started and stopped by Electron on a free local port.
- Built frontend served by the backend, so the shell loads one local origin.
- First-run setup wizard: create student account, parent PIN, daily minutes, Gemini / Groq API keys (checked with a test call), stored in the app's user-data folder - never in the installer.

### 4. Nemotron build
- Same as Lite, plus a local model runtime (Ollama) with the Nemotron model; `PREFER_LOCAL_LLM=true`, cloud keys optional as fallback.
- Setup checks RAM / GPU and recommends Lite on weaker PCs.

### 5. Verify on a real Windows PC
- Cannot be tested from macOS: sign-in takeover, watchdog, strict mode, installer.
- Unsigned installers show a SmartScreen warning until a code-signing certificate is bought.
