# StudySync Desktop

Electron shell that holds the screen until the day's study goal is met.

## Run in development

```bash
# backend + web app must already be running
cd desktop && npm run dev
```

`STUDYSYNC_URL` selects what the shell loads (default `http://localhost:5173`).

## How the lock decides

The backend is the only authority. `GET /study-lock/today` returns `should_lock`,
and the shell does exactly what it says.

- The **renderer** owns the auth token, so it performs the fetch.
- The **main process** owns the window, so it applies the result.

## It fails open, on purpose

A child must never be stuck because something broke. The lock releases when:

- the backend is unreachable 3 polls in a row,
- no goal is configured, or enforcement is off,
- a parent enters the unlock code.

## What it does not do

This is a deterrent, not a cage. Task Manager, a second user account, or safe mode
will end it. Those escapes are recorded as overrides so a parent can see them.
It never blocks shutdown or restart.

## First run

`npm install` needs Electron's postinstall:

```bash
npm approve-scripts --allow-scripts-pending
```
