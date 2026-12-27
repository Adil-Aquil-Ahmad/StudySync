import { useEffect, useRef, useState } from "react";
import { getLockState, type StudyLockState } from "../api/studyLock";

/** The preload bridge, present only inside the desktop shell. */
interface StudyLockBridge {
  isDesktop: true;
  onPollRequest: (handler: () => void) => void;
  reportState: (state: StudyLockState) => void;
  reportUnreachable: () => void;
  /** Older shells lack this; the hook then falls back to reportUnreachable. */
  reportSignedOut?: () => void;
  getIdleSeconds: () => Promise<number>;
  onOverrideRequested?: (handler: () => void) => void;
  onOverrideBlocked?: (handler: (msRemaining: number) => void) => void;
  verifyOverride?: (code: string) => Promise<{ ok: boolean; reason: string }>;
  setSessionActive?: (active: boolean) => void;
  releaseLock: (reason: string, code?: string) => void;
  /** Older shells lack these two. */
  isOverridden?: () => Promise<boolean>;
  relock?: () => Promise<{ ok: boolean; message: string }>;
  onLockChange: (handler: (locked: boolean) => void) => void;
}

declare global {
  interface Window {
    studyLock?: StudyLockBridge;
  }
}

export function isDesktopShell(): boolean {
  return Boolean(window.studyLock?.isDesktop);
}

/**
 * Answers the shell's poll requests.
 *
 * The page does the fetching because it holds the auth token; the shell decides what
 * to do with the answer. A failed fetch is reported so the shell can fail open rather
 * than holding the machine over a dropped connection.
 */
export function useStudyLock() {
  const [state, setState] = useState<StudyLockState | null>(null);
  const [locked, setLocked] = useState(false);

  useEffect(() => {
    const bridge = window.studyLock;
    if (!bridge) return;

    bridge.onLockChange(setLocked);
    bridge.onPollRequest(async () => {
      try {
        const next = await getLockState();
        setState(next);
        bridge.reportState(next);
      } catch (error) {
        // Signed out is not the same as the server being down: on an installed PC the
        // lock holds on the sign-in page instead of opening.
        const status = (error as { response?: { status?: number } })?.response?.status;
        if (status === 401 && bridge.reportSignedOut) bridge.reportSignedOut();
        else bridge.reportUnreachable();
      }
    });
  }, []);

  return { state, locked, isDesktop: isDesktopShell() };
}

/** Seconds of OS-level inactivity; 0 in a plain browser, which cannot see it. */
export function useIdleSeconds(pollMs = 5000): number {
  const [idle, setIdle] = useState(0);

  useEffect(() => {
    const bridge = window.studyLock;
    if (!bridge) return;
    const timer = setInterval(async () => {
      try {
        setIdle(await bridge.getIdleSeconds());
      } catch {
        setIdle(0);
      }
    }, pollMs);
    return () => clearInterval(timer);
  }, [pollMs]);

  return idle;
}

/**
 * Accrues study credit for an activity while the student is genuinely present.
 *
 * Credit stops the moment the OS reports the machine idle, so leaving a video playing
 * and walking away earns nothing - which is the whole point of the daily requirement.
 */
export function useCreditedTime(options: {
  active: boolean;
  idleThresholdSeconds?: number;
  onTick?: (seconds: number) => void;
}): number {
  const { active, idleThresholdSeconds = 60, onTick } = options;
  const idleSeconds = useIdleSeconds();
  const [credited, setCredited] = useState(0);
  const onTickRef = useRef(onTick);
  onTickRef.current = onTick;

  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => {
      // In a plain browser there is no idle signal, so time counts; inside the shell
      // the OS decides whether the student is really there.
      const present = !isDesktopShell() || idleSeconds < idleThresholdSeconds;
      if (!present) return;
      setCredited((previous) => {
        const next = previous + 1;
        onTickRef.current?.(next);
        return next;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [active, idleSeconds, idleThresholdSeconds]);

  return credited;
}
