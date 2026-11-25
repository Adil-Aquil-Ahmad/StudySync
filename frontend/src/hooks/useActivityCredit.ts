import { useContext, useEffect, useRef } from "react";
import { StudySessionContext } from "../contexts/StudySessionContext";
import { useIdleSeconds, isDesktopShell } from "./useStudyLock";
import type { StudySessionEventType } from "../api/studySessions";

/** Flush accrued time this often. Short enough that closing the laptop lid loses
 *  little, long enough not to spam the API while someone reads. */
const FLUSH_INTERVAL_SECONDS = 30;

/** Stop crediting once the OS reports this much inactivity. */
const IDLE_THRESHOLD_SECONDS = 60;

interface Options {
  /** Is the student currently on this activity (reader open, chat focused, ...)? */
  active: boolean;
  type: StudySessionEventType;
  title: string;
  /** The chapter this time belongs to, so the breakdown can attribute it. */
  topicId?: number | null;
  /** The question paper being solved, for 'paper' events. */
  paperId?: number | null;
}

/**
 * Credits time spent on an activity to the current study session.
 *
 * Without this, time spent reading a chapter is invisible to the session tracker and
 * is reported as idle, because idle is whatever is left after the known buckets.
 *
 * Accrual pauses while the OS says the machine is idle, so leaving a chapter open and
 * walking away earns nothing. In a plain browser there is no idle signal, so time
 * counts while the activity is open.
 */
export function useActivityCredit({ active, type, title, topicId, paperId }: Options): void {
  // Read the context directly rather than through useStudySession: crediting is an
  // enhancement, so a page rendered outside the provider should still work.
  const session = useContext(StudySessionContext);
  const idleSeconds = useIdleSeconds();

  const pendingRef = useRef(0);
  const idleRef = useRef(0);
  idleRef.current = idleSeconds;

  // Keep the latest descriptors in refs so the flush on unmount reports the activity
  // the student was actually on, not whatever it was when the effect first ran.
  const metaRef = useRef({ type, title, topicId, paperId });
  metaRef.current = { type, title, topicId, paperId };

  const logRef = useRef(session?.logActivity);
  logRef.current = session?.logActivity;

  useEffect(() => {
    if (!active) return;

    function flush() {
      const seconds = pendingRef.current;
      pendingRef.current = 0;
      if (seconds <= 0) return;
      const log = logRef.current;
      if (!log) return;
      const { type: t, title: ti, topicId: tid, paperId: pid } = metaRef.current;
      log({
        type: t,
        title: ti,
        duration_seconds: seconds,
        topic_id: tid ?? null,
        paper_id: pid ?? null,
      });
    }

    const ticker = setInterval(() => {
      const present = !isDesktopShell() || idleRef.current < IDLE_THRESHOLD_SECONDS;
      if (present) pendingRef.current += 1;
    }, 1000);

    const flusher = setInterval(flush, FLUSH_INTERVAL_SECONDS * 1000);

    return () => {
      clearInterval(ticker);
      clearInterval(flusher);
      flush(); // don't lose the final partial interval when the reader closes
    };
  }, [active]);
}
