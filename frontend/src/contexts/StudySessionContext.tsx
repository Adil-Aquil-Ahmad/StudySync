import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { startStudySession, endStudySession, logStudySessionEvent, type LogEventPayload } from "../api/studySessions";

interface StudySessionContextValue {
  isActive: boolean;
  elapsedSeconds: number;
  start: () => Promise<void>;
  end: () => Promise<void>;
  logActivity: (payload: LogEventPayload) => void;
}

const StudySessionContext = createContext<StudySessionContextValue | null>(null);

export function StudySessionProvider({ children }: { children: ReactNode }) {
  const [isActive, setIsActive] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const sessionIdRef = useRef<number | null>(null);
  const endingRef = useRef(false);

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
    <StudySessionContext.Provider value={{ isActive, elapsedSeconds, start, end, logActivity }}>
      {children}
    </StudySessionContext.Provider>
  );
}

export function useStudySession(): StudySessionContextValue {
  const ctx = useContext(StudySessionContext);
  if (!ctx) throw new Error("useStudySession must be used within a StudySessionProvider");
  return ctx;
}
