import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { startStudySession, endStudySession, logStudySessionEvent, type LogEventPayload } from "../api/studySessions";

interface StudySessionContextValue {
  isActive: boolean;
  elapsedSeconds: number;
  start: () => Promise<void>;
  end: () => Promise<void>;
  logActivity: (payload: LogEventPayload) => void;
}

export const StudySessionContext = createContext<StudySessionContextValue | null>(null);

export function StudySessionProvider({ children }: { children: ReactNode }) {
  const [isActive, setIsActive] = useState(false);

  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const sessionIdRef = useRef<number | null>(null);
  const endingRef = useRef(false);
  // A session the lock started itself must not become a reason to stay locked,
  // or meeting the daily goal would never release the screen.
  const autoStartedRef = useRef(false);

  // In the desktop shell a study session holds the screen for its duration, so the
  // focus timer cannot run while the student is in another app.
  useEffect(() => {
    window.studyLock?.setSessionActive?.(isActive && !autoStartedRef.current);
  }, [isActive]);

  // Read through refs so the lock handler below, registered once, always sees
  // current values rather than the ones captured on first render.
  const isActiveRef = useRef(isActive);
  isActiveRef.current = isActive;
  const startRef = useRef<() => Promise<void>>(async () => {});
  const finishRef = useRef<() => Promise<void>>(async () => {});

  // When the shell locks the screen - because the daily goal is unmet - the session
  // should already be running. Otherwise the student stares at a locked machine while
  // nothing counts towards the goal that would unlock it.
  useEffect(() => {
    const bridge = window.studyLock;
    if (!bridge) return;
    bridge.onLockChange((locked) => {
      if (locked && !isActiveRef.current) {
        autoStartedRef.current = true;
        void startRef.current();
      } else if (!locked && isActiveRef.current && autoStartedRef.current) {
        // Only close what the lock opened; a session the student started by hand is
        // theirs to end.
        autoStartedRef.current = false;
        void finishRef.current();
      }
    });
  }, []);

  async function start() {
    try {
      const session = await startStudySession();
      sessionIdRef.current = session.id;
    } catch {
      // couldn't start a tracked session - fall back to a local-only timer
      sessionIdRef.current = null;
    }
    setElapsedSeconds(0);
    setIsActive(true);
  }

  async function finishSession() {
    if (endingRef.current) return;
    endingRef.current = true;
    const sessionId = sessionIdRef.current;
    sessionIdRef.current = null;
    setIsActive(false);
    setElapsedSeconds(0);
    if (sessionId !== null) {
      try {
        await endStudySession(sessionId);
      } catch {
        // best-effort - nothing the user can do about a failed close call
      }
    }
    endingRef.current = false;
  }

  startRef.current = start;
  finishRef.current = finishSession;

  /** Started from the UI: this one does hold the screen. */
  async function startManually() {
    autoStartedRef.current = false;
    await start();
  }

  async function end() {
    await finishSession();
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    }
  }

  function logActivity(payload: LogEventPayload) {
    const sessionId = sessionIdRef.current;
    if (sessionId === null || payload.duration_seconds <= 0) return;
    logStudySessionEvent(sessionId, payload).catch(() => {
      // best-effort logging - a dropped event shouldn't interrupt studying
    });
  }

  useEffect(() => {
    if (!isActive) return;
    const interval = setInterval(() => setElapsedSeconds((s) => s + 1), 1000);
    return () => clearInterval(interval);
  }, [isActive]);

  useEffect(() => {
    function handleFullscreenChange() {
      if (!document.fullscreenElement) finishSession();
    }
    document.addEventListener("fullscreenchange", handleFullscreenChange);
    return () => document.removeEventListener("fullscreenchange", handleFullscreenChange);
  }, []);

  return (
    <StudySessionContext.Provider value={{ isActive, elapsedSeconds, start: startManually, end, logActivity }}>
      {children}
    </StudySessionContext.Provider>
  );
}

export function useStudySession(): StudySessionContextValue {
  const ctx = useContext(StudySessionContext);
  if (!ctx) throw new Error("useStudySession must be used within a StudySessionProvider");
  return ctx;
}
